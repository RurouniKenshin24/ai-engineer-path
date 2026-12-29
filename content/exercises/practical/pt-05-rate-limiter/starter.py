import time
from collections.abc import Callable


class RateLimiter:
    """Allow each key at most `limit` requests in any window of `window_s` seconds."""

    def __init__(
        self, limit: int, window_s: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        raise NotImplementedError

    def allow(self, key: str) -> bool:
        """Count a request for key and return True, or return False if the budget is spent."""
        raise NotImplementedError

    def retry_after(self, key: str) -> float:
        """Return the seconds until a request for key would be allowed; 0.0 if it would now."""
        raise NotImplementedError
