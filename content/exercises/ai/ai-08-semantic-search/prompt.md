# Semantic search

Your company's help centre has a few hundred articles, and its search box matches words.
A customer who types "I can't get into my account" finds nothing, because the article they
need is called "Reset a forgotten password". So the team embeds every article with an
embedding model, embeds each query with the same model, and ranks the articles by how close
their vectors are to the query's. Now paraphrases work, but a new problem appears: a customer
who pastes the error code "E-1042" gets the general sign-in articles first, because the model
has no idea what that code means. The fix is hybrid search: score each article by meaning and
by keywords, and blend the two scores.

Calling the embedding model and storing the vectors are someone else's job. You get the
vectors as lists of numbers, and write the scoring and ranking.

## Task

The starter gives you `STOP_WORDS`, a set of common words. Use it as it is.

Write `cosine(a, b)`. It returns the cosine similarity of two vectors, `a` and `b`, which are
sequences of numbers (`int` or `float`): their dot product divided by the product of their
lengths, where a vector's length is the square root of the sum of its squares.

- Raise `ValueError` if the vectors have different dimensions (numbers of elements), if
  they are empty, or if either is a zero vector (every number 0), which has no direction.
- The result is between -1.0 and 1.0. Floating-point rounding can push it a hair outside, to
  `1.0000000000000002` for example, so clamp it into that range. Don't round it otherwise.

Write `normalise(v)`. It returns `v` scaled to length 1: a new list of floats, each number of
`v` divided by `v`'s length. The direction stays the same and `v` is not changed. Raise
`ValueError` if `v` is empty or a zero vector. (For two normalised vectors, the dot product
and the cosine are the same number, which is why stored embeddings are often normalised
once, up front.)

Write `top_k(query, items, k)`. `items` is a dict from an id (a `str`) to a vector. It returns
the `k` items closest to `query`, as a list of `(id, score)` tuples, where `score` is
`cosine(query, vector)`.

- Highest score first. Equal scores come in ascending order of id, compared as strings, and
  ties are ordered before the list is cut to `k`, so the same query always gives the same
  answer.
- If there are fewer than `k` items, return them all. If `items` is empty, return `[]`.
- Raise `ValueError` if `k` is less than 1, even when `items` is empty. Let a `ValueError`
  from `cosine` (a vector of another dimension, a zero vector) go through.
- Don't change `items`.

Write `keyword_score(query, text)`. It returns the share of the query's terms that appear in
`text`, a float from 0.0 to 1.0:

1. Split each string into terms: lower-case it with `str.lower()`, then take every run of
   letters and digits (characters for which `str.isalnum()` is true) as a term. Everything
   else separates terms, including `_` and `-`, so `ERR-1042` is the two terms `err` and
   `1042`. Letters from any script count.
2. The query's terms are its distinct terms that are not in `STOP_WORDS`. A word repeated in
   the query counts once.
3. Return how many of the query's terms are among the text's terms, divided by how many the
   query has. Only whole terms match: `pass` does not match `password`. Don't round.
4. If the query has no terms left, return 0.0.

Write `hybrid_score(vector_score, keyword_score, alpha)`. It returns
`alpha * vector_score + (1 - alpha) * keyword_score`. `alpha` is the weight given to the
vector score: 1 is vector search alone, 0 is keyword search alone. Raise `ValueError` if
`alpha` is below 0 or above 1. Don't round or clamp the result: a cosine can be negative.

This keyword score is deliberately simple. Real keyword search usually uses BM25, which also
weighs rare terms above common ones and adjusts for document length, and its scores have no
fixed range, so they have to be rescaled before a weighted blend like this one. Here both
scores already fall in a fixed range, so the exercise blends them directly. Real systems that
blend scores usually still rescale each list per query (page 4 of the lesson), because one
model's cosines can bunch in a narrow band.

## Examples

```python
cosine([1, 0], [1, 1])      # 0.7071067811865475, that is 1 / sqrt(2)
cosine([3, 0], [5, 0])      # 1.0: same direction, the length doesn't matter
cosine([1, 0], [-1, 0])     # -1.0
cosine([1, 2, 3], [1, 2])   # raises ValueError: dimensions 3 and 2
cosine([0, 0], [1, 1])      # raises ValueError: a zero vector

normalise([3, 4])           # [0.6, 0.8]
normalise([0, 0])           # raises ValueError
```

```python
docs = {
    "refund": [0.1, 0.9, 0.1],
    "delivery": [0.0, 0.2, 0.9],
    "password": [0.9, 0.1, 0.0],
    "invoice": [0.2, 0.8, 0.3],
}
top_k([0.2, 1.0, 0.0], docs, k=2)
# [("refund", 0.990...), ("invoice", 0.938...)]

top_k([2, 0], {"doc-2": [1, 0], "doc-10": [1, 0], "doc-1": [1, 0]}, k=3)
# [("doc-1", 1.0), ("doc-10", 1.0), ("doc-2", 1.0)]: a tie, so by id

top_k([1.0, 0.0], {}, k=3)  # []
top_k([1.0, 0.0], {}, k=0)  # raises ValueError
```

```python
keyword_score("how to reset the password", "Password reset steps")  # 1.0
keyword_score("refund policy shipping", "Our refund policy")  # 0.6666666666666666
keyword_score("ERR-1042", "Error ERR 1042 at sign-in")         # 1.0
keyword_score("pass", "Reset your password")                   # 0.0
keyword_score("the of to", "the of to")                        # 0.0: no terms left

hybrid_score(0.8, 0.4, alpha=0.25)  # 0.5
hybrid_score(0.8, 0.4, alpha=1.0)   # 0.8
hybrid_score(0.8, 0.4, alpha=1.5)   # raises ValueError
```

## Constraints

- Vectors have at most 4,096 numbers, and every number is finite.
- `items` holds at most 10,000 vectors.
- Strings are at most 10,000 characters.
