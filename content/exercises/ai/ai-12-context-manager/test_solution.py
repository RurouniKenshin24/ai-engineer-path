import copy

import pytest
from solution import STUB, SUMMARY_PREFIX, fit_context

# The tests own the token counter and the summariser, as a harness would inject a model's real
# tokenizer and a summarising model call. Every expected count below is worked out by hand from
# count_tokens, so a solution that counts in its own way fails rather than passes.


def count_tokens(messages: list[dict]) -> int:
    """Toy counter: 1 per message, 1 per word of content, 3 per tool call."""
    return sum(1 + len(m["content"].split()) + 3 * len(m.get("tool_calls", [])) for m in messages)


SUMMARY_TEXT = "Port 9000 was hard-coded in server.py; config.toml says 8080."  # 9 words


class FakeSummariser:
    """Returns a fixed summary and records a copy of every list it is given."""

    def __init__(self, text: str = SUMMARY_TEXT):
        self.text = text
        self.calls: list[list[dict]] = []

    def __call__(self, messages: list[dict]) -> str:
        self.calls.append(copy.deepcopy(messages))
        return self.text


def msg(role: str, content: str) -> dict:
    return {"role": role, "content": content}


def call(call_id: str, name: str, **arguments: str) -> dict:
    return {"id": call_id, "name": name, "arguments": arguments}


def calls(content: str, *tool_calls: dict) -> dict:
    return {"role": "assistant", "content": content, "tool_calls": list(tool_calls)}


def result(call_id: str, content: str) -> dict:
    return {"role": "tool", "tool_call_id": call_id, "content": content}


def output(words: int, name: str) -> str:
    """A tool's raw output of exactly `words` words, all of them unique to this output."""
    return " ".join(f"{name}{i}" for i in range(1, words + 1))


def stubbed(message: dict) -> dict:
    return {**message, "content": STUB}


# A coding agent's run, oldest first, with each message's size under count_tokens.
SYSTEM = msg("system", "You are a coding agent. Read the code before you change it.")  # 13
TASK = msg("user", "The server starts on the wrong port. Find out why and fix it.")  # 14
READ_CONFIG = calls("", call("c1", "read_file", path="config.toml"))  # 4
CONFIG = result("c1", output(30, "config"))  # 31
SEARCH = calls(  # 16: two calls in one reply, so two results follow it
    "The config says 8080. Where is the port read?",
    call("c2", "search", pattern="PORT"),
    call("c3", "read_file", path="server.py"),
)
MATCHES = result("c2", output(20, "match"))  # 21
SERVER = result("c3", output(40, "server"))  # 41
EDIT = calls("", call("c4", "edit_file", path="server.py"))  # 4
EDITED = result("c4", "Edited server.py: 1 line changed.")  # 6
DONE = msg("assistant", "Fixed: server.py now reads the port from config.toml.")  # 9
FOLLOW_UP = msg("user", "Thanks. Now run the tests.")  # 6
CHAT = [SYSTEM, TASK, READ_CONFIG, CONFIG, SEARCH, MATCHES, SERVER, EDIT, EDITED, DONE, FOLLOW_UP]
# 165 tokens in all. With the default keep_recent=4, the recent part is EDIT to FOLLOW_UP (25)
# and the old part is TASK to SERVER (127, or 64 once its three results are stubbed at 10 each).

SUMMARY = msg("user", SUMMARY_PREFIX + SUMMARY_TEXT)  # 1 + 5 + 9 = 15
STUBBED_CHAT = [
    SYSTEM,
    TASK,
    READ_CONFIG,
    stubbed(CONFIG),
    SEARCH,
    stubbed(MATCHES),
    stubbed(SERVER),
    EDIT,
    EDITED,
    DONE,
    FOLLOW_UP,
]  # 102
OLD_STUBBED = STUBBED_CHAT[1:7]
SUMMARISED_CHAT = [SYSTEM, SUMMARY, EDIT, EDITED, DONE, FOLLOW_UP]  # 53


