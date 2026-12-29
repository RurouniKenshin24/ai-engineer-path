# Locking, CAP and PACELC

## Fixing lost updates

Three tools, cheapest first:

1. **One atomic statement.** Let the database do the arithmetic: it
   locks the row and never overwrites a committed change it hasn't seen.
   This wins whenever the change fits in one statement, and the
   affected-row count says whether it applied.
2. **Pessimistic locking.** Lock the row before reading it, with
   `SELECT ... FOR UPDATE`: others who want to lock or change it wait
   until you commit. This wins when conflicts are frequent, since
   waiting costs less than redoing work. The costs: queues on hot rows,
   and deadlocks when two transactions lock rows in opposite orders. As
   of December 2026, PostgreSQL and InnoDB (by default) roll one back, so
   lock in a fixed order and retry.
3. **Optimistic locking.** Lock nothing; detect conflicts at write
   time. Each row carries a version number, and a write succeeds only if
   the version is still the one you read. This wins when conflicts are
   rare, or the read and the write are far apart, like a form edited for
   ten minutes: no lock should be held that long. Under heavy contention
   most attempts fail and retry. HTTP does the same with `ETag` and
   `If-Match`.

```text
-- 1. atomic: refuses to oversell, and needs no read first
UPDATE items SET stock = stock - 3 WHERE id = 42 AND stock >= 3;

-- 3. optimistic: 0 rows updated means someone saved first; reload
UPDATE documents SET body = :body, version = version + 1
 WHERE id = :id AND version = :version_read;
```

Write skew needs serializable isolation, with retries, or one row that
both transactions must touch: lock the team's row with `FOR UPDATE`
before summing its expenses, or keep the running total there, changed by
one conditional `UPDATE`.

## CAP, stated correctly

CAP is about one situation: a network partition, when replicas can't
reach each other. A replica cut off from the rest must either refuse or
delay requests, giving up availability, or answer from its own copy,
which may be stale or conflict, giving up consistency. The terms are
narrow:

- **C** is linearizability: every operation appears to take effect at one
  instant between its start and its end, so once a write completes, or
  any read has returned its value, every read that starts later sees it
  or something newer.
- **A** means every request that reaches a working node gets a
  successful response, with no time limit.
- **P** is not optional: networks do partition, and a system only
  chooses what to do then.

So "pick two of three" misleads. Without a partition a system can be
consistent and available, and the choice can differ by operation: a shop
might refuse checkout when it can't reach the stock's primary, yet keep
serving a possibly stale product page.

Linearizability is about single objects and real time. Serializability
is about transactions over many objects: they took effect in some
one-at-a-time order, which need not match real time, so a transaction
may read stale data. A system that gives both is strictly
serializable. At the weak end, eventual consistency promises only that
replicas converge once writes stop, with no bound on when.

## PACELC: the cost without a partition

Daniel Abadi's 2010 extension adds the everyday trade-off: if there is a
Partition, choose Availability or Consistency; Else, choose Latency or
Consistency. Partitions are rare; latency is paid on every request. A
write that waits for a replica in another region pays that round trip,
over 80 ms from the US east coast to western Europe (topic 1, Estimates
and scaling basics). A write confirmed locally and copied later is fast,
but a read elsewhere, or after a failover, may miss it.

In an interview, name the operations that need linearizability, such as
stock, money and unique names, and those that tolerate stale reads, such
as feeds and counts, and say what each does during a partition. Topic 2,
Data, covers the replication and quorums that set these trade-offs.

Sources: [PostgreSQL, Explicit Locking](https://www.postgresql.org/docs/current/explicit-locking.html),
[HTTP Semantics, RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html),
[Gilbert and Lynch, Perspectives on the CAP Theorem](https://groups.csail.mit.edu/tds/papers/Gilbert/Brewer2.pdf),
[Brewer, CAP Twelve Years Later](https://www.infoq.com/articles/cap-twelve-years-later-how-the-rules-have-changed/),
[Abadi, Problems with CAP](https://dbmsmusings.blogspot.com/2010/04/problems-with-cap-and-yahoos-little.html),
[Vogels, Eventually Consistent](https://www.allthingsdistributed.com/2008/12/eventually_consistent.html),
[Jepsen, Linearizability](https://jepsen.io/consistency/models/linearizable),
[Jepsen, Serializability](https://jepsen.io/consistency/models/serializable).
