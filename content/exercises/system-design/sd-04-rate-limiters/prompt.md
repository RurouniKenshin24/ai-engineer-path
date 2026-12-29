# Rate limiters

A public API caps how often each client may call it, so that one busy client can't starve the
rest or push the servers past what they can take. Two algorithms come up in nearly every
interview about it, and they answer bursts differently. A token bucket lets a client that has
been quiet spend its saved-up allowance at once, then holds it to a steady rate. A sliding
window log caps the requests in every span of a set length, not only in calendar windows,
and pays for that exactness with memory: one timestamp per accepted request. Writing both,
with an injected clock, shows exactly where they differ.

## Task

Write two classes. Both take a keyword-only `clock`: a function of no arguments giving a
time in seconds that only moves forward, `time.monotonic` by default. Take every reading of
the time from it, never from the `time` module, because the tests swap in a clock they move
by hand.

`TokenBucket(rate, capacity, *, clock=time.monotonic)` gives each key its own bucket.

- A key seen for the first time starts full, with `capacity` tokens.
- Tokens come back continuously at `rate` a second, fractions included, up to `capacity` and
  no further. Half a token earned now still counts later, even if a refused request comes in
  between.
- `allow(key, cost=1)` takes `cost` tokens and returns `True` when the bucket holds at least
  that many; when it holds fewer, the answer is `False` and no token is taken.
- A `cost` of exactly `capacity` is allowed from a full bucket. A `cost` above `capacity` can
  never be paid, so it is always refused, and takes nothing.
- `retry_after(key, cost=1)` is the wait in seconds before `allow(key, cost)` would
  succeed, provided nothing else is spent from the key's bucket meanwhile: `0` when the
  tokens are already there, otherwise the time the missing ones take to come back. For a
  `cost` above `capacity` it is `math.inf`. It takes no tokens.

`SlidingWindowLog(limit, window, *, clock=time.monotonic)` keeps a log of each key's
accepted requests.

- `allow(key)` accepts while the key has fewer than `limit` logged times in the window:
  it appends the current time to the key's log and returns `True`. At the limit it returns
  `False`, and the log stays as it was.
- At time `now` the window is `(now - window, now]`, open at the old end, so a time logged
  `window` seconds before `now` has already dropped out.
- `retry_after(key)` is the wait in seconds before `allow(key)` would succeed, provided
  nothing else is logged for the key meanwhile: `0` while the key is under its limit,
  otherwise the time until the oldest logged time in the window drops out. It logs
  nothing.
- `log` is a public attribute, a dict from each key to its logged times, oldest first (a
  `collections.deque` suits). The tests read it to check that old times are dropped: each
  call to `allow(key)` or `retry_after(key)` first removes the key's times that no longer
  count. A key whose log is empty may be left out of the dict.

Both classes keep each key separate: one key's requests never change another's answers.

Bad arguments raise `ValueError`:

- `TokenBucket`: a `rate` that is not a positive, finite number (`0`, a negative number,
  `math.inf` or `math.nan`), or a `capacity` below 1.
- `TokenBucket.allow` and `TokenBucket.retry_after`: a `cost` below 1.
- `SlidingWindowLog`: a `limit` below 1, or a `window` that is not a positive, finite number
  of seconds.

## Examples

A bucket that refills at 2 tokens a second and holds up to 6, and a log that allows 3
requests in any 30 seconds. Each example has its own clock, a list it moves by hand, and
each comment starts with the clock's reading (`t=`).

```python
now = [0.0]
bucket = TokenBucket(rate=2, capacity=6, clock=lambda: now[0])
bucket.allow("ana", cost=5)    # t=0    True: 6 tokens, 1 left
bucket.allow("ana", cost=2)    # t=0    False: 1 left, and it stays
bucket.retry_after("ana", 2)   # t=0    0.5: 1 token missing, 2 a second
bucket.allow("ana", cost=2)    # t=0.5  True: 1 + 0.5 x 2 = 2 tokens
bucket.allow("ben")            # t=0.5  True: a new key, with a full bucket
bucket.retry_after("ana", 7)   # t=0.5  math.inf: 7 is above capacity
bucket.allow("ana", cost=6)    # t=60   True: refilled to 6, not 119

now = [0.0]
log = SlidingWindowLog(limit=3, window=30, clock=lambda: now[0])
log.allow("ana")               # t=0    True
log.allow("ana")               # t=10   True
log.allow("ana")               # t=12   True
log.allow("ana")               # t=20   False: 3 in (-10, 20]
log.retry_after("ana")         # t=20   10: the request at 0 leaves at 30
log.allow("ana")               # t=30   True: 0 is exactly 30 s old
log.log["ana"]                 # t=30   deque([10, 12, 30])
```

## Where this fits

The System design course's topic 4, Consistency and reliability, compares these two with
fixed and sliding window counters and the leaky bucket. Unlike the practical track's
"Sliding-window rate limiter" (`pt-05-rate-limiter`), which asks for a sliding window alone,
this exercise pairs the log with a token bucket that has costs and a burst capacity, rejects
bad settings, and makes the log public so the tests can check its pruning.

Both of this exercise's limiters keep their state in one process's memory, which is right
for a single server and wrong for a fleet: each server would allow the full limit. Topic 6,
Rate limiter as a service, moves the counters to a shared store, decides where the limiter
sits, and what it does when that store is down. Two more things a real limiter handles:

- **Idle keys.** A full bucket behaves exactly like a new one, so a token bucket can forget a
  key once it has refilled, and a log can drop a key once its window is empty.
- **Telling the client.** An HTTP API refuses with `429 Too Many Requests` and a `Retry-After`
  header, whose value `retry_after` gives you, rounded up to whole seconds.

## Constraints

- `rate` and `window` are at most 1,000,000; `capacity` and `limit` are whole numbers up to
  1,000,000; `cost` is a whole number.
- Times come from `clock` only, never from `time` directly, and never go backwards.
