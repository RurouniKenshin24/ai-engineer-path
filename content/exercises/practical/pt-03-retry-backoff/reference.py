import time
from collections.abc import Callable


class TransientError(Exception):
    """A failure that may go away if the call is tried again."""


def retry[T](
    func: Callable[[], T],
    *,
    attempts: int = 5,
    base_delay: float = 0.1,
    max_delay: float = 2.0,
    retry_on: tuple[type[BaseException], ...] = (TransientError,),
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Call func and return its result, retrying retryable errors with exponential backoff."""
    if attempts < 1:
        raise ValueError(f"attempts must be at least 1, got {attempts}")
    for retries_so_far in range(attempts - 1):
        try:
            return func()
        except retry_on:
            sleep(min(base_delay * 2**retries_so_far, max_delay))
    # The last attempt: whatever it raises propagates unchanged.
    return func()
