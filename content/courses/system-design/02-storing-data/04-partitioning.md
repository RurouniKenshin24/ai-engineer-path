# Partitioning and sharding

Replicas copy all the data, adding read capacity but no room or write
capacity. When the data or the write rate outgrows one machine, split it:
each row lives in one partition, and each partition sits on a node,
usually with replicas of its own. "Shard" means the same thing.
PostgreSQL's declarative partitioning, by contrast, keeps partitions on
the same server by default, as of December 2026: it eases dropping old
data but adds no machine.

## The partition key

The partition key decides which queries touch one partition and which
touch all. Pick it from the main access patterns, so most requests need
one partition and data and load spread evenly.

**Range partitioning** gives each partition a run of keys in order: A to
F, G to M, or a week of dates. It wins for range scans, such as "every
report from yesterday". Ranges split as they grow: Bigtable's 2006 paper
describes tablets of about 100 to 200 MB each by default. The risk is keys
that only go up, such as timestamps: every new write lands in the last
range.

**Hash partitioning** places each key by a hash of it. Keys spread evenly,
even ones that only go up, but neighbouring keys scatter, so a range scan
must ask every partition.

A compound key gets both: hash the first part to pick the partition, and
sort by the second within it. As of December 2026, Cassandra's partition
key and clustering columns, and DynamoDB's partition key and sort key,
work this way. The health reports use (locker id, day) as the partition
key and time as the sort key: one locker's day is one read, no partition
grows forever, and 40,000 lockers spread writes everywhere.

```text
 range by time    ┌─────┐ ┌─────┐ ┌─────┐ ┌─────┐
                  │ Mon │ │ Tue │ │ Wed │ │ Thu │◄── every new write
                  └─────┘ └─────┘ └─────┘ └─────┘

 hash locker+day  ┌─────┐ ┌─────┐ ┌─────┐ ┌─────┐
                  │ p0  │ │ p1  │ │ p2  │ │ p3  │◄── writes spread
                  └──▲──┘ └──▲──┘ └──▲──┘ └──▲──┘    over all four
                     └───────┴───────┴───────┘
```

The diagram contrasts the two: by time, every new report lands in the
newest partition; hashed, reports spread over all four.

## Placing partitions on nodes

- **Hash modulo the node count** is simple, but going from N to N + 1
  nodes moves about N in N + 1 keys.
- **Many fixed partitions**, far more than nodes, let a joining node take
  whole partitions from the others while every key keeps its partition.
  As of December 2026, Redis Cluster maps each key to one of 16,384 hash
  slots, CRC16 of the key modulo 16,384. Simple, but the count is fixed
  up front.
- **Splitting by size** suits range partitioning, where data doesn't
  arrive evenly.
- **Consistent hashing** moves few keys with no fixed count (page 5).

Something must route each request: a client library holding the map, a
routing tier, or any node, forwarding requests it doesn't own. A
coordination service such as ZooKeeper or etcd, or gossip between nodes,
keeps the map agreed.

## Queries across partitions

A query without the partition key goes to every partition and waits for
the slowest (topic 1, Estimates and scaling basics, works out that
fan-out). Secondary indexes come in two kinds. A **local** index covers
only its own partition's rows: writes stay local, but a lookup by the
indexed value asks every partition. A **global** index is partitioned by
the indexed value: a lookup asks one partition, but a write may change
index entries on other nodes, often asynchronously. As of December 2026,
DynamoDB's global secondary indexes are eventually consistent. A
transaction across partitions needs a two-phase commit, or a saga of local
steps that compensating steps undo if a later one fails; isolation is
topic 4, Consistency and reliability.

Partition last: after scaling up, replicas and caching (topic 3, Caching
and queues). In an interview, name the estimate that forces it, and the
key you would choose.

Sources: [Bigtable paper](https://research.google/pubs/bigtable-a-distributed-storage-system-for-structured-data/),
[PostgreSQL partitioning](https://www.postgresql.org/docs/current/ddl-partitioning.html),
[Cassandra data definition](https://cassandra.apache.org/doc/latest/cassandra/developing/cql/ddl.html),
[DynamoDB core components](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.CoreComponents.html),
[Redis Cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/),
[DynamoDB global secondary indexes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html).
