import time
from collections import defaultdict, deque
from collections.abc import Callable


class RateLimiter:
    """Allow each key at most `limit` requests in any window of `window_s` seconds."""

    def __init__(
        self, limit: int, window_s: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.limit = limit
        self.window_s = window_s
        self.clock = clock
        # For each key, the times of its counted requests, oldest first.
        self._counted: defaultdict[str, deque[float]] = defaultdict(deque)

    def _window(self, key: str, now: float) -> deque[float]:
        times = self._counted[key]
        while times and now - times[0] >= self.window_s:
            times.popleft()
        return times

    def allow(self, key: str) -> bool:
        """Count a request for key and return True, or return False if the budget is spent."""
        now = self.clock()
        times = self._window(key, now)
        if len(times) >= self.limit:
            return False
        times.append(now)
        return True

    def retry_after(self, key: str) -> float:
        """Return the seconds until a request for key would be allowed; 0.0 if it would now."""
        now = self.clock()
        times = self._window(key, now)
        if len(times) < self.limit:
            return 0.0
        return times[0] + self.window_s - now
