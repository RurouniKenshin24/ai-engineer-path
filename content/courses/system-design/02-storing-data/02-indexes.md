# Indexes

An index is a second structure, kept in order by one or more columns, that
points at the rows. Without one, a query reads every row to find the few
it wants. A year of the locker network's parcels is 2 million x 365 =
730 million rows: a full scan for one tracking code is hopeless at 350
lookups a second; an index makes each one a handful of page reads.

## B-trees

Most relational databases index with a B-tree: a shallow, balanced tree of
fixed-size pages, each holding many keys in order. Assume each page holds
300 keys. Then three levels reach 300^3 = 27 million rows, and four reach
300^4 = 8.1 billion. The top levels, read constantly, stay in memory, so
finding a key costs one or two disk reads, and usually one more to fetch
the row. Because the leaves are in key order, ranges and `ORDER BY` on the
indexed columns come cheap too. As of December 2026, the B-tree is
PostgreSQL's default index type, and SQLite keeps every table and index in
a B-tree of its own.

## Composite indexes

A composite index is sorted by its first column, then by the second
within each value of the first. An index on
`(customer_id, created_at)` keeps each customer's parcels together, in
date order:

- "customer 81's parcels, newest first" and "customer 81's parcels in
  March" are quick: the database jumps to customer 81 and reads one run;
- "every parcel created yesterday" gets little help: yesterday's rows are
  scattered under every customer.

So put the columns you test for equality first and the range or sort
column last. Some databases can skip through a leading column with few
distinct values, but not millions of customers.

If the index holds every column a query needs, the database answers from
the index, mostly skipping the table: a covering index. As of December
2026, PostgreSQL's `INCLUDE` clause adds columns to an index outside its
key; PostgreSQL still reads table pages that vacuum hasn't marked
all-visible.

## What an index costs

Every insert and delete, and every update of an indexed column, must
change each index as well as the table, costing write time and disk. An
index also helps only if it narrows the search: on a `status` column with
four values, reading a quarter of the table through an index can be
slower than scanning it. Index for the queries you know are hot, check
the query plan (`EXPLAIN`), and drop indexes nothing uses.

## LSM-trees: built for writes

In a log-structured merge-tree, writes go to a log on disk and to a sorted
table in memory; when that table fills, it is written out as an immutable
sorted file. Background merges, called compaction, combine the files and
drop overwritten values. Writes are fast and sequential, but a read may
have to check several files, so files usually carry a Bloom filter that
says quickly when a key can't be there. As of December 2026, Cassandra and
RocksDB are built this way.

An LSM-tree wins for large, steady write volumes such as the health
reports: 115 million rows a day, about 42 billion a year. A B-tree wins
for read-heavy work with updates in place, and its read latency is usually
steadier, with no compaction competing for the disk.

## Other kinds

A hash index answers equality, not ranges. Full-text search uses an
inverted index from each word to the documents that contain it. Maps use
spatial indexes such as R-trees, and similarity search uses vector indexes
(the AI engineering course's topic 9, Vector databases). Page 4 covers
indexes in a partitioned database.

Sources: [PostgreSQL CREATE INDEX](https://www.postgresql.org/docs/current/sql-createindex.html),
[PostgreSQL multicolumn indexes](https://www.postgresql.org/docs/current/indexes-multicolumn.html),
[PostgreSQL index-only scans](https://www.postgresql.org/docs/current/indexes-index-only-scans.html),
[SQLite architecture](https://www.sqlite.org/arch.html),
[Cassandra storage engine](https://cassandra.apache.org/doc/latest/cassandra/architecture/storage-engine.html),
[RocksDB overview](https://github.com/facebook/rocksdb/wiki/RocksDB-Overview).
