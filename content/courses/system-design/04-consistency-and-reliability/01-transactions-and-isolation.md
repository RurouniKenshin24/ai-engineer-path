# Transactions and isolation levels

A transaction groups reads and writes so that they all take effect or
none do, and once it commits, a crash doesn't undo it (ACID's atomicity
and durability; its consistency, keeping the data's rules, isn't CAP's C
on page 2). Isolation, how much one transaction sees of others running at
once, surprises people most. Full isolation costs throughput, so databases
offer weaker levels and usually default to one of them.

## Five anomalies

- **Dirty read:** reading a change another transaction hasn't committed.
  If it rolls back, you acted on a value that never existed.
- **Non-repeatable read:** reading the same row twice and getting two
  values, because another transaction changed it and committed in between.
- **Phantom:** running the same query twice, such as "team 7's expenses
  this month", and getting different rows, because another transaction
  inserted or deleted a matching row.
- **Lost update:** two transactions read the same value, each computes a
  new one in application code, and the second write silently replaces the
  first.
- **Write skew:** two transactions read the same rows, each checks a rule
  and then writes a different row. Each alone keeps the rule; together they
  break it. Say a team's approved expenses must stay within 1,000, and 600
  are approved. Two managers each approve 300 at once: each transaction
  sums 600, sees room and inserts its row. The total is 1,200.

```text
 time   session A                     session B
  1     read stock of item 42 = 10
  2                                   read stock of item 42 = 10
  3     write stock = 10 - 3 = 7
  4     commit
  5                                   write stock = 10 - 4 = 6
  6                                   commit
```

In this lost update, two sessions read a stock of 10 and each subtracts
its own sale in application code. B's 6 replaces A's 7: the table shows
6, but only 3 units remain.

## The standard levels

The SQL standard defines four levels by the first three anomalies:

- **Read uncommitted** allows all three.
- **Read committed** rules out dirty reads.
- **Repeatable read** also rules out non-repeatable reads.
- **Serializable** requires the result of some one-at-a-time order of the
  transactions, so no anomaly at all.

The standard's wording doesn't cover lost updates or write skew. A 1995
paper by Berenson and others showed its definitions are ambiguous and
described snapshot isolation: each transaction reads one consistent
snapshot, and when two concurrent transactions write the same row, only
the first to commit succeeds. That prevents lost updates but allows write
skew, whose two writes touch different rows.

## Same name, different guarantees

As of December 2026, two widely used open-source databases differ even
where the names match:

- **PostgreSQL (version 19)** defaults to read committed: each statement
  sees what was committed before it began, and the sequence above loses
  A's sale. Its repeatable read is snapshot isolation, which rules out
  phantoms too: there, session B's write fails with a serialization error
  (SQLSTATE 40001) because the row changed after B's snapshot. Its
  serializable level also catches write skew.
- **MySQL's InnoDB engine (8.4 and 9.7)** defaults to repeatable read.
  Plain `SELECT`s read a snapshot taken at the transaction's first read,
  but `UPDATE`, `DELETE` and locking reads act on the latest committed rows.
  So the sequence above ends in a lost update, with no error, and write
  skew gets through too.

So the same code at "repeatable read" raises an error in one database
and loses a sale in the other. Don't trust a level's name: read the
documentation and test with two sessions, as the Hermitage suite does
for many databases.

In practice, read committed with page 2's fixes is enough for many
applications; serializable wins when many rules span rows and the code
can retry; snapshot isolation suits read-only reports. Keep transactions
short, never open across a network call or a person's think time, and
retry the whole transaction after a serialization error or a deadlock.

Sources: [PostgreSQL, Transaction Isolation](https://www.postgresql.org/docs/current/transaction-iso.html),
[MySQL, Transaction Isolation Levels](https://dev.mysql.com/doc/refman/8.4/en/innodb-transaction-isolation-levels.html),
[MySQL, Consistent Nonlocking Reads](https://dev.mysql.com/doc/refman/8.4/en/innodb-consistent-read.html),
[Berenson and others, A Critique of ANSI SQL Isolation Levels](https://arxiv.org/abs/cs/0701157),
[Hermitage](https://github.com/ept/hermitage).
