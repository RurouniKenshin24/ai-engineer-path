import time
from collections.abc import Callable, Hashable
from typing import Any


class TTLCache:
    """A cache of at most `max_size` entries, each live for `ttl_s` seconds after it is set."""

    def __init__(
        self, max_size: int, ttl_s: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        raise NotImplementedError

    def get(self, key: Hashable, default: Any = None) -> Any:
        """Return the value of a live entry, or default."""
        raise NotImplementedError

    def set(self, key: Hashable, value: Any) -> None:
        """Store value under key with a full time to live."""
        raise NotImplementedError

    def __len__(self) -> int:
        """Return the number of live entries."""
        raise NotImplementedError
