import itertools
import random

import pytest
from solution import build_context, check_citations, chunk, count_tokens

# No model, no index and no network: every document, chunk and answer is written below. Each
# token count is a fixed number worked out by hand from the toy rules, so changing
# count_tokens in solution.py makes tests fail, never pass.

# Five paragraphs from a help-centre page, with their tokens.
A = "Refunds go back to the card you paid with."  # 11
B = "Most refunds arrive in five to ten days."  # 11
C = "Gift cards are refunded as store credit."  # 12
D = "Shipping fees are not refunded."  # 8
E = "Ask support if a refund is late."  # 10
DOC = f"{A}\n\n{B}\n\n{C}\n\n{D}\n\n{E}"

# 15 tokens: To 1, cancel 2, a 1, plan, 2, open 1, Billing 2, and 1, choose 2, Cancel. 3
CANCEL = "To cancel a plan,\nopen Billing and choose Cancel."


def joined(*paragraphs: str) -> str:
    return "\n\n".join(paragraphs)


def words(tag: str, n: int) -> str:
    """A paragraph of n one-token words, starting with a tag of at most 4 characters."""
    return " ".join([tag] + [f"w{i}" for i in range(1, n)])


@pytest.mark.parametrize(
    ("text", "expected"),
    [("", 0), ("Hi", 1), ("Hello, world!", 6), (A, 11), ("[12] x", 4), (CANCEL, 15)],
)
def test_the_given_tokenizer_is_unchanged(text, expected):
    assert count_tokens(text) == expected, "count_tokens is given: copy it back from the starter"


def test_chunk_packs_whole_paragraphs_up_to_max_tokens():
    assert chunk(DOC, 25, 0) == [joined(A, B), joined(C, D), E], (
        "A and B make 22 tokens and C would take them to 34: start a new chunk at C"
    )
    assert chunk(DOC, 22, 0) == [joined(A, B), joined(C, D), E], "exactly max_tokens is allowed"
    assert chunk(DOC, 21, 0) == [A, B, joined(C, D), E], "A and B make 22, over 21"
    assert chunk(DOC, 100, 0) == [DOC]
    assert chunk(DOC, 12, 0) == [A, B, C, D, E]


def test_chunk_finds_paragraphs_at_blank_lines_and_keeps_the_rest():
    text = (
        "\n\n  Refunds go back to the card you paid with.\n"
        "Most refunds arrive in five to ten days.  \n"
        " \t \n\n\n"
        "Gift cards are refunded as store credit.\n"
    )
    first = A + "\n" + B  # one paragraph of 22 tokens: a single newline doesn't end it
    assert chunk(text, 100, 0) == [joined(first, C)], (
        "split at lines that are empty or hold only whitespace, strip each paragraph's ends, "
        "keep single newlines inside a paragraph, and join a chunk's paragraphs with \\n\\n"
    )
    assert chunk(text, 22, 0) == [first, C]
    assert chunk(A + "\n \t\n" + C, 100, 0) == [joined(A, C)], (
        "a line holding only spaces or tabs is a blank line, so it ends a paragraph"
    )
    assert chunk("a  \nb", 10, 0) == ["a  \nb"], (
        "strip only a paragraph's two ends: spaces at the end of an inner line stay"
    )
    assert chunk("", 10, 0) == []
    assert chunk(" \n\n\t\n  ", 10, 3) == [], "text with no paragraphs gives no chunks"


def test_chunk_repeats_the_last_paragraphs_as_overlap():
    assert chunk(DOC, 25, 12) == [joined(A, B), joined(B, C), joined(C, D), joined(D, E)], (
        "each new chunk starts with the previous chunk's last paragraphs that fit in overlap_tokens"
    )
    assert chunk(DOC, 25, 11) == [joined(A, B), joined(B, C), joined(D, E)], (
        "C needs 12 tokens, over an overlap of 11, so the chunk after B and C repeats nothing"
    )
    assert chunk(DOC, 25, 0) == [joined(A, B), joined(C, D), E], "no overlap repeats nothing"


def test_chunk_overlap_counts_back_from_the_end_and_stops_at_the_first_misfit():
    p1, p2, p3, p4 = words("P1", 3), words("P2", 3), words("P3", 6), words("P4", 3)
    text = joined(p1, p2, p3, p4)
    # 3 + 3 + 6 = 12; adding P4 makes 15, over 12. The next chunk can repeat P3 (6),
    # but not P2 as well (9 is over 8), and never P2 without P3.
    assert chunk(text, 12, 8) == [joined(p1, p2, p3), joined(p3, p4)]
    assert chunk(text, 12, 9) == [joined(p1, p2, p3), joined(p2, p3, p4)]
    assert chunk(text, 12, 5) == [joined(p1, p2, p3), p4], (
        "P3 alone (6) is over an overlap of 5: repeat nothing, don't skip back to P2"
    )


