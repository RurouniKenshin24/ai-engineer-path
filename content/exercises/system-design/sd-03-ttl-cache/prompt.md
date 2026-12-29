# LRU cache with TTL

A shop's product pages show each item's price and stock, read from an inventory service that
takes about 40 ms to answer. Most visitors look at the same few hundred products, so the page
servers keep recent answers in memory. Two limits keep that cache honest. Every answer expires,
because a price may be served a little stale but not forever, and items in a flash sale get a
shorter lifetime than the rest. And the cache holds a fixed number of entries, so when it is
full something has to go: first anything that has already expired, then whatever was used least
recently. The team watches the hit ratio, `hits / (hits + misses)`, to tell whether the cache
earns its memory, so the counts must be exact. A health check that asks "is this product
cached?" must not disturb them.

## Task

Write the class `TTLCache(capacity, ttl, *, clock=time.monotonic)`. `clock()` returns the
current time in seconds and never goes backwards. Always read the time through `clock`, so that
the tests can control it.

- **Constructor.** Raise `ValueError` if `capacity` is below 1 or `ttl` is not above 0. The
  counters, read as `cache.hits` and `cache.misses`, start at 0.
- **Expiry.** An entry put at time `now` with a lifetime `ttl` expires at `now + ttl`. It has
  expired once `clock() >= now + ttl`, and is live before that.
- **`get(key, default=None)`.**
  - A live entry is a hit: add 1 to `hits`, make the entry the most recently used and return its
    value. Its expiry stays as it was: a hit never extends an entry's life.
  - No entry is a miss: add 1 to `misses` and return `default`.
  - An expired entry is also a miss: add 1 to `misses`, remove the entry and return `default`.
  - A stored `None`, `0`, `""` or `False` is a hit like any other value.
- **`put(key, value, *, ttl=None)`.**
  - `ttl=None` uses the cache's own `ttl`, even for a key stored earlier with another one.
  - A `ttl` that is not above 0 raises `ValueError` and changes nothing: no entry is added,
    replaced or removed. A lifetime of zero or less is almost always a bug upstream, such as an
    expiry computed from a clock that drifted, and failing loudly is safer than storing
    something that is already dead.
  - A key that is already stored, expired or not, gets the new value, a fresh expiry
    (`now + ttl`) and becomes the most recently used. Overwriting never removes another live entry.
  - Before adding a new key to a cache that already stores `capacity` entries (counting
    expired entries it hasn't removed yet), remove every expired entry; if it is still full,
    remove the least recently used entry. Then add the new key as the most recently used.
  - `put` changes neither counter.
- **`len(cache)`** is the number of live entries. It changes no recency and neither counter.
- **`key in cache`** is `True` if the key has a live entry. It changes nothing at all: not
  recency, not the counters, and it doesn't remove an expired entry.
- **Removing** an entry means the cache keeps no reference to its value. The tests check this
  with weak references, so don't keep removed values in a side list.

Only putting an entry and a hit on it make it the most recently used.

## Examples

A cache of two entries whose answers live 30 seconds. The clock is a function the example
moves by hand:

```python
now = [0.0]
cache = TTLCache(2, 30.0, clock=lambda: now[0])

cache.put("kettle", 25.0)             # t=0, expires at 30
cache.put("lamp", 40.0, ttl=5.0)      # t=0, a flash sale: expires at 5
cache.get("kettle")                   # 25.0, a hit; the kettle is now the most recent

now[0] = 5.0
"lamp" in cache                       # False: it expired at 5 (nothing counted)
cache.get("lamp", "ask inventory")    # 'ask inventory', a miss; the lamp is removed
cache.put("mug", 8.0)                 # t=5, expires at 35; there was room
cache.put("desk", 120.0)              # full: the kettle, last used at t=0, goes
cache.get("kettle")                   # None, a miss
cache.hits, cache.misses, len(cache)  # (1, 2, 2)

cache.put("mug", 9.0, ttl=0)          # raises ValueError; the mug still costs 8.0
TTLCache(0, 30.0)                     # raises ValueError
TTLCache(10, 0)                       # raises ValueError
```

## Where this fits

This is a single process's cache. The System design course's topic 3, Caching and queues, covers
what changes when many servers share one: invalidating on writes, choosing a TTL, other eviction
policies such as LFU, and stopping a stampede when a popular entry expires. Real caches often
trade exactness for memory: Redis, for example, approximates LRU by sampling a few keys rather
than keeping every key in order (as of December 2026).

The practical track's "TTL cache with a size limit" (`pt-06-ttl-cache`) shares the core rule:
expired entries go first, then the least recently used. This one adds per-call lifetimes, exact
hit and miss counts, an `in` that changes nothing, a refused lifetime of zero or less, and values
that are let go once removed.

## Constraints

- `capacity` is 1,000 or less. Every `ttl`, the cache's own or one passed to `put`, is a finite
  number.
- Any hashable object can serve as a key, and any object as a value, `None` among them.
- No test makes more than 10,000 calls on one cache, so a pass over every entry when a full cache
  takes a new key costs little; `get` and `in` need only a dictionary lookup.
