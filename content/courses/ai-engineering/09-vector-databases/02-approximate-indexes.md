# Approximate indexes

An approximate nearest neighbour index gives up a little recall, the share
of the true top k that it finds, for reading far fewer vectors. Two families
dominate, graphs and clusters, and either can compress its vectors.

## HNSW: a graph you walk

Hierarchical Navigable Small World graphs (Malkov and Yashunin) link each
vector to a few of its nearest neighbours. A search starts at an entry point
and steps to whichever neighbour is closer to the query until none is. One
flat graph can need many steps, so HNSW stacks layers: every vector is in
the bottom one, and each layer above holds a random, exponentially smaller
subset, like the express lanes of a skip list. A query crosses the sparse
top layers in long hops, then refines at the bottom.

Three parameters matter:

- **M,** the number of links per vector on each layer, often doubled on the
  bottom one. More links raise recall and memory. The paper suggests 5 to
  48, at roughly 60 to 450 bytes of links per vector.
- **ef_construction,** how many candidates the build weighs when choosing
  links: higher makes a better graph, more slowly.
- **ef_search** (ef in the paper), how many candidates a query keeps while
  it walks. It is the main dial between recall and speed at query time,
  and it should be at least k.

HNSW needs no training and takes inserts one at a time. pgvector's docs rate
its trade-off between speed and recall above IVF's, and as of December 2026
it is Weaviate's default index. Its costs: the graph must sit in memory to
be fast, builds are slow, and deletes are awkward, because removing a node
cuts the paths through it (page 5).

## IVF: clusters you probe

An inverted file index (IVF) runs k-means on the vectors, or a sample of
them, to find `nlist` centroids, and files every vector under its nearest
one. A query compares itself with the centroids and scans only the
`nprobe` closest lists; with `nprobe` equal to `nlist`, it is exact again.

```python
import heapq


def ivf_search(query, centroids, lists, nprobe, k, score):
    """Scan only the lists whose centroids score best for the query.

    lists[i] holds the (id, vector) pairs filed under centroids[i];
    fewer than k pairs in those lists means fewer than k results.
    """
    nearest = heapq.nlargest(
        nprobe,
        range(len(centroids)),
        key=lambda i: score(query, centroids[i]),
    )
    candidates = [pair for i in nearest for pair in lists[i]]
    return heapq.nlargest(
        k, candidates, key=lambda pair: score(query, pair[1])
    )
```

IVF builds quickly and needs little memory beyond the vectors. But a true
neighbour just across a cluster boundary is missed unless `nprobe` reaches
its list, and the centroids are learned from the data, so build the index
after loading. Vectors added later go to the nearest existing centroid: if
new data drifts away from what the index was trained on, lists grow
lopsided and recall falls until you rebuild.

## Compression

Topic 8, Embeddings and semantic search, stored fewer bits per number, and
indexes compress too. Product quantization (Jégou, Douze and Schmid) splits
each vector into `m` pieces, runs k-means within each piece's subspace, and
stores only the number of the nearest centroid for each piece, usually one
byte. At `m = 96`, a 1,536-number vector of 32-bit floats shrinks from 6,144
bytes to 96. Distances to the codes stay approximate even when the query
keeps full precision, as in topic 8, so many systems fetch extra candidates
and rescore them with the original vectors (pgvector's docs call it
re-ranking). IVF with product quantization fits very large collections in
memory, while graph indexes built for SSDs, such as DiskANN (Subramanya and
others), keep most of the data on disk.

Defaults are a fair start: as of version 1.0 (December 2026), pgvector's
HNSW uses `m = 16`, `ef_construction = 64` and `ef_search = 40`. Its indexes
take `vector` columns of up to 2,000 dimensions, or 4,000 as `halfvec`, so a
3,072-number embedding (topic 8) needs a `halfvec` cast or fewer dimensions.
Then measure, as page 3 shows.

Sources: [HNSW paper](https://arxiv.org/abs/1603.09320),
[hnswlib parameters](https://github.com/nmslib/hnswlib/blob/master/ALGO_PARAMS.md),
[FAISS indexes](https://github.com/facebookresearch/faiss/wiki/Faiss-indexes),
[FAISS IVF](https://github.com/facebookresearch/faiss/wiki/Faster-search),
[Oracle on IVF drift](https://docs.oracle.com/en/database/oracle/oracle-database/23/vecse/inverted-file-flat-vector-indexes-online-rebuild.html),
[product quantization](https://ieeexplore.ieee.org/document/5432202),
[DiskANN](https://papers.nips.cc/paper/2019/hash/09853c7fb1d3f8ee67a61b6bf4a7f8e6-Abstract.html),
[pgvector](https://github.com/pgvector/pgvector),
[Weaviate vector indexes](https://docs.weaviate.io/weaviate/concepts/vector-index).
