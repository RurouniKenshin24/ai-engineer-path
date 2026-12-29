import math
import random

import pytest
from solution import STOP_WORDS, cosine, hybrid_score, keyword_score, normalise, top_k

# No embedding model and no network: every "embedding" is a short vector written out here or
# drawn from a seeded random generator, so each expected score can be worked out by hand.


def _random_vectors(count: int, seed: int) -> list[list[float]]:
    rng = random.Random(seed)
    return [[rng.uniform(-1, 1) for _ in range(rng.randint(2, 12))] for _ in range(count)]


def test_stop_words_are_as_given():
    assert {"the", "how", "to", "what", "does", "my"} <= STOP_WORDS, (
        "keep the starter's STOP_WORDS: the tests rely on it"
    )
    assert "password" not in STOP_WORDS and "refund" not in STOP_WORDS


# cosine


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ([1, 0], [1, 0], 1.0),
        ([1, 0], [0, 1], 0.0),
        ([1, 0], [-1, 0], -1.0),
        ([1, 0], [1, 1], 1 / math.sqrt(2)),
        ([3, 4], [4, 3], 24 / 25),
        ([1, 2, 3], [-3, 0, 1], 0.0),
        ([0.5, -0.5, 0.5, -0.5], [1, 1, 1, 1], 0.0),
        ((1.0, 2.0, 2.0), (2.0, 1.0, 2.0), 8 / 9),
    ],
    ids=[
        "same",
        "orthogonal",
        "opposite",
        "45-degrees",
        "3-4-5",
        "orthogonal-3d",
        "orthogonal-4d",
        "tuples",
    ],
)
def test_cosine_of_known_pairs(a, b, expected):
    assert cosine(a, b) == pytest.approx(expected, abs=1e-12)


def test_cosine_ignores_length_and_keeps_direction():
    assert cosine([1, 2], [10, 20]) == pytest.approx(1.0), "same direction, any length: 1.0"
    assert cosine([1, 2], [-0.1, -0.2]) == pytest.approx(-1.0), "opposite directions: -1.0"
    assert cosine([2, 1], [1, 3]) == pytest.approx(cosine([20, 10], [0.5, 1.5])), (
        "scaling either vector by a positive number must not change the cosine"
    )


def test_cosine_is_not_rounded():
    assert cosine([1, 0], [1, 2]) == pytest.approx(1 / math.sqrt(5), abs=1e-12), (
        "return the exact value, 0.4472135954999579, not a rounded one"
    )


def test_cosine_stays_within_minus_one_and_one():
    # A vector against a multiple of itself is 1.0 (or -1.0) in exact maths, but floating-point
    # rounding often lands a hair outside, such as 1.0000000000000002.
    for v in _random_vectors(500, seed=8):
        for scale in (1, 3, 0.1):
            same = cosine(v, [scale * x for x in v])
            opposite = cosine(v, [-scale * x for x in v])
            assert -1.0 <= same <= 1.0, f"cosine({v}, {scale} * itself) = {same!r}: clamp it"
            assert -1.0 <= opposite <= 1.0, f"cosine of opposite vectors = {opposite!r}: clamp it"
            assert same == pytest.approx(1.0) and opposite == pytest.approx(-1.0)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ([1, 2, 3], [1, 2]),
        ([1], [1, 0]),
        ([], []),
        ([0, 0], [1, 1]),
        ([1, 1], [0, 0]),
        ([0.0, 0.0, 0.0], [0.0, 0.0, 0.0]),
    ],
    ids=[
        "dims-3-and-2",
        "dims-1-and-2",
        "both-empty",
        "zero-vector-first",
        "zero-vector-second",
        "both-zero",
    ],
)
def test_cosine_rejects_mismatched_empty_and_zero_vectors(a, b):
    with pytest.raises(ValueError):
        cosine(a, b)


# normalise


def test_normalise_divides_by_the_length():
    assert normalise([3, 4]) == pytest.approx([0.6, 0.8])
    assert normalise([0, -2]) == pytest.approx([0.0, -1.0]), "signs stay as they are"
    assert normalise([2, 2, 2, 2]) == pytest.approx([0.5, 0.5, 0.5, 0.5])
    assert normalise([5]) == pytest.approx([1.0])
    assert normalise([0.6, 0.8]) == pytest.approx([0.6, 0.8]), "a unit vector stays the same"


def test_normalise_gives_length_one_and_the_same_direction():
    for v in _random_vectors(200, seed=1):
        unit = normalise(v)
        assert len(unit) == len(v)
        assert math.hypot(*unit) == pytest.approx(1.0), f"normalise({v}) must have length 1"
        assert cosine(v, unit) == pytest.approx(1.0), "normalising must keep the direction"


def test_dot_product_of_normalised_vectors_is_the_cosine():
    vectors = _random_vectors(100, seed=2)
    for a, b in zip(vectors[::2], vectors[1::2], strict=True):
        if len(a) != len(b):
            b = (b * 12)[: len(a)]
        dot = sum(x * y for x, y in zip(normalise(a), normalise(b), strict=True))
        assert dot == pytest.approx(cosine(a, b)), "on unit vectors, dot product = cosine"


