import random
import time
from collections.abc import Callable, Iterable

# Given: the two errors this client deals in. The tests create and catch them, so keep them
# as they are.


class APIError(Exception):
    """An error response from a model API.

    status is the HTTP status code. retry_after is how long, in seconds, the server asked the
    client to wait (from a Retry-After header), or None if it did not say.
    """

    def __init__(self, status: int, message: str = "", retry_after: float | None = None) -> None:
        super().__init__(f"{status} {message}".rstrip())
        self.status = status
        self.message = message
        self.retry_after = retry_after


class IncompleteStreamError(ConnectionError):
    """A stream that ended before the model said it had finished."""


def _is_retryable(error: Exception) -> bool:
    """Whether a failed call may succeed if it is sent again."""
    if isinstance(error, APIError):
        return error.status in (408, 429) or error.status >= 500
    return isinstance(error, (TimeoutError, ConnectionError))


def call_with_retries(
    send: Callable[[], dict],
    *,
    max_attempts: int = 3,
    base_delay: float = 0.5,
    max_delay: float = 8.0,
    sleep: Callable[[float], None] = time.sleep,
    rng: random.Random | None = None,
) -> dict:
    """Call send() and return its result, retrying failures that may pass.

    Retryable: an APIError with status 408, 429 or 500 and above; TimeoutError; ConnectionError
    (IncompleteStreamError included). Any other error is raised at once, with no wait.

    send is called at most max_attempts times; if the last call fails, its error is raised
    as it is, with no wait after it. Before retry n (n = 1, 2, ...), wait the error's
    retry_after if it is not None, otherwise rng.random() * min(max_delay, base_delay *
    2 ** (n - 1)). Wait only by calling sleep. rng is anything with a random() method like
    random.Random's; if it is None, use a new random.Random(). Raise ValueError if
    max_attempts is less than 1, without calling send.
    """
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    rng = random.Random() if rng is None else rng
    for retry in range(1, max_attempts):
        try:
            return send()
        except Exception as error:
            if not _is_retryable(error):
                raise
            wait = error.retry_after if isinstance(error, APIError) else None
            if wait is None:
                wait = rng.random() * min(max_delay, base_delay * 2 ** (retry - 1))
            sleep(wait)
    return send()  # the last attempt: whatever it raises goes to the caller


def collect_stream(events: Iterable[dict]) -> tuple[str, dict]:
    """Read a stream of events and return (text, summary).

    text joins the "text" events' text in order. summary is {"input_tokens": int,
    "output_tokens": int, "stop_reason": str}. The event types:

    - {"type": "text", "text": str}: the next piece of the reply.
    - {"type": "usage", "input_tokens": int, "output_tokens": int}: running totals so far;
      either key may be missing. A later value replaces an earlier one. A count never
      reported is 0.
    - {"type": "stop", "reason": str}: the model has finished. Events may still follow it,
      such as a last "usage" event.
    - {"type": "error", "status": int, "message": str}: raise APIError(status, message) at
      once, without reading further.
    - anything else, such as {"type": "ping"}: ignore it.

    Raise IncompleteStreamError if the events end without a "stop" event.
    """
    pieces: list[str] = []
    counts = {"input_tokens": 0, "output_tokens": 0}
    stop_reason: str | None = None
    for event in events:
        kind = event.get("type")
        if kind == "text":
            pieces.append(event["text"])
        elif kind == "usage":
            counts.update({k: event[k] for k in counts if k in event})
        elif kind == "stop":
            stop_reason = event["reason"]
        elif kind == "error":
            raise APIError(event["status"], event["message"])
    if stop_reason is None:
        raise IncompleteStreamError("the stream ended before a stop event")
    return "".join(pieces), {**counts, "stop_reason": stop_reason}
