import copy
import json
import random

import pytest
from solution import (
    TOKENS_PER_MESSAGE,
    clean,
    count_tokens,
    estimate_training_cost,
    split,
    to_chat_records,
    to_jsonl,
)

# No model, no files and no network: every record is built below. Each token count is a fixed
# number worked out by hand from the toy rules, so changing count_tokens or TOKENS_PER_MESSAGE
# in solution.py makes tests fail, never pass.

SYSTEM = "Answer as the billing help desk."  # 4 + 9 = 13 tokens as a message


def rec(question: str, answer: str, system: str | None = SYSTEM) -> dict:
    messages = [] if system is None else [{"role": "system", "content": system}]
    messages.append({"role": "user", "content": question})
    messages.append({"role": "assistant", "content": answer})
    return {"messages": messages}


def contents(records: list[dict]) -> list[list[str]]:
    return [[m["content"] for m in r["messages"]] for r in records]


# Sizes in tokens, the wrapping included: 43, 36 and 41.
REFUND = rec("How do I get a refund?", "Open Billing, pick the charge and choose Refund.")
INVOICE = rec("Can I pay by invoice?", "Yes, on the Business plan.")
RECEIPT = rec("Where is my receipt?", "Each receipt is emailed to the account owner.")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", 0),
        ("Hi", 1),
        ("Hello, world!", 6),
        ("Answer as the billing help desk.", 9),
        ("Andr\u00e9", 2),
        ("Andre\u0301", 3),
    ],
)
def test_the_given_tokenizer_is_unchanged(text, expected):
    restore = "count_tokens and TOKENS_PER_MESSAGE are given: copy them back from the starter"
    assert count_tokens(text) == expected, restore
    assert TOKENS_PER_MESSAGE == 4, restore


def test_to_chat_records_builds_one_conversation_per_pair():
    pairs = [
        ("How do I get a refund?", "Open Billing, pick the charge and choose Refund."),
        ("Can I pay by invoice?", "Yes, on the Business plan."),
    ]
    assert to_chat_records(pairs, SYSTEM) == [REFUND, INVOICE]
    assert to_chat_records(pairs, None) == [
        rec("How do I get a refund?", "Open Billing, pick the charge and choose Refund.", None),
        rec("Can I pay by invoice?", "Yes, on the Business plan.", None),
    ], "with system=None, each record holds only the user and assistant messages"
    # The text is copied as it is: cleaning it is clean's job.
    assert to_chat_records([("  Hi?\r\n", "")], None) == [rec("  Hi?\r\n", "", None)]
    assert to_chat_records([], SYSTEM) == []

    records = to_chat_records([("Q1?", "A1."), ("Q2?", "A2.")], SYSTEM)
    records[0]["messages"][0]["content"] = "Changed."
    records[0]["messages"].append({"role": "user", "content": "More?"})
    assert records[1] == rec("Q2?", "A2."), (
        "changing one record changed another: build new message dicts and lists for each record"
    )


def test_clean_normalises_every_message_and_leaves_the_input_alone():
    messy = rec(
        "  How do I get a refund?\r\n",
        "Open Billing,\r\nthen pick the charge.\rDone.  \n",
        "\tAnswer as the billing help desk. ",
    )
    accented = rec("Is the cafe\u0301 plan cheaper?", "Yes, at 12 m\u00b2 of storage.")
    code = rec("Show the steps.", "Step 1:\n    open Billing\n\nStep 2:  pay")
    records = [messy, accented, code]
    original = copy.deepcopy(records)
    cleaned = clean(records, 1_000)
    assert contents(cleaned) == [
        [SYSTEM, "How do I get a refund?", "Open Billing,\nthen pick the charge.\nDone."],
        [SYSTEM, "Is the caf\u00e9 plan cheaper?", "Yes, at 12 m\u00b2 of storage."],
        [SYSTEM, "Show the steps.", "Step 1:\n    open Billing\n\nStep 2:  pay"],
    ], "strip the ends, turn \\r\\n and \\r into \\n, apply NFC (not NFKC), keep the rest as it is"
    assert [[m["role"] for m in r["messages"]] for r in cleaned] == [
        ["system", "user", "assistant"]
    ] * 3
    assert records == original, "the records passed in were changed"
    assert cleaned[2] is not code and cleaned[2]["messages"][1] is not code["messages"][1], (
        "return new records and messages, even when the text was already clean"
    )
    assert clean([], 10) == []


def test_clean_drops_empty_and_over_long_records():
    empty_question = rec(" \n ", "Something useful.")
    empty_answer = rec("A real question?", "\r\n\t")
    empty_system = rec("A fine question?", "A fine answer.", "   ")
    records = [REFUND, empty_question, INVOICE, empty_answer, RECEIPT, empty_system]
    assert clean(records, 1_000) == [REFUND, INVOICE, RECEIPT], "drop records with an empty message"
    assert clean(records, 43) == [REFUND, INVOICE, RECEIPT], "exactly max_tokens is allowed"
    assert clean(records, 42) == [INVOICE, RECEIPT], "REFUND needs 43 tokens"
    assert clean(records, 40) == [INVOICE]
    assert clean(records, 35) == []
    # 'Andre\u0301' costs 3 tokens, but 2 once normalised to 'Andr\u00e9': 19 tokens in all.
    andre = rec("Who is Andre\u0301?", "A support agent.", None)
    assert contents(clean([andre], 19)) == [["Who is Andr\u00e9?", "A support agent."]], (
        "count the tokens of the normalised record"
    )
    assert clean([andre], 18) == []


