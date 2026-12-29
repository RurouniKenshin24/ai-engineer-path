# Eviction and stampedes

## Eviction

Expiry is about freshness; eviction is about memory: the cache is full and
something must go, expired or not. So an entry can vanish before its TTL,
and every read must handle a miss.

Common policies, and when each wins:

- **LRU,** least recently used, drops the entry unused for longest: the
  common default, as recent use usually predicts the next. A scan defeats
  it: a batch job reading every key once pushes the hot entries out.
- **LFU,** least frequently used, drops the entry with the fewest uses. It
  keeps steadily popular keys through a scan, but needs a counter per
  entry, and unless counts decay, yesterday's favourite lingers.
- **TTL-only:** entries normally leave when they expire; when memory runs
  out, the cache refuses writes or drops the entry nearest expiry. It fits
  data with a natural lifetime, such as sessions, when memory holds the
  whole set.
- **Random:** cheap, and fine when all keys are about equally popular.

As of December 2026, Redis's `maxmemory-policy` offers LRU, LFU, random,
and least recently modified (from version 8.6), over all keys or only keys
with a TTL; evicting the key nearest expiry; and `noeviction`, which
rejects commands that add data once memory is full. Its LRU and LFU are
approximations that sample a few keys. Memcached, as of the same date,
keeps an LRU per slab class and checks its tail for an expired item to
reuse before evicting an unexpired one. The exercise builds that rule:
expired first, then least recently used.

## Stampedes

A stampede, also called dog-piling or a cache miss storm, is many requests
missing the same key at once and all rebuilding it. Every request during
the rebuild misses too: about the read rate times the rebuild time. Assume
a key read 400 times a second whose query takes 250 ms: about 100
identical queries run at once, and they slow each other. Triggers: a hot
key expiring, a cache emptied by a restart, failover or flush, and many
keys set together with one TTL.

Fixes, which combine well:

- **Coalesce requests** (single flight): the first miss rebuilds and the
  others wait for its result, for readers that need the fresh value. In
  one process: a lock or shared future per key. Across servers: a lock key
  set only if absent, with an expiry so a crashed holder can't block it
  forever (as of December 2026, Redis's `SET` with `NX` and `PX`). The
  lock only saves work; a rare double rebuild is harmless.
- **Serve stale while refreshing:** keep a soft expiry inside the value
  and a longer hard TTL on the key. Past the soft expiry, the caller that
  wins the lock key refreshes in the background, and every caller, itself
  included, gets the old value. No reader waits: use it when a briefly old
  value will do. HTTP offers the same with `stale-while-revalidate`
  (RFC 5861).
- **Refresh early, at random:** each reader rebuilds early with a chance
  that grows as expiry nears. XFetch (VLDB 2015), coded below, draws the
  lead time from an exponential distribution scaled by the rebuild time,
  so a few readers, not a hundred, rebuild before anyone misses: two or
  three on average at the default `beta` of 1, fewer but earlier with a
  larger `beta`. It needs no shared lock but pays with those duplicates.

```python
import math
import random


def refresh_early(now, expires_at, rebuild_s, beta=1.0):
    """XFetch: True if this reader should rebuild before expiry."""
    # 1 - random() lies in (0, 1], so the lead is never negative.
    lead = -rebuild_s * beta * math.log(1.0 - random.random())
    return now + lead >= expires_at
```

- **Jitter and warming:** spread TTLs (page 2), and fill a new cache
  before sending it traffic.

If rebuilds still swamp the database, shed load or cap concurrency in
front of it (topic 4, Consistency and reliability); for a key too hot for
one cache node, see hot keys in topic 2, Data.

Sources: [Redis key eviction](https://redis.io/docs/latest/develop/reference/eviction/),
[Redis SET](https://redis.io/docs/latest/commands/set/),
[Memcached performance](https://docs.memcached.org/serverguide/performance/),
[HTTP stale content extensions, RFC 5861](https://www.rfc-editor.org/rfc/rfc5861.html),
[Optimal Probabilistic Cache Stampede Prevention](https://www.vldb.org/pvldb/vol8/p886-vattani.pdf).
