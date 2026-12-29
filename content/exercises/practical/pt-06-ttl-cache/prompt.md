# TTL cache with a size limit

Your service looks up feature settings for each customer in a slow database. Caching the answers
in memory helps, but an answer must not be served once it is too old, and the cache must not grow
without bound.

## Task

Write the class `TTLCache(max_size, ttl_s, clock=time.monotonic)`. `clock()` returns the current
time in seconds and never goes backwards. Always read the time through `clock`, so that tests can
control it.

- `set(key, value)` stores an entry. It is live for `ttl_s` seconds: from exactly `ttl_s` seconds
  after it was set, it has expired and behaves as if it were not there.
- `get(key, default=None)` returns the value of a live entry, and `default` if there is none.
- An entry is *used* when it is set, and when `get` returns it. Using an entry with `get` does
  not extend its life.
- `set` on a key that is already there replaces the value, starts a new `ttl_s` and counts as a
  use. It never pushes another entry out.
- `set` of a new key never leaves more than `max_size` live entries. When the cache already holds
  `max_size` entries, expired entries make room first. Only if none has expired is the live entry
  that was used least recently removed.
- `len(cache)` is the number of live entries.
- If `max_size` is less than 1, the constructor raises `ValueError`.

## Examples

With `max_size=2` and `ttl_s=10`, and the time the clock shows in the comments:

```python
cache = TTLCache(2, 10.0, clock)
cache.set("acme", "dark")   # time 0
cache.set("globex", "light")  # time 1
cache.get("acme")           # time 2  -> "dark"
cache.set("initech", "auto")  # time 3: "globex" was used least recently and is removed
cache.get("globex")         # time 3  -> None
cache.get("acme", "?")      # time 10 -> "?" (set at time 0, so it has expired)
len(cache)                  # time 10 -> 1
```

```python
TTLCache(0, 10.0, clock)    # raises ValueError
```

## Constraints

- `max_size` is at most 1,000 and `ttl_s` is greater than 0.
- Keys are hashable. Values can be anything, including `None`.
- One cache receives at most 10,000 calls.