def test_clean_drops_later_duplicates_ignoring_case_and_spacing():
    first = rec("How do I get a refund?", "Open Billing.")
    shouted = rec("how do I   get a REFUND?", " open\nbilling. ")
    other_answer = rec("How do I get a refund?", "Write to support.")
    other_system = rec("How do I get a refund?", "Open Billing.", "Answer in French.")
    composed = rec("Is the caf\u00e9 plan cheaper?", "Yes.")
    decomposed = rec("Is the cafe\u0301 plan cheaper?", "YES.")
    records = [first, shouted, other_answer, composed, other_system, decomposed, first]
    assert clean(records, 1_000) == [first, other_answer, composed, other_system], (
        "keep the first of each group of duplicates, with its own spelling; records with a "
        "different answer or system message are not duplicates"
    )
    # str.casefold matches "\u00df" with "ss"; str.lower doesn't. 18 tokens, then 17.
    german = rec("Where is Stra\u00dfe?", "Turn left.", None)
    capitals = rec("WHERE IS STRASSE?", "Turn left.", None)
    assert clean([german, capitals], 1_000) == [german], "compare with str.casefold"
    assert clean([german, capitals], 17) == [capitals], (
        "a record dropped for its length doesn't count: only records kept earlier do"
    )
    # The same text in different roles: not duplicates.
    asked = {
        "messages": [{"role": "user", "content": "Hi."}, {"role": "assistant", "content": "Yes."}]
    }
    told = {"messages": [{"role": "system", "content": "Hi."}, {"role": "user", "content": "Yes."}]}
    assert clean([asked, told], 1_000) == [asked, told], "compare the roles as well as the text"


@pytest.mark.parametrize(
    ("size", "share", "validation_size"),
    [
        (10, 0.2, 2),
        (7, 0.2, 1),  # 1.4
        (6, 0.3, 2),  # 1.8 rounds to 2
        (9, 0.25, 2),  # 2.25
        (10, 0.25, 2),  # 2.5: Python's round goes to the even number
        (40, 0.25, 10),
        (5, 0.0, 0),
        (0, 0.2, 0),
    ],
)
def test_split_sizes_and_contents(size, share, validation_size):
    records = [rec(f"Question {i}?", f"Answer {i}.") for i in range(size)]
    original = copy.deepcopy(records)
    train, validation = split(records, share, seed=7)
    assert len(validation) == validation_size, (
        f"{size} records with a share of {share}: validation gets round({size * share:g})"
    )
    assert len(train) == size - validation_size
    position = {r["messages"][1]["content"]: i for i, r in enumerate(records)}
    train_at = [position[r["messages"][1]["content"]] for r in train]
    validation_at = [position[r["messages"][1]["content"]] for r in validation]
    assert sorted(train_at + validation_at) == list(range(size)), (
        "every record goes to exactly one of the two lists"
    )
    assert train_at == sorted(train_at), "keep the training records in their original order"
    assert validation_at == sorted(validation_at), "keep the validation records in order too"
    assert records == original, "the list passed in was changed"


def test_split_uses_its_own_seeded_generator_and_checks_the_share():
    records = [rec(f"Question {i}?", f"Answer {i}.") for i in range(40)]

    def picked(seed: int) -> list[str]:
        return [r["messages"][1]["content"] for r in split(records, 0.25, seed)[1]]

    random.seed(1)
    state = random.getstate()
    first = picked(7)
    assert random.getstate() == state, (
        "split changed the global random generator: use a generator of your own"
    )
    random.seed(2)
    assert picked(7) == first, "the same seed must give the same split"
    assert len({tuple(picked(seed)) for seed in range(5)}) > 1, (
        "different seeds gave the same split: choose the validation records at random"
    )
    for share in (-0.1, 1.0, 1.5):
        with pytest.raises(ValueError):
            split(records, share, seed=1)


@pytest.mark.parametrize(
    ("records", "epochs", "price", "tokens", "cost"),
    [
        ([REFUND, INVOICE, RECEIPT], 3, 10.0, 360, 0.0036),  # far below a cent: don't round
        ([REFUND, INVOICE, RECEIPT], 1, 3.0, 120, 0.00036),
        ([INVOICE] * 5_000, 2, 1.5, 360_000, 0.54),
        ([RECEIPT], 4, 0.0, 164, 0.0),
        ([], 3, 10.0, 0, 0.0),
    ],
)
def test_estimate_training_cost_bills_every_token_once_per_epoch(
    records, epochs, price, tokens, cost
):
    trained, dollars = estimate_training_cost(records, epochs, price)
    assert trained == tokens, "training tokens are the records' tokens times the epochs"
    assert dollars == pytest.approx(cost, rel=1e-9, abs=1e-12)
    for bad_epochs, bad_price in ((0, price), (-1, price), (epochs, -0.5)):
        with pytest.raises(ValueError):
            estimate_training_cost(records, bad_epochs, bad_price)


def test_to_jsonl_writes_one_json_object_per_line():
    tricky = rec('Is the caf\u00e9 "open"?', "Yes.\nFrom 9 to 5.", None)
    records = [REFUND, tricky, INVOICE]
    text = to_jsonl(records)
    assert isinstance(text, str)
    assert text.endswith("\n"), "end every line, the last one included, with a newline"
    lines = text.split("\n")[:-1]
    assert len(lines) == 3, "one line per record: a record may not span lines"
    assert [json.loads(line) for line in lines] == records
    assert "caf\u00e9" in text and "\\u00e9" not in text, "write non-ASCII text as it is"
    assert to_jsonl([]) == ""
