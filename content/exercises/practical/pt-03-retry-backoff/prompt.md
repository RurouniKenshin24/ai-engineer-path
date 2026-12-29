# Retry with exponential backoff

Your service calls a payment provider whose API sometimes fails for a moment: a dropped
connection, a 503 during their deploy. Those calls usually succeed if you wait a little and try
again, but retrying straight away only adds load while the provider is struggling. Other errors,
such as a declined card, will fail the same way however often you retry. Each charge request
carries an idempotency key, and the provider de-duplicates requests by that key, so retrying a
charge never bills a card twice.

## Task

Write `retry(func, *, attempts=5, base_delay=0.1, max_delay=2.0, retry_on=(TransientError,), sleep=time.sleep)`.
It calls `func()` (no arguments) and returns what `func` returns, retrying when a call fails
with a retryable error.

- `func` is called at most `attempts` times.
- A call fails with a retryable error when it raises an instance of one of the types in
  `retry_on`, subclasses included. After such a failure, if calls remain, wait by calling
  `sleep(delay)`, then call `func` again.
- The wait before the n-th retry (n = 1, 2, 3, ...) is `base_delay * 2 ** (n - 1)` seconds,
  capped at `max_delay`. With the defaults, the waits are 0.1, 0.2, 0.4 and 0.8 seconds.
- If the last allowed call fails, re-raise the exception it raised: the same exception object,
  not wrapped in another one. Do not wait after the last call.
- An exception that is not retryable propagates at once, with no wait and no further calls.
- If `attempts` is less than 1, raise `ValueError` without calling `func`.
- Always wait by calling `sleep`, never `time.sleep` directly, so that tests can record the
  waits instead of sleeping.

## Examples

```python
calls = 0

def charge_card():
    global calls
    calls += 1
    if calls < 3:
        raise TransientError("503 Service Unavailable")
    return "receipt-7731"

waits = []
retry(charge_card, sleep=waits.append)
# returns "receipt-7731"; waits == [0.1, 0.2]
```

```python
def provider_down():
    raise TransientError("connection reset")

waits = []
retry(provider_down, attempts=4, base_delay=0.5, max_delay=1.5, sleep=waits.append)
# raises the TransientError from the 4th call; waits == [0.5, 1.0, 1.5]
```

```python
def card_declined():
    raise ValueError("card declined")

waits = []
retry(card_declined, sleep=waits.append)
# raises ValueError("card declined") after a single call; waits == []
```

## Constraints

- `attempts` is at most 100.
- `base_delay` and `max_delay` are at least 0.
