import gc
import inspect
import time
import weakref

import pytest
from solution import TTLCache

# Time comes only from a clock the tests move by hand, so nothing here sleeps or races.


class Clock:
    """A clock that shows whatever time the test sets."""

    def __init__(self, now: float = 1_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class Item:
    """A value the cache can hold, which a weak reference can watch to see when it is let go."""

    def __init__(self, name: str) -> None:
        self.name = name


def let_go(ref: weakref.ref) -> bool:
    """True if nothing holds the watched value any more, so the cache has dropped it."""
    gc.collect()
    return ref() is None


# The constructor and the interface


@pytest.mark.parametrize("capacity", [0, -1])
def test_a_capacity_below_one_is_refused(capacity):
    with pytest.raises(ValueError):
        TTLCache(capacity, 10.0, clock=Clock())


@pytest.mark.parametrize("ttl", [0, 0.0, -5.0])
def test_a_ttl_that_is_not_above_zero_is_refused(ttl):
    with pytest.raises(ValueError):
        TTLCache(3, ttl, clock=Clock())


def test_the_interface_matches_the_starter():
    clock = inspect.signature(TTLCache).parameters["clock"]
    assert clock.kind is inspect.Parameter.KEYWORD_ONLY, "pass clock by keyword: clock=..."
    assert clock.default is time.monotonic, "the clock defaults to time.monotonic"
    ttl = inspect.signature(TTLCache.put).parameters["ttl"]
    assert ttl.kind is inspect.Parameter.KEYWORD_ONLY, "put's ttl is keyword-only: ttl=..."
    assert ttl.default is None


def test_the_default_clock_works():
    cache = TTLCache(2, 60.0)
    cache.put("a", 1)
    assert cache.get("a") == 1, "60 seconds can't pass during a test"


def test_a_new_cache_is_empty_with_zero_counts():
    cache = TTLCache(3, 10.0, clock=Clock())
    assert len(cache) == 0
    assert (cache.hits, cache.misses) == (0, 0)


# get, hits and misses


def test_get_returns_what_was_put_and_counts_a_hit():
    cache = TTLCache(3, 10.0, clock=Clock())
    cache.put("kettle", 25.0)
    cache.put(("sku", 7), [1, 2])
    assert cache.get("kettle") == 25.0
    assert cache.get(("sku", 7)) == [1, 2]
    assert (cache.hits, cache.misses) == (2, 0)


def test_a_missing_key_returns_the_default_and_counts_a_miss():
    cache = TTLCache(3, 10.0, clock=Clock())
    assert cache.get("nothing") is None
    assert cache.get("nothing", "ask the database") == "ask the database"
    assert (cache.hits, cache.misses) == (0, 2)


@pytest.mark.parametrize("value", [None, 0, "", False])
def test_a_stored_value_that_looks_empty_is_still_a_hit(value):
    cache = TTLCache(2, 10.0, clock=Clock())
    cache.put("a", value)
    assert cache.get("a", "default") is value
    assert (cache.hits, cache.misses) == (1, 0), "a stored None, 0 or '' is a hit, not a miss"


def test_an_entry_expires_exactly_at_its_expiry_time():
    clock = Clock(100.0)
    cache = TTLCache(2, 30.0, clock=clock)
    cache.put("a", 1)  # expires at 130
    clock.now = 129.999
    assert cache.get("a") == 1, "at 129.999 the entry still has a moment to live"
    clock.now = 130.0
    assert cache.get("a", "gone") == "gone", "an entry has expired once now >= its expiry"
    assert (cache.hits, cache.misses) == (1, 1)


def test_an_expired_get_is_a_miss_and_removes_the_entry():
    clock = Clock()
    cache = TTLCache(2, 10.0, clock=clock)
    item = Item("kettle")
    watch = weakref.ref(item)
    cache.put("a", item)
    del item
    clock.now += 10.0
    assert cache.get("a") is None
    assert cache.misses == 1
    assert let_go(watch), "an expired get removes the entry: the cache must not keep its value"


def test_a_hit_does_not_extend_the_expiry():
    clock = Clock(0.0)
    cache = TTLCache(2, 10.0, clock=clock)
    cache.put("a", 1)  # expires at 10
    clock.now = 9.0
    assert cache.get("a") == 1
    clock.now = 10.0
    assert cache.get("a") is None, "a hit at 9 must not push the expiry past 10"


def test_a_hit_makes_the_entry_the_most_recently_used():
    cache = TTLCache(3, 60.0, clock=Clock())
    for key in ["a", "b", "c"]:
        cache.put(key, key.upper())
    assert cache.get("a") == "A"  # now b is the least recently used
    cache.put("d", "D")
    assert "b" not in cache, "the hit on a made b the least recently used, so b goes"
    assert all(key in cache for key in ["a", "c", "d"])


# put: overwriting and per-call ttls


def test_overwriting_replaces_the_value_and_resets_the_expiry():
    clock = Clock(0.0)
    cache = TTLCache(2, 10.0, clock=clock)
    cache.put("a", "old")  # expires at 10
    clock.now = 8.0
    cache.put("a", "new")  # expires at 18
    clock.now = 15.0
    assert cache.get("a") == "new", "overwriting at 8 gives a fresh 10 seconds, to 18"
    clock.now = 18.0
    assert cache.get("a") is None


def test_overwriting_makes_the_entry_the_most_recently_used():
    cache = TTLCache(2, 60.0, clock=Clock())
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("a", 10)  # now b is the least recently used
    cache.put("c", 3)
    assert "b" not in cache, "overwriting a made b the least recently used"
    assert cache.get("a") == 10


def test_overwriting_never_drops_another_entry():
    cache = TTLCache(2, 60.0, clock=Clock())
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("b", 20)  # a full cache, but b is already there: nothing has to go
    assert len(cache) == 2
    assert [cache.get("a"), cache.get("b")] == [1, 20]


def test_a_per_call_ttl_replaces_the_default_for_that_entry():
    clock = Clock(0.0)
    cache = TTLCache(3, 60.0, clock=clock)
    cache.put("flash sale", 9.99, ttl=5.0)  # expires at 5
    cache.put("kettle", 25.0)  # expires at 60
    clock.now = 4.0
    assert "flash sale" in cache
    clock.now = 5.0
    assert "flash sale" not in cache, "ttl=5.0 means it expires at 5, not 60"
    assert "kettle" in cache
    clock.now = 60.0
    assert "kettle" not in cache


def test_overwriting_without_a_ttl_goes_back_to_the_default():
    clock = Clock(0.0)
    cache = TTLCache(2, 10.0, clock=clock)
    cache.put("a", 1, ttl=100.0)
    clock.now = 1.0
    cache.put("a", 2)  # the default ttl again: expires at 11
    clock.now = 10.9
    assert "a" in cache
    clock.now = 11.0
    assert "a" not in cache, "ttl=None means the cache's ttl, even for a key stored with another"


@pytest.mark.parametrize("bad", [0, 0.0, -1.0])
def test_a_per_call_ttl_that_is_not_above_zero_is_refused_and_changes_nothing(bad):
    clock = Clock(0.0)
    cache = TTLCache(2, 10.0, clock=clock)
    cache.put("a", 1)  # expires at 10
    cache.put("b", 2)
    clock.now = 5.0
    with pytest.raises(ValueError):
        cache.put("a", 99, ttl=bad)
    with pytest.raises(ValueError):
        cache.put("c", 3, ttl=bad)  # the cache is full: nothing may be dropped to make room
    assert ("a" in cache, "b" in cache, "c" in cache) == (True, True, False)
    assert cache.get("a") == 1, "a refused put leaves the old value"
    assert (cache.hits, cache.misses) == (1, 0)
    clock.now = 10.0
    assert "a" not in cache, "a refused put leaves the old expiry too"


def test_put_changes_no_counters():
    clock = Clock(0.0)
    cache = TTLCache(1, 10.0, clock=clock)
    cache.put("a", 1)
    cache.put("a", 2)
    cache.put("b", 3)  # drops a
    clock.now = 20.0
    cache.put("c", 4)  # replaces the expired b
    assert (cache.hits, cache.misses) == (0, 0)


# A full cache


def test_a_full_cache_drops_the_least_recently_used_entry():
    cache = TTLCache(3, 60.0, clock=Clock())
    for key in ["a", "b", "c"]:
        cache.put(key, key.upper())
    cache.put("d", "D")
    assert "a" not in cache, "a was used least recently"
    assert [cache.get(key) for key in ["b", "c", "d"]] == ["B", "C", "D"], "only one entry goes"
    assert len(cache) == 3


def test_the_dropped_least_recently_used_value_is_let_go():
    cache = TTLCache(1, 60.0, clock=Clock())
    item = Item("kettle")
    watch = weakref.ref(item)
    cache.put("a", item)
    del item
    cache.put("b", 2)  # full, and nothing has expired: a goes
    assert let_go(watch), "a dropped entry is removed: the cache must not keep its value"
    assert cache.get("b") == 2


def test_a_full_cache_drops_expired_entries_before_the_least_recently_used():
    clock = Clock(0.0)
    cache = TTLCache(3, 60.0, clock=clock)
    cache.put("a", 1, ttl=5.0)  # expires at 5
    clock.now = 1.0
    cache.put("b", 2)
    cache.put("c", 3)
    clock.now = 2.0
    assert cache.get("a") == 1  # a is now the most recently used, and b the least
    clock.now = 5.0
    cache.put("d", 4)
    assert "b" in cache, "an expired entry goes first: b was the least recently used, but live"
    assert [cache.get(key) for key in ["b", "c", "d"]] == [2, 3, 4]


def test_a_full_cache_drops_every_expired_entry():
    clock = Clock(0.0)
    cache = TTLCache(3, 60.0, clock=clock)
    first, second = Item("first"), Item("second")
    watches = [weakref.ref(first), weakref.ref(second)]
    cache.put("a", first, ttl=5.0)
    cache.put("b", second, ttl=5.0)
    cache.put("c", 3)
    del first, second
    clock.now = 6.0
    # The cache still holds three entries, two of them expired, so it is full.
    cache.put("d", 4)
    assert all(let_go(watch) for watch in watches), (
        "a full cache removes every expired entry, not just enough to make room"
    )
    assert ("c" in cache, "d" in cache) == (True, True)
    assert len(cache) == 2


def test_a_new_key_is_never_refused_when_full():
    cache = TTLCache(1, 60.0, clock=Clock())
    cache.put("a", 1)
    cache.put("b", 2)
    assert ("a" in cache, cache.get("b")) == (False, 2)


# len and in


def test_len_counts_only_unexpired_entries():
    clock = Clock(0.0)
    cache = TTLCache(5, 10.0, clock=clock)
    cache.put("a", 1)  # expires at 10
    clock.now = 4.0
    cache.put("b", 2)  # expires at 14
    cache.put("c", 3, ttl=20.0)  # expires at 24
    assert len(cache) == 3
    clock.now = 10.0
    assert len(cache) == 2
    clock.now = 14.0
    assert len(cache) == 1
    clock.now = 24.0
    assert len(cache) == 0


def test_len_changes_no_recency_and_no_counters():
    cache = TTLCache(2, 60.0, clock=Clock())
    cache.put("a", 1)
    cache.put("b", 2)
    assert len(cache) == 2
    assert (cache.hits, cache.misses) == (0, 0)
    cache.put("c", 3)
    assert "a" not in cache, "len must not change which entry is the least recently used"


def test_in_reports_only_unexpired_entries():
    clock = Clock(0.0)
    cache = TTLCache(3, 10.0, clock=clock)
    cache.put("a", 1)
    cache.put("b", None)
    assert "a" in cache
    assert "b" in cache, "a stored None is still in the cache"
    assert "z" not in cache
    clock.now = 10.0
    assert "a" not in cache, "an expired entry is not in the cache"


def test_in_changes_no_counters():
    clock = Clock(0.0)
    cache = TTLCache(2, 10.0, clock=clock)
    cache.put("a", 1)
    assert "a" in cache
    assert "z" not in cache
    clock.now = 10.0
    assert "a" not in cache
    assert (cache.hits, cache.misses) == (0, 0), "in is a question: it counts no hit or miss"


def test_in_changes_no_recency():
    cache = TTLCache(2, 60.0, clock=Clock())
    cache.put("a", 1)
    cache.put("b", 2)
    assert "a" in cache  # a must stay the least recently used
    cache.put("c", 3)
    assert "a" not in cache, "in must not make an entry more recently used"
    assert ("b" in cache, "c" in cache) == (True, True)


def test_in_does_not_remove_an_expired_entry():
    clock = Clock(0.0)
    cache = TTLCache(2, 10.0, clock=clock)
    item = Item("kettle")
    watch = weakref.ref(item)
    cache.put("a", item)
    del item
    clock.now = 10.0
    assert "a" not in cache
    assert not let_go(watch), "in must not remove an expired entry"
    assert cache.get("a") is None
    assert cache.misses == 1
    assert let_go(watch), "the expired get removes it"


# A longer run


def test_a_morning_of_product_lookups():
    clock = Clock(0.0)
    cache = TTLCache(2, 30.0, clock=clock)
    cache.put("kettle", 25.0)  # expires at 30
    cache.put("lamp", 40.0, ttl=5.0)  # expires at 5
    assert cache.get("kettle") == 25.0  # a hit; the kettle is now the most recent
    clock.now = 5.0
    assert "lamp" not in cache
    assert cache.get("lamp", "ask inventory") == "ask inventory"  # a miss; the lamp goes
    cache.put("mug", 8.0)  # expires at 35
    cache.put("desk", 120.0)  # full: the kettle, last used at 0, goes
    assert cache.get("kettle") is None
    assert (cache.hits, cache.misses, len(cache)) == (1, 2, 2)
    clock.now = 34.0
    assert cache.get("desk") == 120.0  # stored at 5, so live until 35
    clock.now = 35.0
    assert ("mug" in cache, "desk" in cache) == (False, False)
    assert (cache.hits, cache.misses, len(cache)) == (2, 2, 0)
