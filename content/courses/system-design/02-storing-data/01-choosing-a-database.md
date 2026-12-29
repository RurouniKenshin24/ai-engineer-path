# Choosing a database

"SQL or NoSQL?" is the wrong first question. Ask how the data will be read
and written: by what key, in what order, how often, and which facts must
stay true together. That picks the database; the label follows.

## Start from the access patterns

Take a network of parcel lockers in train stations. Couriers drop parcels
into compartments, customers collect them with a code, and every locker
reports its health. Assume 40,000 lockers, 2 million parcels a day, and a
health report from each locker every 30 seconds (topic 1, Estimates and
scaling basics, turns such numbers into rates).

```text
access pattern                       assumed rate     shape
parcel by tracking code              350 reads/s      one row by key
a customer's parcels, newest first   60 reads/s       rows by key, sorted
reserve a free compartment           23 writes/s avg  never double-book
locker health report                 1,300 writes/s   append; read by
                                                      locker and time
weekly report per city               a few a week     scan and group
```

The table lists five access patterns, each with an assumed rate and shape.
Each locker reports 86,400 / 30 = 2,880 times a day, so 40,000 lockers
send 115 million reports a day, about 1,300 a second: far more than
everything else. The 2 million parcels a day average 23 bookings a second.

## Relational databases

PostgreSQL, MySQL and SQL Server keep data in tables with a declared
schema. They join tables, index any column, enforce constraints such as
"one active booking per compartment", and change many rows in one
transaction (topic 4, Consistency and reliability, covers isolation).
They win when the data is full of relationships, when you can't predict
every query, when a rule spans several rows, and when people run reports.
The bookings and the weekly report belong here. One well-sized server
with read replicas carries more than many teams expect; beyond it,
sharding layers such as Vitess or Citus, or distributed SQL
databases such as CockroachDB or Spanner, spread the tables over machines.

## Document stores

MongoDB, Couchbase and Firestore store each record as a nested document.
A read fetches the whole record by its id in one go, with no join, and
records in one collection may have different fields. They win for
self-contained records read and written whole, whose shape varies. A
building inspection report fits: its sections and findings differ for a
house, a school or a warehouse, and nobody queries findings across reports
in real time. They lose on many-to-many links and on rules across
documents: as of December 2026, MongoDB does not enforce foreign keys.

## Key-value and wide-column stores

As of December 2026, DynamoDB and Cassandra store rows under a partition
key, often with a sort key that orders the rows inside it; Bigtable, as
its 2006 paper describes, keeps rows in order of a single row key. They
spread data over machines from the first day and give steady latency at
very high rates. The price is planning: you design each table around the
queries it must answer, and a new access pattern usually means a new index
or a second copy of the data. The health reports fit, keyed by locker and
day with time as the sort key.

## Graph databases

Neo4j and Amazon Neptune store nodes and edges. They win when queries
follow many hops of relationships, such as accounts linked by shared
cards in a fraud ring.

## The lines have blurred

As of December 2026, PostgreSQL stores and indexes JSON in its `jsonb`
type, and MongoDB and DynamoDB both offer transactions across several
documents or items. So argue from the access patterns and from how each
option scales, not from the label.

In an interview, start with a relational database unless a pattern argues
against it, and say what would make you switch. Using two stores is
common: here, a relational database for parcels and bookings and a
wide-column store for health reports. Each extra store is one more system
to run, back up and keep in step.

Sources: [PostgreSQL JSON types](https://www.postgresql.org/docs/current/datatype-json.html),
[MongoDB data modeling](https://www.mongodb.com/docs/manual/data-modeling/),
[MongoDB transactions](https://www.mongodb.com/docs/manual/core/transactions/),
[DynamoDB transactions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transactions.html),
[DynamoDB core components](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.CoreComponents.html),
[Cassandra data definition](https://cassandra.apache.org/doc/latest/cassandra/developing/cql/ddl.html),
[Bigtable paper](https://research.google/pubs/bigtable-a-distributed-storage-system-for-structured-data/).
