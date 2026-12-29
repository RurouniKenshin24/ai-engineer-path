# Consistent hashing and hot keys

Hash modulo the node count moves almost every key when nodes change
(page 4). Consistent hashing, from a 1997 paper by Karger and colleagues
on web caching, moves only the keys it must.

## The ring

Treat the hash range as a circle. Hash each node to one or more points on
it, and each key too; a key belongs to the node at the first point
clockwise at or after its hash, wrapping past the top.

```text
 0                                                       2^64 - 1
 ├── A1 ── k1 ─► B1 ── C1 ── k2 ─► A2 ── k3 ─► B2 ── C2 ── k4 ──┐
 ▲                                                              │
 └──────────────────── k4 wraps round to A1 ◄───────────────────┘
```

The diagram unrolls the ring: nodes A, B and C have two points each; k1
and k3 go to B, k2 to A, and k4 wraps round to A1.

A joining node takes only the keys just before its points; a leaving
node's keys pass to the next points clockwise. So adding one node to N
moves about 1 key in N + 1. With the exercise's ring, nodes `node-0` to
`node-9` and keys `user:0` to `user:9999`, adding `node-10` moved 839
keys; hash modulo the node count moved 9,097.

## Virtual nodes

With one point per node, the arcs vary wildly: those 10 nodes got 24 to
3,071 of the 10,000 keys, against 808 to 1,170 with 100 points each.
Virtual nodes also spread a departure: with 100 points, `node-3`'s 903
keys went to all 9 others; with one point, all 1,486 went to one
neighbour. A bigger machine can take more points. The cost is a bigger map
to share; the Dynamo paper describes a move to fixed, equal partitions, a
share per node.

To keep N copies, walk clockwise and take the first N distinct nodes,
skipping further points of chosen nodes, as the Dynamo paper describes.

## Other schemes

- **Rendezvous hashing:** each key scores every node with a hash of key
  and node, and takes the highest. Only a leaving node's keys move, with
  no ring to keep, but a lookup hashes once per node. It wins for a few
  dozen nodes, such as a client choosing a cache.
- **Jump consistent hash** (Lamping and Veach, 2014): no memory, fast and
  even, but nodes are numbered 0 to n - 1 and come and go only at the
  end. It suits storage shards that grow, not caches that fail at random.
- **A fixed slot table** (page 4) wins when operators move load by hand;
  the ring wins when nodes change often and there is no central map.

## Hot keys

Partitioning spreads keys, not the load on one key. A celebrity's profile
or a global counter lands on one partition under any scheme. Find hot keys
with per-key metrics or sampling, then:

- **Read-hot:** cache the key in front of the database (topic 3, Caching
  and queues), or serve it from many replicas. If one cache node can't
  keep up, copy it under names `profile:42#0` to `#7` that land on
  different nodes, read one at random, and update or delete every copy on
  a write; or keep it a second or two in each app server's memory.
- **Write-hot:** split it. Assume a partition takes 4,000 writes a second
  and a viral post draws 30,000 likes a second at its peak:
  30,000 / 4,000 = 7.5, so the counter needs at least 8 sub-keys. Take 16
  for headroom: add each like to one of `likes:post9#0` to
  `likes:post9#15` at random, check that no partition holds more than
  two, and sum all 16 on read. Writes spread, but each read costs 16
  lookups, so split only hot keys. Or add up likes in the app and write a
  total each second, losing up to a second of likes in a crash.
- **One abusive client:** rate-limit it (topic 4, Consistency and
  reliability).

Sources: [Karger et al., Consistent Hashing and Random Trees](https://www.cs.princeton.edu/courses/archive/fall09/cos518/papers/chash.pdf),
[Dynamo paper](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf),
[Rendezvous hashing (Wikipedia)](https://en.wikipedia.org/wiki/Rendezvous_hashing),
[Lamping and Veach, A Fast, Minimal Memory, Consistent Hash Algorithm](https://arxiv.org/abs/1406.2294),
[DynamoDB write sharding](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-partition-key-sharding.html).