def assert_pairs_intact(messages: list[dict], where: str) -> None:
    """Every tool call is followed at once by its results, and every result has its call."""
    expected: list[str] = []  # ids of calls still waiting for their results
    for message in messages:
        if message["role"] == "tool":
            assert expected, f"{where}: a tool result without its call: {message}"
            assert message["tool_call_id"] in expected, f"{where}: result for an unknown call"
            expected.remove(message["tool_call_id"])
        else:
            assert not expected, f"{where}: calls {expected} have no results after them"
            expected = [c["id"] for c in message.get("tool_calls", [])]
    assert not expected, f"{where}: calls {expected} at the end have no results"


def test_the_given_strings_are_unchanged():
    restore = "STUB and SUMMARY_PREFIX are given: copy them back from the starter"
    assert STUB == "[Old result cleared; call the tool again if needed.]", restore
    assert SUMMARY_PREFIX == "Summary of the earlier conversation:\n", restore


def test_the_test_conversation_has_the_sizes_the_tests_rely_on():
    assert count_tokens(CHAT) == 165
    assert count_tokens(STUBBED_CHAT) == 102
    assert count_tokens(SUMMARISED_CHAT) == 53


@pytest.mark.parametrize("budget", [165, 1_000])
def test_a_conversation_that_fits_comes_back_as_a_copy(budget):
    original = copy.deepcopy(CHAT)
    summarise = FakeSummariser()
    fitted = fit_context(CHAT, budget, count_tokens, summarise)
    assert fitted == CHAT, "it fits, so nothing may be stubbed or summarised"
    assert fitted is not CHAT, "return a new list, not the one passed in"
    assert summarise.calls == [], "don't call the summariser when the conversation fits"
    assert CHAT == original, "the list passed in, or a message in it, was changed"


def test_an_empty_conversation_fits_any_budget():
    assert fit_context([], 0, count_tokens, FakeSummariser()) == []


@pytest.mark.parametrize("budget", [164, 120, 102])
def test_old_tool_results_are_stubbed_and_that_is_enough(budget):
    original = copy.deepcopy(CHAT)
    summarise = FakeSummariser()
    fitted = fit_context(CHAT, budget, count_tokens, summarise)
    assert fitted == STUBBED_CHAT, (
        "stub every tool result in the old part (keeping its tool_call_id), keep the calls, "
        "and leave the system prompt and the recent messages as they are"
    )
    assert summarise.calls == [], "stubbing was enough: don't summarise"
    assert CHAT == original, "stub a copy of the message, never the message passed in"


def test_a_stubbed_result_keeps_its_call_id_and_any_other_keys():
    extra = {**CONFIG, "name": "read_file"}  # some formats name the tool in the result too
    chat = [SYSTEM, TASK, READ_CONFIG, extra, EDIT, EDITED, DONE, FOLLOW_UP]  # 87
    fitted = fit_context(chat, 66, count_tokens, FakeSummariser())  # stubbed: 66
    assert fitted[3] == {"role": "tool", "tool_call_id": "c1", "name": "read_file", "content": STUB}


@pytest.mark.parametrize("budget", [101, 70, 53])
def test_the_old_part_is_summarised_when_stubbing_is_not_enough(budget):
    original = copy.deepcopy(CHAT)
    summarise = FakeSummariser()
    fitted = fit_context(CHAT, budget, count_tokens, summarise)
    assert fitted == SUMMARISED_CHAT, (
        "replace the old part with one user message, SUMMARY_PREFIX + the summary, between "
        "the system prompt and the recent messages"
    )
    assert len(summarise.calls) == 1, "call the summariser exactly once"
    assert CHAT == original, "the list passed in, or a message in it, was changed"


