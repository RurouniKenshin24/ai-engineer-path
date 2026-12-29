import time
from collections import deque
from collections.abc import Callable

# Both limiters take every reading of the time from clock(), a function of no arguments that
# gives a time in seconds and only moves forward. The default is time.monotonic; the tests pass
# a fake clock that they move by hand.


class TokenBucket:
    """Limit each key to `rate` requests a second on average, with bursts up to `capacity`.

    Every key gets a bucket of tokens of its own:

    - A key seen for the first time starts with a full bucket: `capacity` tokens.
    - Tokens come back continuously at `rate` a second, fractions included, and the bucket
      never holds more than `capacity`. Half a token earned now still counts later.
    - A request costs `cost` tokens. If the bucket holds at least that many, they are taken
      and the request is allowed; otherwise it is refused and takes nothing.

    Raise ValueError if rate is not a positive, finite number (0, a negative number, math.inf
    and math.nan are all refused), or if capacity is below 1.
    """

    def __init__(
        self, rate: float, capacity: int, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        raise NotImplementedError

    def allow(self, key: str, cost: int = 1) -> bool:
        """When key's bucket holds at least `cost` tokens, take them and return True; when
        it holds fewer, return False. A refused request takes no tokens.

        A cost of exactly `capacity` is allowed from a full bucket. A cost above `capacity`
        can never be paid, so it is always refused (and takes nothing). Raise ValueError if
        cost is below 1.
        """
        raise NotImplementedError

    def retry_after(self, key: str, cost: int = 1) -> float:
        """Return the wait in seconds before allow(key, cost) would succeed, provided nothing
        else is spent from key's bucket meanwhile: 0 when the tokens are already there,
        otherwise the time the missing ones take to come back at `rate` a second.

        A cost above `capacity` is never allowed: return math.inf. It takes no tokens. Raise
        ValueError if cost is below 1.
        """
        raise NotImplementedError


class SlidingWindowLog:
    """Cap each key's accepted requests at `limit` in every span of `window` seconds,
    keeping a log of their times.

    - At time `now`, the window is (now - window, now], open at the old end, so a time
      logged `window` seconds before `now` has already dropped out.
    - Only accepted requests are logged. A refused request is not.
    - Keys never share a log.

    `log` is a public attribute: a dict from each key to the times of its accepted requests,
    oldest first (a collections.deque suits). The tests read it. Each call to allow(key) or
    retry_after(key) first drops key's times that no longer count, so after the call log[key]
    holds only times inside the window. A key whose log is empty may be left out of the dict.

    Raise ValueError if limit is below 1, or if window is not a positive, finite number of
    seconds (0, a negative number, math.inf and math.nan are all refused).
    """

    log: dict[str, deque[float]]

    def __init__(
        self, limit: int, window: float, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        raise NotImplementedError

    def allow(self, key: str) -> bool:
        """While key has fewer than `limit` logged times in the window, append the current
        time to its log and return True; at the limit, return False and leave the log as it
        was."""
        raise NotImplementedError

    def retry_after(self, key: str) -> float:
        """Return the wait in seconds before allow(key) would succeed, provided nothing else
        is logged for key meanwhile: 0 while key is under its limit, otherwise the time until
        the oldest logged time in the window drops out. It logs nothing."""
        raise NotImplementedError