def test_normalise_returns_a_new_list_of_floats():
    original = [3, 4]
    result = normalise(original)
    assert original == [3, 4], "normalise must not change its argument"
    assert result is not original
    assert isinstance(result, list), "return a list, even for a tuple argument"
    assert all(isinstance(x, float) for x in result), "every number in the result is a float"
    unit = normalise((1, 0, 0))
    assert unit == [1.0, 0.0, 0.0]
    assert all(isinstance(x, float) for x in unit), "zeros become 0.0 too"


@pytest.mark.parametrize("v", [[], [0], [0, 0, 0], [0.0, -0.0]], ids=["empty", "0", "000", "-0"])
def test_normalise_rejects_empty_and_zero_vectors(v):
    with pytest.raises(ValueError):
        normalise(v)


# top_k


def _ids(results):
    return [item_id for item_id, _ in results]


DOCS = {
    "refund": [0.1, 0.9, 0.1],
    "delivery": [0.0, 0.2, 0.9],
    "password": [0.9, 0.1, 0.0],
    "invoice": [0.2, 0.8, 0.3],
}


def test_top_k_orders_by_cosine_best_first():
    results = top_k([0.2, 1.0, 0.0], DOCS, k=4)
    assert _ids(results) == ["refund", "invoice", "password", "delivery"]
    for item_id, score in results:
        assert score == pytest.approx(cosine([0.2, 1.0, 0.0], DOCS[item_id])), (
            f"the score for {item_id!r} must be the cosine of the query and its vector"
        )


def test_top_k_returns_id_and_score_pairs():
    results = top_k([1, 0, 0], DOCS, k=1)
    assert isinstance(results, list)
    assert len(results) == 1
    item_id, score = results[0]
    assert item_id == "password"
    assert score == pytest.approx(0.9 / math.sqrt(0.82))


def test_top_k_keeps_at_most_k():
    assert _ids(top_k([0.2, 1.0, 0.0], DOCS, k=2)) == ["refund", "invoice"]
    assert len(top_k([0.2, 1.0, 0.0], DOCS, k=10)) == 4, "fewer items than k: return them all"


def test_top_k_uses_cosine_not_the_dot_product():
    items = {"long": [10.0, 5.0], "short": [1.0, 0.1]}
    # Dot products with the query: long 10.0, short 1.0. Cosines: long 0.894, short 0.995.
    assert _ids(top_k([1.0, 0.0], items, k=2)) == ["short", "long"], (
        "rank by cosine: a long vector must not win just because it is long"
    )


def test_top_k_breaks_ties_by_id():
    same = [0.3, 0.4, 0.5]
    items = {"c": same, "a": [0.5, 0.4, 0.3], "b": list(same), "d": [-1.0, 0.0, 0.0]}
    results = top_k([0.3, 0.4, 0.5], items, k=4)
    assert _ids(results) == ["b", "c", "a", "d"], (
        "b and c have the same score, so they come in ascending order of id"
    )
    assert _ids(top_k([0.3, 0.4, 0.5], items, k=1)) == ["b"], "the tie is broken before the cut"


def test_top_k_ties_order_ids_as_strings():
    items = {"doc-2": [1, 1], "doc-10": [1, 1], "doc-1": [1, 1]}
    assert _ids(top_k([1, 1], items, k=3)) == ["doc-1", "doc-10", "doc-2"]


def test_top_k_of_no_items_is_empty():
    assert top_k([1.0, 0.0], {}, k=3) == []


@pytest.mark.parametrize("k", [0, -1])
def test_top_k_rejects_k_below_one(k):
    with pytest.raises(ValueError):
        top_k([1.0, 0.0], {"a": [1.0, 0.0]}, k=k)
    with pytest.raises(ValueError):
        top_k([1.0, 0.0], {}, k=k)


def test_top_k_passes_on_cosine_errors():
    with pytest.raises(ValueError):
        top_k([1.0, 0.0], {"a": [1.0, 0.0], "b": [1.0, 0.0, 0.0]}, k=1)
    with pytest.raises(ValueError):
        top_k([1.0, 0.0], {"a": [1.0, 0.0], "zero": [0.0, 0.0]}, k=1)
    with pytest.raises(ValueError):
        top_k([0.0, 0.0], {"a": [1.0, 0.0]}, k=1)


def test_top_k_does_not_change_items():
    items = {name: list(vector) for name, vector in DOCS.items()}
    top_k([0.2, 1.0, 0.0], items, k=2)
    assert items == DOCS, "top_k must not change items"
    assert list(items) == list(DOCS)


# keyword_score


@pytest.mark.parametrize(
    ("query", "text", "expected"),
    [
        ("reset password", "How do I reset my password?", 1.0),
        ("REFUND", "Our refund policy", 1.0),
        ("refund policy", "Refund within 30 days", 0.5),
        ("refund policy shipping", "Our refund policy", 2 / 3),
        ("cancel order", "Track a late delivery", 0.0),
    ],
    ids=["all-terms", "any-case", "half", "two-of-three", "none"],
)
def test_keyword_score_is_the_share_of_query_terms_found(query, text, expected):
    assert keyword_score(query, text) == pytest.approx(expected, abs=1e-12)


