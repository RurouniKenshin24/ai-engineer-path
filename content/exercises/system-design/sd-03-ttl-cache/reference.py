import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any


class TTLCache:
    """An in-memory cache of at most `capacity` entries, each of which expires.

    Time: every rule below reads the time from `clock`, a function that takes no arguments
    and returns seconds as a float. It never goes backwards. Read the time only through it,
    so that the tests can control it.

    Expiry: an entry put at time `now` with a lifetime `ttl` expires at `now + ttl`. It has
    expired once `clock() >= now + ttl`, and is live while the time is before that.

    Recency: putting an entry and a hit on it each make it the most recently used. Nothing
    else does: not `in`, not `len`, not a miss.

    Removing an entry means the cache keeps no reference to its value any more.
    """

    def __init__(
        self, capacity: int, ttl: float, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        """Make an empty cache with room for `capacity` entries, each living `ttl` seconds
        unless `put` says otherwise.

        Raise ValueError if capacity is below 1, or if ttl is not above 0.
        The hits and misses counters start at 0.
        """
        if capacity < 1:
            raise ValueError(f"capacity must be at least 1, not {capacity}")
        if ttl <= 0:
            raise ValueError(f"ttl must be above 0, not {ttl}")
        self._capacity = capacity
        self._ttl = ttl
        self._clock = clock
        self._hits = 0
        self._misses = 0
        # key -> (value, expires_at), from the least recently used to the most recent.
        self._entries: OrderedDict[Hashable, tuple[Any, float]] = OrderedDict()

    @property
    def hits(self) -> int:
        """How many times `get` has found a live entry."""
        return self._hits

    @property
    def misses(self) -> int:
        """How many times `get` has found no entry, or only an expired one."""
        return self._misses

    def get(self, key: Hashable, default: Any = None) -> Any:
        """Return the value stored under key if its entry is live, else default.

        - A live entry is a hit: add 1 to hits, make the entry the most recently used, and
          leave its expiry as it was (a hit never extends its life).
        - No entry is a miss: add 1 to misses and return default.
        - An expired entry is a miss too: add 1 to misses, remove the entry and return
          default.
        - A stored value of None, 0, "" or False is a hit like any other value.
        """
        entry = self._entries.get(key)
        if entry is None:
            self._misses += 1
            return default
        value, expires_at = entry
        if self._clock() >= expires_at:
            del self._entries[key]
            self._misses += 1
            return default
        self._entries.move_to_end(key)
        self._hits += 1
        return value

    def put(self, key: Hashable, value: Any, *, ttl: float | None = None) -> None:
        """Store value under key, living ttl seconds from now.

        - ttl=None means the cache's own ttl, even if the key was stored before with another.
        - A ttl that is not above 0 raises ValueError, and the cache is left exactly as it
          was: nothing added, replaced or removed, and the counters unchanged.
        - If the key is already stored, expired or not, replace its value, give it a fresh
          expiry (now + ttl) and make it the most recently used. This never removes another
          live entry.
        - A new key, when the cache stores fewer than capacity entries, is added as the most
          recently used.
        - A new key, when the cache already stores capacity entries (counting expired entries
          it hasn't removed yet): first remove every expired entry; if it still stores
          capacity entries, remove the least recently used one. Then add the new key as the
          most recently used.
        - put never changes hits or misses.
        """
        lifetime = self._ttl if ttl is None else ttl
        if lifetime <= 0:
            raise ValueError(f"ttl must be above 0, not {lifetime}")
        now = self._clock()
        if key not in self._entries and len(self._entries) >= self._capacity:
            expired = [k for k, (_, expires_at) in self._entries.items() if now >= expires_at]
            for k in expired:
                del self._entries[k]
            if len(self._entries) >= self._capacity:
                self._entries.popitem(last=False)
        self._entries[key] = (value, now + lifetime)
        self._entries.move_to_end(key)

    def __len__(self) -> int:
        """Return the number of live entries: expired ones don't count.

        len changes no entry's recency and neither counter.
        """
        now = self._clock()
        return sum(1 for _, expires_at in self._entries.values() if now < expires_at)

    def __contains__(self, key: Hashable) -> bool:
        """Return True if key has a live entry, so `key in cache` works.

        `in` changes nothing at all: not recency, not hits or misses, and it never removes an
        entry, even an expired one.
        """
        entry = self._entries.get(key)
        return entry is not None and self._clock() < entry[1]
