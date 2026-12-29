# Caching patterns

A cache keeps a copy of data where it is quicker or cheaper to read than
its source: in memory instead of on disk, on this machine instead of
across the network. Topic 1, Estimates and scaling basics, gave the
latency ladder behind that and covered CDNs, the caches at the edge. This
page is about the caches beside your own services: a key-value store such
as Redis, Valkey or Memcached, or a map inside each process.

Every cache trades freshness for speed and spared load. The copy can be
out of date, and the cache is one more system to run and to reason about
when it fails. Before adding one, ask what a reader may see if the copy is
old, and for how long that is acceptable.

## Local or shared

- **In-process:** a map in each instance's memory. A hit needs no network
  round trip. But every instance keeps its own copy: with 40 instances, a
  key is loaded up to 40 times and must be invalidated in 40 places.
- **Shared:** a cache cluster that every instance uses. One copy of each
  key and one place to invalidate it, at the price of a round trip per
  lookup and another system to operate.

Busy systems often use both: a small local cache with a short TTL, for the
hottest keys, in front of the shared one.

## The miss ratio sizes the system behind

The hit ratio is hits / (hits + misses). Assume 20,000 reads a second, a
lookup in the shared cache of 0.5 ms, and a database read of 8 ms that
only misses pay:

```text
hit ratio  reads reaching the database     average read time
90%        20,000 x 0.10 = 2,000 a second  0.5 + 0.10 x 8 = 1.3 ms
99%        20,000 x 0.01 =   200 a second  0.5 + 0.01 x 8 = 0.58 ms
```

Going from 90% to 99% looks like a small step, but it cuts the database's
read load tenfold. The flip side: if the cache empties, all 20,000 reads a
second land on a database sized for 200. Once the database depends on the
cache to survive, the cache is part of the capacity plan, and an empty one
is an outage risk (page 3).

## Reading and writing through a cache

```text
          1. get(key)
   app ──────────────────► cache       a hit returns the value
    │
    │     2. on a miss, read the row
    ├────────────────────► database
    │
    │     3. set(key, row, ttl)
    └────────────────────► cache
```

The diagram shows cache-aside's read path: the application asks the cache
first, and only on a miss reads the database and stores the row in the
cache with a time to live (TTL).

- **Cache-aside**, or lazy loading, is that flow. On a write the
  application updates the database, then deletes the key. Only data
  someone reads is cached, and when the cache is down, reads fall back to
  the database. The costs: each key's first read misses, and the
  application owns the logic, races included (page 2). It is the usual
  default for read-heavy data.
- **Read-through** is the same flow with the loading moved into the cache
  layer, a library or proxy, so the application talks only to the cache.
  It wins when many services read the same data and should share one
  loader.
- **Write-through** sends each write through the cache layer, which writes
  the database and the cache before it acknowledges. Reads just after a
  write hit and see the new value. Writes get slower, and data written but
  never read takes memory. It wins when data is read soon after it is
  written.
- **Write-back**, or write-behind, acknowledges once the cache has the
  write and flushes it to the database later, often in batches. Writes are
  fast and repeated writes to one key collapse into one, but anything not
  yet flushed is lost if the cache node fails, unless the cache is itself
  replicated and durable. It wins for high-rate data where losing a few
  seconds is acceptable, such as view counters (topic 2, Data, batches
  hot counters the same way).

Sources: [Amazon Builders' Library, Caching challenges and strategies](https://builder.aws.com/content/3K9TeXp6strMiJ4vhakpRD7BQWO/caching-challenges-and-strategies),
[Scaling Memcache at Facebook](https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala).
