# Replication

Replicas, copies of the data on several machines, survive failures, serve
more reads and sit near users.

## One leader, several followers

One replica, the leader, takes every write and streams its change log to
followers, which apply it in order.

```text
 writes ──► ┌────────┐  change log   ┌────────────┐
            │ leader ├──────────────►│ follower 1 │◄── reads
            └───┬────┘               └────────────┘
                │      change log    ┌────────────┐
                └───────────────────►│ follower 2 │◄── reads
                                     └────────────┘
```

In the diagram, writes go only to the leader, which feeds two followers
that serve reads.

With **synchronous** replication the leader waits for a follower before
confirming, so every confirmed write is on two machines, but writes stall
while that follower is slow or down. **Asynchronous** replication is fast,
but followers lag, and failing over to one loses confirmed writes it
hadn't received.

A lagging follower can show a delivered parcel in transit.
**Read-your-writes** means users always see their own confirmed writes:
after a user writes, send their reads only to followers past that write's
log position, or, as a guess that fails when lag spikes, to the leader for
a little longer than the usual lag. Pinning each user to one follower
gives **monotonic reads** (never older data after newer) until it fails.

**Failover** promotes the most up-to-date follower once the leader misses
its heartbeats. Too short a timeout fails over in a slow spell; too long
prolongs the outage. Also fence the old leader, or two leaders take writes
(split brain): cut it off from clients and storage, or give each new
leader a higher term and confirm writes only once a majority, which
rejects older terms, has them.

## Several leaders

With multi-leader replication, a leader in each region or offline device
accepts writes and passes them on: fast local writes and offline work, but
conflicts when two leaders change one record at once. Last writer wins, by
timestamp, silently drops a write. Otherwise keep both versions to merge
later, as CouchDB does as of December 2026, use types that merge by design
(CRDTs), or give each record one home leader.

## No leader: quorums

In leaderless replication, as in the Dynamo paper and, as of December
2026, Cassandra, each key has N replicas, any of which takes reads and
writes. A write succeeds once W replicas, its quorum, confirm it; a read
waits for its quorum of R replies and keeps the newest version.

With strict quorums, W + R > N on the key's own replicas, any R of them
share at least one with any W, so a read that starts after a write was
confirmed reaches a copy.

N = 3, W = 2 and R = 2 lets reads and writes survive one replica down.
W = 3 and R = 1 makes reads fast, but one replica down blocks writes.
W = 1 and R = 1 is fastest, with no overlap promised.

```text
             r1          r2          r3
 write v2    stored      stored      missed     W = 2: confirmed
 read        (not asked) v2          v1         R = 2: newest is v2
```

In the diagram, the write reached r1 and r2, the read asked r2 and r3, and
r2 had v2.

What W + R > N does not promise: linearizable reads (topic 4, Consistency
and reliability). A write still in flight may show in one read and not the
next, which linearizability forbids. A write that reached fewer than W
replicas is reported failed but not undone, and can surface later.
Concurrent writes conflict, as with several leaders. A sloppy quorum,
writing to stand-in nodes while replicas are down, voids the overlap.
Replicas converge by read repair, writing the newest version back to stale
copies, and by comparing hash trees (Merkle trees) in the background.

Leader-follower is the default: simple, without write conflicts.
Multi-leader suits writes in many regions; leaderless suits writes that
must stay available while replicas are down or slow, when the app can
resolve conflicts. Per its 2022 paper, DynamoDB, despite the name, elects
a leader per partition.

Sources: [PostgreSQL replication](https://www.postgresql.org/docs/current/warm-standby.html),
[PostgreSQL failover](https://www.postgresql.org/docs/current/warm-standby-failover.html),
[Ongaro and Ousterhout, the Raft paper](https://raft.github.io/raft.pdf),
[CouchDB conflicts](https://docs.couchdb.org/en/stable/replication/conflicts.html),
[Dynamo paper](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf),
[Cassandra's Dynamo architecture](https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html),
[Amazon DynamoDB paper, 2022](https://www.usenix.org/conference/atc22/presentation/elhemali).
