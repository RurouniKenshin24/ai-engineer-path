# Semantic, keyword and hybrid search

Semantic search finds text by meaning, and keyword search finds it by the
words it contains. Each catches what the other misses, so production search
often runs both.

## Semantic search

It works in two phases:

- **Indexing, ahead of time:** split the documents into passages, embed
  each passage, using the document setting where the model has one, and
  store every vector with the passage's id and text.
- **Querying, on each request:** embed the query with the same model and
  the query setting, score it against the stored vectors and return the
  best k.

The simplest search compares the query with every stored vector. It is
exact, and for a modest collection, from thousands up to perhaps a few
hundred thousand vectors with a numerical library, it can be fast enough.
Past that, approximate indexes give up a little recall for large gains in
speed (topic 9, Vector databases).

```python
import heapq


def search(query, index, k=5):
    """index maps id -> unit vector; query is a unit vector too.

    Returns the best k (id, score) pairs; ties go to the smaller id.
    """
    scores = {
        doc_id: sum(q * d for q, d in zip(query, vec, strict=True))
        for doc_id, vec in index.items()
    }
    return heapq.nsmallest(
        k, scores.items(), key=lambda pair: (-pair[1], pair[0])
    )
```

## Keyword search

Classic search engines keep an inverted index: for every term, the list of
documents that contain it. BM25, the default ranking function in
Elasticsearch and other engines built on Lucene, scores a document higher
when a query term appears in it more often, with less gained from each
repeat, when the term is rare across the collection, and when the document
is shorter than average. Its scores have no fixed range and depend on the
whole collection.

The two approaches fail in different places:

- **Keyword search wins** on exact strings: error codes, product numbers,
  names and new terms the embedding model has never seen. It needs no
  model, and you can see exactly why a document matched.
- **Semantic search wins** on paraphrases and synonyms ("can't sign in"
  finds "reset your password"), on questions worded unlike their answers,
  and across languages, with a multilingual model.

## Hybrid search

Hybrid search runs both and merges the two ranked lists. There are two
common ways to merge:

- **Weighted scores:** rescale each list's scores to a shared range, often
  0 to 1 by min-max scaling, then add them with a weight. As of December
  2026, Weaviate, for example, calls the weight `alpha`, where 1 is pure
  vector search and 0 pure keyword search. The weight needs tuning on your
  queries.
- **Reciprocal rank fusion (RRF):** ignore the scores and give each
  document 1 / (k + rank) for every list it appears in, adding them up,
  where k is a constant that softens the lead of the top ranks. Cormack,
  Clarke and Büttcher proposed it in 2009 with k = 60, which is also
  Elasticsearch's default as of December 2026. Ranks need no rescaling,
  which makes RRF a sturdy default.

Weighted scores need care at the edges: a list whose scores are all equal,
or a document that only one search found.

```python
def min_max(scores):
    """Rescale to 0..1; if every score is equal, all become 1.0."""
    if not scores:
        return {}
    low, high = min(scores.values()), max(scores.values())
    if high == low:
        return dict.fromkeys(scores, 1.0)
    return {d: (s - low) / (high - low) for d, s in scores.items()}


def fuse(vector, keyword, alpha=0.5):
    """Weighted hybrid scores; a document missing from a list gets 0."""
    v, kw = min_max(vector), min_max(keyword)
    return {
        d: alpha * v.get(d, 0.0) + (1 - alpha) * kw.get(d, 0.0)
        for d in v.keys() | kw.keys()
    }
```

## Measure it

Hybrid search usually helps, but not on every collection. Use the labelled
queries from page 3 to compare keyword, vector and hybrid search, and to
tune `alpha` or the number of candidates each search contributes. A
reranker can then reorder the merged shortlist (topic 10, RAG).

Sources: [Sentence Transformers semantic search](https://sbert.net/examples/sentence_transformer/applications/semantic-search/README.html),
[BM25 explained (Elastic)](https://www.elastic.co/blog/practical-bm25-part-2-the-bm25-algorithm-and-its-variables),
[Elasticsearch RRF](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion),
[Weaviate hybrid search](https://docs.weaviate.io/weaviate/search/hybrid).
