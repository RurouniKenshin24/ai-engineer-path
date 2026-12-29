import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any


class TTLCache:
    """A cache of at most `max_size` entries, each live for `ttl_s` seconds after it is set."""

    def __init__(
        self, max_size: int, ttl_s: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        if max_size < 1:
            raise ValueError(f"max_size must be at least 1, got {max_size}")
        self.max_size = max_size
        self.ttl_s = ttl_s
        self.clock = clock
        # key -> (value, expiry time), least recently used first.
        self._entries: OrderedDict[Hashable, tuple[Any, float]] = OrderedDict()

    def _drop_expired(self) -> None:
        now = self.clock()
        expired = [key for key, (_, expires_at) in self._entries.items() if now >= expires_at]
        for key in expired:
            del self._entries[key]

    def get(self, key: Hashable, default: Any = None) -> Any:
        """Return the value of a live entry, or default."""
        if key not in self._entries:
            return default
        value, expires_at = self._entries[key]
        if self.clock() >= expires_at:
            del self._entries[key]
            return default
        self._entries.move_to_end(key)
        return value

    def set(self, key: Hashable, value: Any) -> None:
        """Store value under key with a full time to live."""
        if key not in self._entries and len(self._entries) >= self.max_size:
            self._drop_expired()
            if len(self._entries) >= self.max_size:
                self._entries.popitem(last=False)
        self._entries[key] = (value, self.clock() + self.ttl_s)
        self._entries.move_to_end(key)

    def __len__(self) -> int:
        """Return the number of live entries."""
        self._drop_expired()
        return len(self._entries)