def test_chunk_overlap_leaves_room_for_the_next_paragraph():
    x, y = words("X", 10), words("Y", 10)
    assert chunk(joined(x, y, words("Z", 20)), 30, 15) == [
        joined(x, y),
        joined(y, words("Z", 20)),
    ], "Y (10) fits in the overlap and leaves room for Z (20): 30 tokens in all"
    assert chunk(joined(x, y, words("Z", 25)), 30, 15) == [joined(x, y), words("Z", 25)], (
        "repeating Y (10) would leave no room for Z (25), so the next chunk repeats nothing"
    )
    # D and C (20 tokens) fit an overlap of 20, but D, C and E would make 30, over 25.
    assert chunk(DOC, 25, 20) == [joined(A, B), joined(B, C), joined(C, D), joined(D, E)]


def test_chunk_splits_an_over_long_paragraph_into_words():
    assert chunk(joined(CANCEL, D), 10, 0) == [
        "To cancel a plan, open Billing and",
        "choose Cancel.",
        D,
    ], (
        "CANCEL needs 15 tokens, over 10: split it into pieces of whole words joined by single "
        "spaces, each holding as many words as fit"
    )
    assert chunk(joined(CANCEL, "Done."), 10, 5) == [
        "To cancel a plan, open Billing and",
        joined("choose Cancel.", "Done."),
    ], "each piece counts as a paragraph: the second piece (5) and Done. (2) share a chunk"
    assert chunk(CANCEL, 15, 0) == [CANCEL], "a paragraph of exactly max_tokens is left whole"


def test_chunk_rejects_a_word_longer_than_a_chunk():
    # The address alone is 14 tokens: https 2, : 1, / 1, / 1, example 2, . 1, com 1, / 1,
    # help 1, / 1, refunds 2.
    with pytest.raises(ValueError):
        chunk("See https://example.com/help/refunds for more.", 10, 0)
    assert chunk("See https://example.com/help/refunds for more.", 14, 0) == [
        "See",
        "https://example.com/help/refunds",
        "for more.",
    ], "a word of exactly max_tokens is allowed: it becomes a piece of its own"
    assert chunk("See https://example.com/help/refunds for more.", 18, 0) == [
        "See https://example.com/help/refunds for more."
    ]


@pytest.mark.parametrize("text", [DOC, ""])
@pytest.mark.parametrize(("max_tokens", "overlap_tokens"), [(0, 0), (-5, 0), (10, -1), (10, 10)])
def test_chunk_rejects_bad_sizes(text, max_tokens, overlap_tokens):
    with pytest.raises(ValueError):
        chunk(text, max_tokens, overlap_tokens)  # even when there is no text to split


def test_chunk_keeps_its_promises_on_random_documents():
    rng = random.Random(10)
    for _ in range(200):
        max_tokens = rng.randint(8, 40)
        overlap = rng.randint(0, max_tokens - 1)
        sizes = [rng.randint(1, max_tokens) for _ in range(rng.randint(1, 12))]
        paragraphs = [words(f"P{i}", n) for i, n in enumerate(sizes)]
        chunks = chunk("\n\n".join(paragraphs), max_tokens, overlap)
        where = f"sizes {sizes}, max_tokens {max_tokens}, overlap {overlap}"
        spans = []
        for text in chunks:
            assert count_tokens(text) <= max_tokens, f"a chunk is over max_tokens ({where})"
            parts = text.split("\n\n")
            assert all(part in paragraphs for part in parts), f"a paragraph changed ({where})"
            first = paragraphs.index(parts[0])
            assert parts == paragraphs[first : first + len(parts)], (
                f"a chunk's paragraphs must be consecutive ({where})"
            )
            spans.append((first, first + len(parts) - 1))
        assert spans[0][0] == 0 and spans[-1][1] == len(paragraphs) - 1, (
            f"every paragraph must be in a chunk ({where})"
        )
        for (_, end), (start, new_end) in itertools.pairwise(spans):
            assert start <= end + 1 < new_end + 1, f"chunks must move forward, no gaps ({where})"
            assert sum(sizes[start : end + 1]) <= overlap, f"the overlap is too long ({where})"


# Retrieved chunks, best first; the blocks "[n] text" cost 3 more tokens than the text.
REFUNDS_0 = ("refunds.md#0", A)  # block: 14 tokens
REFUNDS_1 = ("refunds.md#1", B)  # 14
GIFT = ("gift-cards.md#0", C)  # 15
SHIPPING = ("shipping.md#2", D)  # 11
RETRIEVED = [REFUNDS_0, REFUNDS_1, GIFT, SHIPPING]


