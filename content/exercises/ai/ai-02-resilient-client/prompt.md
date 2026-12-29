# Resilient client

Your team's assistant calls a hosted model over HTTP, through a thin adapter of your own so that
it can switch providers. At busy times some calls fail with 429 (rate limited) or with a 5xx
such as 503 or 529 (overloaded), and now and then a connection drops halfway through a streamed
reply. Those calls usually succeed a little later. A 400 or a 401 never will: the request or
the key is wrong, and sending it again only wastes time and quota. The adapter needs a retry
wrapper that knows the difference, and a reader that turns a stream of events into the reply's
text, its token counts and the reason it stopped.

## Task

The starter gives you two exception classes; use them as they are. `APIError(status, message,
retry_after)` is an error response: `retry_after` is the wait in seconds that the server asked
for (from a `Retry-After` header), or `None` if it did not say. `IncompleteStreamError` is a
`ConnectionError` for a stream that ended too early.

Write `call_with_retries(send, *, max_attempts=3, base_delay=0.5, max_delay=8.0,
sleep=time.sleep, rng=None)`. It calls `send()` (no arguments) and returns what the first
successful call returns.

- These failures are retryable: an `APIError` whose status is 408, 429 or 500 and above; a
  `TimeoutError`; a `ConnectionError`, which includes `IncompleteStreamError`. Any other
  exception, such as an `APIError` with status 400, 401 or 409 (a conflict), is raised at once,
  with no wait and no further call.
- `send` is called at most `max_attempts` times. If the last allowed call fails, raise the
  exception it raised: the same object, not a new or wrapped one. Do not wait after it.
- Before retry n (n = 1, 2, 3, ...), wait:
  - the error's `retry_after`, exactly, if it is not `None`: no jitter, and not capped;
  - otherwise `rng.random() * min(max_delay, base_delay * 2 ** (n - 1))` seconds. This is
    exponential backoff with "full jitter": a random wait between 0 and a cap that doubles
    with each retry, up to `max_delay`.
- Wait only by calling `sleep`, and draw randomness only from `rng`: anything with a
  `random()` method, such as `random.Random(seed)`. If `rng` is `None`, use a new
  `random.Random()`.
- If `max_attempts` is less than 1, raise `ValueError` without calling `send`.

Write `collect_stream(events)`. It reads an iterable of event dicts and returns `(text,
summary)`, where `text` joins the text of the `"text"` events in order and `summary` is
`{"input_tokens": ..., "output_tokens": ..., "stop_reason": ...}`. The events, which an adapter
would make from each provider's own stream format:

- `{"type": "text", "text": "..."}`: the next piece of the reply.
- `{"type": "usage", "input_tokens": 42, "output_tokens": 9}`: the token counts so far. Either
  key may be missing. The counts are running totals, so a later value replaces an earlier one.
  A count that is never reported is 0.
- `{"type": "stop", "reason": "end"}`: the model has finished, and `reason` says why, such as
  `"end"` or `"max_tokens"`. More events, such as a final `"usage"` event, may still follow.
- `{"type": "error", "status": 529, "message": "Overloaded"}`: the server failed partway
  through. Raise `APIError(status, message)` at once, without reading any further events.
- Any other type, such as `{"type": "ping"}`: ignore it.

If the events end without a `"stop"` event, the stream was cut off: raise
`IncompleteStreamError`.

## Examples

```python
calls = iter([APIError(503, "overloaded"), APIError(429, "slow down", retry_after=2.0)])

def send():
    error = next(calls, None)
    if error:
        raise error
    return {"text": "Hi!"}

waits = []
call_with_retries(send, base_delay=1.0, sleep=waits.append, rng=random.Random(3))
# returns {"text": "Hi!"} on the third call
# waits: a random wait between 0 and 1.0, then exactly 2.0 as the server asked
```

```python
def bad_request():
    raise APIError(400, "max_tokens is too large")

call_with_retries(bad_request, sleep=waits.append)
# raises that APIError after one call, with no wait
```

```python
events = [
    {"type": "usage", "input_tokens": 42, "output_tokens": 1},
    {"type": "text", "text": "Your parcel"},
    {"type": "ping"},
    {"type": "text", "text": " left the depot."},
    {"type": "stop", "reason": "end"},
    {"type": "usage", "output_tokens": 9},
]
collect_stream(events)
# ("Your parcel left the depot.",
#  {"input_tokens": 42, "output_tokens": 9, "stop_reason": "end"})

collect_stream([{"type": "text", "text": "Your par"}])
# raises IncompleteStreamError: there was no stop event
```

The two compose: a `send` that reads a whole stream with `collect_stream` is retried when the
stream is cut off or reports an overload.

## Constraints

- `max_attempts` is at most 20; `base_delay`, `max_delay` and any `retry_after` are at least 0.
- A stream holds at most 10,000 events and at most one `"stop"` event, and no `"text"` event
  comes after the `"stop"` event.
