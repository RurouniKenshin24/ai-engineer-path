# Deep dive: the best 8 for every prefix

A lookup must return the 8 highest-scored suggestions that start with a
prefix, in microseconds. Scanning is out: the largest country has about
2.7 million suggestions, and a one-letter prefix may match a tenth of
them. Four structures avoid the scan.

## A trie with the best list at every node

A trie stores strings one character per step, so every completion of a
prefix lies below one node. Store at each node the IDs of the best
suggestions beneath it, and a lookup walks the prefix and reads a list:
no ranking at request time. Two choices keep it small:

- **Merge chains of single children** into one edge: a radix tree. Every
  node is then a suggestion's end or a branch, so N suggestions need fewer
  than 2N nodes. A prefix ending partway along an edge, such as `laufsc`
  on an edge `schuhe `, has the same completions as the node the edge
  leads to, so that node's list answers it.
- **Store nodes in flat arrays** of fixed-size records rather than as
  objects with pointers, which can cost several times as much.

```text
nodes        fewer than 2 x 8,000,000             under 16 million
per node     12 IDs x 4 bytes, edge and links     about 64 bytes
all nodes    16,000,000 x 64 bytes                about 1 GB
suggestions  8,000,000 x 50 bytes                 about 400 MB
in all       six countries                        about 1.4 GB
```

A node keeps 12 IDs so that 8 remain after the blocklist drops a few at
request time (page 4). A suggestion's 50 bytes hold its text, match key,
score and flags. One pass from the leaves up fills every list:

```python
import heapq


def fill_best(node, k=12):
    """Give every node the k best (score, text) pairs at or below it."""
    pool = [p for child in node.children for p in fill_best(child, k)]
    if node.suggestion is not None:
        pool.append(node.suggestion)
    node.best = heapq.nlargest(k, pool)
    return node.best
```

## Sorted lists

Sort the suggestions by match key, and a prefix's completions form one
run, found by two binary searches:

```python
from bisect import bisect_left


def prefix_run(keys, prefix):
    """Indexes [lo, hi) of the sorted keys that start with prefix."""
    lo = bisect_left(keys, prefix)
    hi = bisect_left(keys, prefix + "\U0010ffff")
    return lo, hi
```

A run may hold 270,000 entries. A segment tree over the scores finds a
run's best entry in about log N steps; that entry splits the run in two,
and a heap of the parts yields the best k after k splits. It adds only
2 x 8 million x 4 bytes, 64 MB, to the suggestions: the smallest layout
built in-house. Lookups do more work, but k can change per request. It
wins when memory is tight or k varies.

## A prefix table, or an FST

- **A prefix table** maps every prefix to its list, in a hash map or in a
  key-value store such as Redis or DynamoDB. That is a key per distinct
  prefix: at most 8 million x 22 = 176 million, perhaps half that once
  shared, several times the radix tree's memory. It wins when the index
  must live outside the servers, too big for one or shared by many
  services.
- **A finite state transducer (FST)** maps each string to an output, such
  as a weight, and can share endings as well as beginnings, so it packs
  tightest. Lucene builds minimal FSTs from sorted input; its weighted
  suggester "first traverses the prefix, then walks the n shortest
  paths". Elasticsearch calls its completion suggester's structures
  "costly to build and are stored in-memory" (both as of December 2026).
  It wins when a team would rather run a search engine than write an
  index format.

This design uses the radix tree: a lookup is a walk and a read, the lists
are built offline where mistakes can be caught, and 1.4 GB fits on every
server. The price is that k and the scores are fixed when the file is
built; page 6 rebuilds it daily.

## What a staff-level interviewer adds

- **"The index outgrows a server."** Split by country, then a big
  country's prefix table by hash of the prefix.
- **"Shoppers type a word from the middle."** Index each suggestion under
  every word start, about three times the entries, or use a search engine.
- **"A new language."** Germans type `ae` for `ä`; Turkish has a dotted
  and a dotless i. Each country needs its own normal form.

Sources: [Matani, prefix-based ranked autocomplete in O(k log n)](https://arxiv.org/abs/2110.15535),
[Lucene FST package](https://lucene.apache.org/core/10_6_1/core/org/apache/lucene/util/fst/package-summary.html),
[Lucene WFSTCompletionLookup](https://lucene.apache.org/core/10_6_1/suggest/org/apache/lucene/search/suggest/fst/WFSTCompletionLookup.html),
[Elasticsearch suggesters](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/search-suggesters).