def test_the_summariser_gets_the_old_part_with_its_results_already_stubbed():
    summarise = FakeSummariser()
    fit_context(CHAT, 101, count_tokens, summarise)
    assert summarise.calls == [OLD_STUBBED], (
        "pass the summariser only the old part, after stubbing its tool results: "
        "no system prompt, no recent messages, no raw tool output"
    )


def test_a_cut_right_after_a_call_moves_back_to_keep_the_call():
    # The last 3 messages start with EDITED, so the recent part must start at EDIT instead.
    summarise = FakeSummariser()
    fitted = fit_context(CHAT, 101, count_tokens, summarise, keep_recent=3)
    assert fitted == SUMMARISED_CHAT, "the recent part must take EDIT along with its result"
    assert summarise.calls == [OLD_STUBBED], "EDIT must not be summarised without its result"


def test_a_cut_between_parallel_results_moves_back_to_their_call():
    # The last 5 messages start with SERVER, the second result of SEARCH's two calls, so the
    # recent part must start at SEARCH and take both results with it: 103 tokens.
    summarise = FakeSummariser()
    fitted = fit_context(CHAT, 140, count_tokens, summarise, keep_recent=5)
    recent = [SEARCH, MATCHES, SERVER, EDIT, EDITED, DONE, FOLLOW_UP]
    # Stubbing the old part (TASK, READ_CONFIG and CONFIG) leaves 144 tokens, so it is
    # summarised: 13 + 15 + 103 = 131.
    assert fitted == [SYSTEM, SUMMARY, *recent], (
        "move the cut back past every result to the assistant message that made the calls; "
        "never forward, and never stub a result in the recent part"
    )
    assert summarise.calls == [[TASK, READ_CONFIG, stubbed(CONFIG)]]


def test_a_cut_before_a_call_stays_where_it_is():
    # The last 7 messages start with SEARCH itself: nothing to move.
    fitted = fit_context(CHAT, 135, count_tokens, FakeSummariser(), keep_recent=7)
    assert fitted == [SYSTEM, SUMMARY, SEARCH, MATCHES, SERVER, EDIT, EDITED, DONE, FOLLOW_UP]


@pytest.mark.parametrize("keep_recent", range(1, 13))
def test_every_cut_keeps_calls_and_results_together(keep_recent):
    for budget in range(170):
        where = f"keep_recent={keep_recent}, budget={budget}"
        summarise = FakeSummariser()
        try:
            fitted = fit_context(CHAT, budget, count_tokens, summarise, keep_recent=keep_recent)
        except ValueError:
            assert budget < 165, f"{where}: it fits as it is, so it must not raise"
            continue
        assert count_tokens(fitted) <= budget, f"{where}: the result is over the budget"
        assert fitted[0] == SYSTEM, f"{where}: the system prompt must stay first"
        kept = CHAT[1:][-keep_recent:]
        assert fitted[-len(kept) :] == kept, f"{where}: the recent messages must stay as they are"
        assert_pairs_intact(fitted, where)
        for given in summarise.calls:
            assert_pairs_intact(given, f"{where}, the summariser's input")
            assert all(m["content"] == STUB for m in given if m["role"] == "tool"), where
        assert len(summarise.calls) <= 1, f"{where}: summarise at most once"


def test_keep_recent_defaults_to_four_messages():
    assert fit_context(CHAT, 101, count_tokens, FakeSummariser()) == SUMMARISED_CHAT
    chat = [
        SYSTEM,
        msg("user", "What does the retry flag do?"),  # 7
        msg("assistant", "It retries a failed request up to three times."),  # 10
        msg("user", "Can I change the count?"),  # 6
        msg("assistant", "Yes, with --retries."),  # 4
        msg("user", "And the wait between tries?"),  # 6
        msg("assistant", "Use --backoff, in seconds."),  # 5
    ]  # 51 in all
    summary = msg("user", SUMMARY_PREFIX + "Asked about retries.")  # 9
    # The last four messages (21 tokens) are kept: 13 + 9 + 21 = 43.
    assert fit_context(chat, 45, count_tokens, FakeSummariser("Asked about retries.")) == [
        SYSTEM,
        summary,
        *chat[3:],
    ]


