# Recall and latency

An approximate index misses some neighbours by design. You choose how many
in exchange for how fast, and the only way to choose well is to measure
both on your own data.

## Two kinds of recall

- **ANN recall@k:** of the true k nearest neighbours, which an exact
  search gives you, the share the index returned. It judges the index
  alone, and needs no labels, because the exact search is the answer key.
  The HNSW paper defines recall this way.
- **Retrieval recall@k:** of the documents a person marked relevant, the
  share in the top k, like the recall@5 of topic 8, Embeddings and semantic
  search (more in topic 10, RAG). It judges the embedding model and the
  whole pipeline.

An ANN recall of 0.95 at k = 10 means about one true neighbour in twenty is
missing, usually replaced by one only slightly farther away. Whether that
changes any answers depends on how many relevant passages sit near the cut.
A weak embedding model caps retrieval recall whatever the index does, so
measure both before blaming either.

## Measuring

1. Take a few hundred real queries. Don't use vectors already stored in
   the index: each finds itself, which flatters recall.
2. Compute their exact top k once, with a flat (brute-force) search that
   uses no index, and save it.
3. For each setting you try, such as `ef_search` at 20, 40, 80 and 160,
   record the mean recall and the latency at the median and the 95th
   percentile. Averages hide the slow queries users notice.
4. Pick the cheapest setting that meets your targets, for example
   recall@10 of at least 0.95 with a 95th percentile under 50 ms.

```python
import statistics
import time


def recall_at_k(found, exact):
    """The share of the exact top k that the index also returned."""
    if not exact:
        raise ValueError("no exact neighbours to compare with")
    return len(set(found) & set(exact)) / len(exact)


def measure(search, queries, truth, k):
    """Mean recall@k and p50 and p95 latency in ms, for one setting.

    search(query, k) returns ids; truth holds each query's exact ids.
    """
    if len(queries) < 2:
        raise ValueError("percentiles need at least two queries")
    recalls, times = [], []
    for query, exact in zip(queries, truth, strict=True):
        start = time.perf_counter()
        found = search(query, k)
        times.append((time.perf_counter() - start) * 1000)
        recalls.append(recall_at_k(found, exact[:k]))
    cuts = statistics.quantiles(times, n=100)
    return statistics.mean(recalls), cuts[49], cuts[94]
```

Time the search on the machine and data it will serve, after a warm-up
run, since a cold cache makes the first queries slow.

## What moves the curve

- **Query-time settings,** such as `ef_search` or `nprobe`, trade recall
  against latency on the same index, and many stores let you change them
  per query.
- **Build-time settings,** such as `M`, `ef_construction`, the number of
  lists or the compression, move the whole curve, at a price in memory
  and build time.
- **Filters** change the picture (page 4). A query that keeps 1% of the
  records behaves nothing like an unfiltered benchmark, so measure with
  the filters your users send.
- **The data itself.** As a collection grows or drifts, recall at a fixed
  setting can fall. Re-run the measurement on a schedule, like any other
  eval.

Public benchmarks help you draw up a shortlist. ANN-Benchmarks, by
Aumüller, Bernhardsson and Faithfull, plots recall against queries per
second for many libraries on standard datasets, and its authors found
that very different methods reach similar trade-offs. Your vectors, your
filters and your hardware decide the rest.

## Saying it in an interview

"We'd keep an exact search as the answer key, sweep `ef_search` on a few
hundred real queries, take the lowest value that holds recall@10 at 0.95
within our p95 budget, and re-check it every month." That shows you know
recall is a dial you set, and that you'd measure it rather than trust a
default or a vendor's chart.

Sources: [Malkov and Yashunin, HNSW](https://arxiv.org/abs/1603.09320),
[ANN-Benchmarks](https://ann-benchmarks.com/),
[ANN-Benchmarks paper](https://arxiv.org/abs/1807.05614),
[pgvector query options](https://github.com/pgvector/pgvector#query-options),
[Python statistics](https://docs.python.org/3/library/statistics.html).