def test_build_context_numbers_the_sources_in_order():
    context, ids = build_context(RETRIEVED, 100)
    assert context == (f"[1] {A}\n\n[2] {B}\n\n[3] {C}\n\n[4] {D}"), (
        'each source is "[n] text", numbered from 1, and the blocks are joined by \\n\\n'
    )
    assert ids == ["refunds.md#0", "refunds.md#1", "gift-cards.md#0", "shipping.md#2"]
    assert build_context(RETRIEVED, 54) == (context, ids), "54 tokens fit all four exactly"


def test_build_context_skips_what_does_not_fit_and_keeps_going():
    assert build_context(RETRIEVED, 53) == (
        f"[1] {A}\n\n[2] {B}\n\n[3] {C}",
        ["refunds.md#0", "refunds.md#1", "gift-cards.md#0"],
    )
    assert build_context(RETRIEVED, 39) == (
        f"[1] {A}\n\n[2] {B}\n\n[3] {D}",
        ["refunds.md#0", "refunds.md#1", "shipping.md#2"],
    ), "11 tokens are left after two sources: skip GIFT (15) and take SHIPPING (11) as [3]"
    assert build_context(RETRIEVED, 38) == (f"[1] {A}\n\n[2] {B}", ["refunds.md#0", "refunds.md#1"])
    assert build_context(RETRIEVED, 13) == (f"[1] {D}", ["shipping.md#2"])
    assert build_context(RETRIEVED, 10) == ("", []), "when nothing fits, return ('', [])"
    assert build_context(RETRIEVED, 0) == ("", [])
    assert build_context([], 100) == ("", [])


def test_build_context_includes_each_chunk_once():
    merged = [REFUNDS_0, SHIPPING, REFUNDS_0, GIFT, SHIPPING]
    assert build_context(merged, 100) == (
        f"[1] {A}\n\n[2] {D}\n\n[3] {C}",
        ["refunds.md#0", "shipping.md#2", "gift-cards.md#0"],
    ), "skip a chunk whose id is already in the context"
    assert merged == [REFUNDS_0, SHIPPING, REFUNDS_0, GIFT, SHIPPING], "the input was changed"


def test_build_context_counts_past_nine():
    many = [(f"doc-{i}", f"Fact {i}.") for i in range(12)]  # each block: [n] 3 + 3 = 6
    context, ids = build_context(many, 72)
    assert ids == [f"doc-{i}" for i in range(12)]
    assert context.split("\n\n")[9:] == ["[10] Fact 9.", "[11] Fact 10.", "[12] Fact 11."]


def test_build_context_rejects_a_negative_budget():
    with pytest.raises(ValueError):
        build_context(RETRIEVED, -1)


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Refunds go back to your card [1] and take five to ten days [2].", [1, 2]),
        ("Gift cards become store credit [3][1].", [1, 3]),
        ("It takes five to ten days [2], as both pages say [2].", [2]),
        ("Store credit [1, 3], not cash [2,3].", [1, 2, 3]),
        ("Spaces are fine [ 2 ] and [1 , 3 ].", [1, 2, 3]),
        ("The twelfth source agrees [12].", [12]),
    ],
)
def test_check_citations_returns_the_sources_cited(answer, expected):
    assert check_citations(answer, 12) == expected, (
        "return each cited number once, in ascending order"
    )


@pytest.mark.parametrize(
    "answer",
    [
        "I can't find that in the help centre.",
        "See the [note] below.",
        "Use code [2a] at checkout.",
        "An empty pair [] is not a citation.",
        "Steps [1-3] cover it.",
        "Read the [refund policy](https://example.com/refunds).",
        "Two numbers [1 2] with no comma.",
        "A trailing comma [1,] is not one.",
        "Only a space [ ] inside.",
        "A double comma [1,,2] is not one.",
        "A leading comma [,2] is not one.",
    ],
)
def test_check_citations_ignores_what_is_not_a_citation(answer):
    assert check_citations(answer, 3) == [], "only brackets around comma-separated numbers count"


@pytest.mark.parametrize(
    ("answer", "source_count"),
    [
        ("Refunds take a week [4].", 3),
        ("Refunds take a week [0].", 3),
        ("Refunds take a week [1, 5].", 3),
        ("Refunds take a week [12].", 11),
        ("Refunds take a week [1].", 0),
    ],
)
def test_check_citations_rejects_a_number_that_is_not_a_source(answer, source_count):
    with pytest.raises(ValueError):
        check_citations(answer, source_count)


def test_check_citations_with_no_sources_and_no_citations():
    assert check_citations("I can't find that in the help centre.", 0) == []