def test_an_old_part_without_tool_results_goes_straight_to_the_summariser():
    chat = [
        SYSTEM,
        msg("user", "Rename the helper in utils.py to parse_port."),  # 8
        msg("assistant", "Done, and I updated its two callers as well."),  # 10
        msg("user", "Good. Now the server crashes on start."),  # 8
        msg("assistant", "Send me the traceback, please."),  # 6
        msg("user", "It says the port is already in use."),  # 9
    ]  # 54 in all
    summarise = FakeSummariser("Renamed the helper to parse_port.")
    fitted = fit_context(chat, 50, count_tokens, summarise, keep_recent=2)
    assert summarise.calls == [chat[1:4]], "with nothing to stub, summarise the old part as it is"
    summary = msg("user", SUMMARY_PREFIX + "Renamed the helper to parse_port.")  # 11
    assert fitted == [SYSTEM, summary, *chat[4:]]  # 13 + 11 + 15 = 39


def test_a_conversation_without_a_system_prompt():
    chat = CHAT[1:]  # 152 tokens; old part stubbed: 89; summarised: 40
    summarise = FakeSummariser()
    assert fit_context(chat, 152, count_tokens, summarise) == chat
    assert fit_context(chat, 89, count_tokens, summarise) == STUBBED_CHAT[1:]
    assert summarise.calls == []
    fitted = fit_context(chat, 88, count_tokens, summarise)
    assert fitted == [SUMMARY, EDIT, EDITED, DONE, FOLLOW_UP], (
        "without a system prompt, nothing is pinned to the front: the summary comes first"
    )
    assert summarise.calls == [OLD_STUBBED]


def test_the_given_count_tokens_decides():
    def free(messages: list[dict]) -> int:
        return 0

    assert fit_context(CHAT, 0, free, FakeSummariser()) == CHAT

    def raw_output_is_costly(messages: list[dict]) -> int:
        """100 per tool result that isn't a stub, 1 per other message."""
        return sum(100 if m["role"] == "tool" and m["content"] != STUB else 1 for m in messages)

    # Under this counter, stubbing leaves 110 (EDITED is recent, so it stays) and summarising
    # leaves 105. Under the word counter, 105 would have been enough after stubbing.
    summarise = FakeSummariser()
    assert fit_context(CHAT, 110, raw_output_is_costly, summarise) == STUBBED_CHAT
    assert summarise.calls == []
    assert fit_context(CHAT, 105, raw_output_is_costly, summarise) == SUMMARISED_CHAT
    assert summarise.calls == [OLD_STUBBED]


def test_raises_when_even_the_summary_does_not_fit():
    with pytest.raises(ValueError):
        fit_context(CHAT, 52, count_tokens, FakeSummariser())  # the smallest form needs 53
    long_summary = FakeSummariser(output(50, "detail"))  # a summary of 56 tokens: 94 in all
    with pytest.raises(ValueError):
        fit_context(CHAT, 93, count_tokens, long_summary)
    assert fit_context(CHAT, 94, count_tokens, long_summary)[1]["content"].startswith(
        SUMMARY_PREFIX
    )


@pytest.mark.parametrize(
    ("chat", "keep_recent", "budget"),
    [
        ([SYSTEM, TASK], 4, 26),  # 27 tokens, and TASK is recent
        (CHAT, 10, 164),  # every message after the system prompt is recent
        (CHAT, 12, 100),
    ],
)
def test_raises_without_summarising_when_there_is_no_old_part(chat, keep_recent, budget):
    summarise = FakeSummariser()
    with pytest.raises(ValueError):
        fit_context(chat, budget, count_tokens, summarise, keep_recent=keep_recent)
    assert summarise.calls == [], "with no old part, there is nothing to summarise"
