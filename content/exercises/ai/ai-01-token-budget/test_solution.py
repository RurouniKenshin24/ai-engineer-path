import copy

import pytest
from solution import (
    TOKENS_PER_MESSAGE,
    conversation_tokens,
    count_tokens,
    estimate_cost,
    fits,
    trim_to_fit,
)

# Every expected count below is a fixed number, worked out by hand from the toy rules, so
# changing count_tokens or TOKENS_PER_MESSAGE in solution.py makes tests fail, never pass.


def msg(role: str, content: str) -> dict[str, str]:
    return {"role": role, "content": content}


# Sizes in tokens, the wrapping included: 17, then turns of 22, 23 and 11 (73 in all).
SYSTEM = msg("system", "You are a concise assistant for a bike shop.")  # 17
TURN_1 = [
    msg("user", "Do you fix flat tyres?"),  # 11
    msg("assistant", "Yes, while you wait."),  # 11
]
TURN_2 = [
    msg("user", "How much does it cost?"),  # 10
    msg("assistant", "A flat repair is 12 dollars."),  # 13
]
TURN_3 = [msg("user", "Can I book for Saturday?")]  # 11
CHAT = [SYSTEM, *TURN_1, *TURN_2, *TURN_3]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", 0),
        ("Hi", 1),
        ("Hello, world!", 6),
        ("tokenization", 3),
        ("naïve café", 5),
        ("  two\nlines  ", 3),
        ("3.14159", 4),
    ],
)
def test_the_given_tokenizer_is_unchanged(text, expected):
    restore = "count_tokens and TOKENS_PER_MESSAGE are given: copy them back from the starter"
    assert count_tokens(text) == expected, restore
    assert TOKENS_PER_MESSAGE == 4, restore


def test_conversation_tokens_counts_the_text_and_the_wrapping():
    assert conversation_tokens([]) == 0
    assert conversation_tokens([msg("user", "Hello, world!")]) == 4 + 6
    assert conversation_tokens([msg("system", ""), msg("user", "Hi")]) == (4 + 0) + (4 + 1)
    assert conversation_tokens(CHAT) == 73


def test_fits_allows_exactly_the_limit_and_no_more():
    assert fits(CHAT, 73)
    assert not fits(CHAT, 72)
    assert fits(CHAT, 1_000)
    assert fits([], 0)
    assert not fits([msg("user", "Hi")], 4)


def test_trim_returns_a_copy_of_everything_when_it_fits():
    original = copy.deepcopy(CHAT)
    for limit in (73, 1_000):
        trimmed = trim_to_fit(CHAT, limit)
        assert trimmed == CHAT
        assert trimmed is not CHAT, "return a new list, not the one passed in"
    assert CHAT == original, "the list passed in was changed"
    assert trim_to_fit([], 0) == []
    assert trim_to_fit([SYSTEM], 17) == [SYSTEM]


def test_trim_keeps_the_system_message_and_drops_the_oldest_turns_first():
    original = copy.deepcopy(CHAT)
    assert trim_to_fit(CHAT, 72) == [SYSTEM, *TURN_2, *TURN_3]
    assert trim_to_fit(CHAT, 51) == [SYSTEM, *TURN_2, *TURN_3], "dropped more than needed"
    assert trim_to_fit(CHAT, 50) == [SYSTEM, *TURN_3]
    assert trim_to_fit(CHAT, 28) == [SYSTEM, *TURN_3]
    assert CHAT == original, "the list passed in was changed"


def test_trim_drops_a_turn_together_with_its_replies():
    # Dropping only the first question would leave 62 tokens, but its reply must go too.
    assert trim_to_fit(CHAT, 62) == [SYSTEM, *TURN_2, *TURN_3]
    # A user who sent two messages before the reply: the lone "Hello?" is a turn of its own.
    early = [msg("user", "Hello?")]  # 4 + 3
    chat = [SYSTEM, *early, *TURN_1, *TURN_3]  # 17 + 7 + 22 + 11 = 57
    assert trim_to_fit(chat, 56) == [SYSTEM, *TURN_1, *TURN_3]
    assert trim_to_fit(chat, 50) == [SYSTEM, *TURN_1, *TURN_3]
    assert trim_to_fit(chat, 49) == [SYSTEM, *TURN_3]


def test_trim_works_without_a_system_message():
    chat = [*TURN_1, *TURN_2]  # 22 + 23 = 45; the last turn ends with a reply
    assert trim_to_fit(chat, 45) == chat
    assert trim_to_fit(chat, 44) == TURN_2
    assert trim_to_fit(chat, 23) == TURN_2


@pytest.mark.parametrize(
    ("messages", "limit"),
    [
        (CHAT, 27),  # the system message and the last turn need 28
        ([*TURN_1, *TURN_2], 22),  # the last turn alone needs 23
        ([SYSTEM], 16),  # the system message alone needs 17
    ],
)
def test_trim_raises_value_error_when_the_last_turn_cannot_fit(messages, limit):
    with pytest.raises(ValueError):
        trim_to_fit(messages, limit)


@pytest.mark.parametrize(
    ("input_tokens", "output_tokens", "price_in", "price_out", "expected"),
    [
        (1_200, 300, 3.0, 15.0, 0.0036 + 0.0045),
        (10_000, 1_000, 0.5, 4.0, 0.005 + 0.004),
        (1_000_000, 0, 0.25, 2.0, 0.25),
        (0, 2_000_000, 0.25, 2.0, 4.0),
        (100, 50, 0.10, 0.50, 0.000035),  # far below a cent: don't round it away
        (0, 0, 3.0, 15.0, 0.0),
    ],
)
def test_estimate_cost_prices_input_and_output_separately(
    input_tokens, output_tokens, price_in, price_out, expected
):
    cost = estimate_cost(input_tokens, output_tokens, price_in, price_out)
    assert cost == pytest.approx(expected)


@pytest.mark.parametrize(
    "args",
    [
        (-1, 300, 3.0, 15.0),
        (1_200, -1, 3.0, 15.0),
        (1_200, 300, -3.0, 15.0),
        (1_200, 300, 3.0, -15.0),
    ],
)
def test_estimate_cost_rejects_negative_numbers(args):
    with pytest.raises(ValueError):
        estimate_cost(*args)
