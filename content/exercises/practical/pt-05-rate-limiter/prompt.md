# Sliding-window rate limiter

Your public API gives every API key a budget such as "100 requests per minute". Counting per
calendar minute lets a client send twice the budget around the turn of a minute, so the limit has
to hold over every stretch of that length, wherever it starts. A rejected client also needs to
know how long to wait, for the `Retry-After` header.

## Task

Write the class `RateLimiter(limit, window_s, clock=time.monotonic)`. It allows each key at most
`limit` requests in any window of `window_s` seconds. `clock()` returns the current time in
seconds and never goes backwards. Always read the time through `clock`, so that tests can
control it.

`allow(key)` is called when a request arrives.

- It returns `True`, and counts the request, if fewer than `limit` requests of this key have been
  counted in the last `window_s` seconds. Otherwise it returns `False`.
- A request counted exactly `window_s` seconds ago is no longer in the window.
- A rejected request is not counted.
- Each key has its own budget.

`retry_after(key)` returns how many seconds from now `allow(key)` would next return `True`,
assuming no other request is counted first. It returns `0.0` if a request would be allowed now,
and it counts nothing itself.

## Examples

With `limit=2` and `window_s=10`, and the time the clock shows in the comments:

```python
limiter = RateLimiter(2, 10.0, clock)
limiter.allow("key-a")        # time 0  -> True
limiter.allow("key-a")        # time 4  -> True
limiter.allow("key-a")        # time 5  -> False
limiter.retry_after("key-a")  # time 5  -> 5.0
limiter.allow("key-b")        # time 5  -> True
limiter.allow("key-a")        # time 10 -> True
limiter.retry_after("key-a")  # time 10 -> 4.0
```

## Constraints

- `limit` is from 1 to 1,000 and `window_s` is greater than 0.
- One key can receive 100,000 calls to `allow`, and the limiter has to keep up.