def test_keyword_score_is_not_rounded():
    assert keyword_score("refund policy shipping", "Our refund policy") == pytest.approx(
        2 / 3, abs=1e-12
    ), "return 2 / 3 exactly, 0.6666666666666666, not a rounded 0.67"


def test_keyword_score_matches_whole_terms_only():
    assert keyword_score("pass", "Reset your password") == 0.0, "'pass' is not 'password'"
    assert keyword_score("password", "pass the word") == 0.0


def test_keyword_score_leaves_stop_words_out_of_the_query():
    assert keyword_score("how to reset the password", "password reset steps") == 1.0, (
        "the query's terms are only 'reset' and 'password'"
    )
    assert keyword_score("what is the refund policy", "refund") == 0.5, (
        "the query's terms are 'refund' and 'policy'"
    )


def test_keyword_score_counts_each_term_once():
    assert keyword_score("refund refund policy", "refund") == 0.5, (
        "a repeated query word is one term: 1 of 2 terms found"
    )
    assert keyword_score("refund policy", "refund refund refund") == 0.5, (
        "repeating a term in the text does not raise the score"
    )


def test_keyword_score_splits_on_everything_but_letters_and_digits():
    assert keyword_score("ERR-1042", "Error ERR 1042 at sign-in") == 1.0, (
        "'-' separates terms: the query's terms are 'err' and '1042'"
    )
    assert keyword_score("ERR-1042", "Error ERR1042 at sign-in") == 0.0, (
        "'err1042' is one term, which is neither 'err' nor '1042'"
    )
    assert keyword_score("reset_token", "the token used to reset") == 1.0, (
        "'_' separates terms too: the query's terms are 'reset' and 'token'"
    )
    assert keyword_score("refund?!", "(refund)") == 1.0


def test_keyword_score_handles_letters_beyond_ascii():
    assert keyword_score("Привет", "привет, мир") == 1.0, "letters in any script make terms"
    assert keyword_score("café", "Le Café de Flore") == 1.0


@pytest.mark.parametrize(
    ("query", "text"),
    [
        ("", "refund policy"),
        ("   ", "refund policy"),
        ("?!", "refund policy"),
        ("the of to", "the of to"),
        ("refund", ""),
    ],
    ids=["empty-query", "blank-query", "punctuation-only", "only-stop-words", "empty-text"],
)
def test_keyword_score_of_nothing_to_match_is_zero(query, text):
    assert keyword_score(query, text) == 0.0


# hybrid_score


def test_hybrid_score_weights_the_two_scores():
    assert hybrid_score(0.8, 0.4, alpha=0.25) == pytest.approx(0.5)
    assert hybrid_score(0.8, 0.4, alpha=0.5) == pytest.approx(0.6)
    assert hybrid_score(0.9, 0.2, alpha=1 / 3) == pytest.approx(0.3 + 0.4 / 3, abs=1e-12), (
        "do not round the result"
    )


def test_hybrid_score_ends_are_one_score_alone():
    assert hybrid_score(0.8, 0.4, alpha=1.0) == pytest.approx(0.8), "alpha 1: vector score only"
    assert hybrid_score(0.8, 0.4, alpha=0.0) == pytest.approx(0.4), "alpha 0: keyword score only"


def test_hybrid_score_does_not_clamp():
    assert hybrid_score(-0.5, 0.0, alpha=1.0) == pytest.approx(-0.5), (
        "a cosine can be negative; keep it"
    )
    assert hybrid_score(-0.5, 1.0, alpha=0.5) == pytest.approx(0.25)


@pytest.mark.parametrize("alpha", [-0.1, 1.1, 2, -1])
def test_hybrid_score_rejects_alpha_outside_zero_to_one(alpha):
    with pytest.raises(ValueError):
        hybrid_score(0.5, 0.5, alpha=alpha)


# All together: a tiny help centre


ARTICLES = {
    "password": ("Reset a forgotten password", [0.9, 0.1, 0.0]),
    "e1042": ("Error E-1042: your session expired, sign in again", [0.6, 0.0, 0.3]),
    "refund": ("Ask for a refund", [0.1, 0.9, 0.1]),
    "delivery": ("Track a late delivery", [0.0, 0.2, 0.9]),
}


def _search(query: str, query_vector: list[float], alpha: float) -> list[str]:
    scored = {
        name: hybrid_score(cosine(query_vector, vector), keyword_score(query, text), alpha)
        for name, (text, vector) in ARTICLES.items()
    }
    return sorted(scored, key=lambda name: (-scored[name], name))


def test_hybrid_search_finds_the_error_code_the_vectors_miss():
    query = "what does E-1042 mean"
    vector = [0.7, 0.2, 0.1]  # the model knows the query is about signing in, not the code
    assert _search(query, vector, alpha=1.0)[0] == "password", (
        "vector search alone ranks the password article first"
    )
    assert _search(query, vector, alpha=0.5)[0] == "e1042", (
        "with half the weight on keywords, the article naming E-1042 comes first"
    )
