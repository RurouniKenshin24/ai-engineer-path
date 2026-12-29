from collections.abc import Mapping, Sequence

# Given: the words keyword_score leaves out of a query. Keep the set as it is.

STOP_WORDS = frozenset(
    {"a", "an", "and", "do", "does", "how", "i", "in", "is", "my", "of", "the", "to", "what"}
)


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Return the cosine similarity of two vectors: dot(a, b) / (|a| * |b|).

    a and b hold numbers (int or float). Raise ValueError if they have different dimensions
    (len(a) != len(b)), if they are empty, or if either is a zero vector (every number 0),
    which has no direction.
    Clamp the result to the range -1.0 to 1.0, because floating-point rounding can push it a
    hair outside (1.0000000000000002); do not round it otherwise.
    """
    raise NotImplementedError


def normalise(v: Sequence[float]) -> list[float]:
    """Return v scaled to length 1, as a new list of floats.

    Divide every number by v's length, its Euclidean norm (the square root of the sum of the
    squares). The direction stays the same, and v itself is not changed. Raise ValueError if
    v is empty or a zero vector.
    """
    raise NotImplementedError


def top_k(
    query: Sequence[float], items: Mapping[str, Sequence[float]], k: int
) -> list[tuple[str, float]]:
    """Return the k items most similar to query, as (id, score) pairs, best first.

    items maps each id to its vector, and an item's score is cosine(query, vector). Sort by
    score, highest first; give equal scores in ascending order of id, before cutting to k.
    Return every item if there are fewer than k, and [] if items is empty. Raise ValueError if
    k is less than 1, even when items is empty. A ValueError from cosine (a vector of another
    dimension, a zero vector) is not caught. Do not change items.
    """
    raise NotImplementedError


def keyword_score(query: str, text: str) -> float:
    """Return the share of the query's terms that appear in text, from 0.0 to 1.0.

    Terms: lower-case the string with str.lower(), then take every run of letters and digits
    (characters for which str.isalnum() is true) as a term. Everything else, "_" and "-"
    included, separates terms. The query's terms are its distinct terms that are not in
    STOP_WORDS. Return how many of them are among text's terms, divided by how many there
    are, not rounded. Only whole terms match: "pass" does not match "password". If the query
    has no terms, return 0.0.
    """
    raise NotImplementedError


def hybrid_score(vector_score: float, keyword_score: float, alpha: float) -> float:
    """Return alpha * vector_score + (1 - alpha) * keyword_score.

    alpha is the weight of the vector score: 1 means the vector score alone, 0 the keyword
    score alone. Raise ValueError if alpha is below 0 or above 1. Do not round or clamp the
    result.
    """
    raise NotImplementedError
