import pytest
from solution import TTLCache


class Clock:
    """A clock that shows whatever time the test sets."""

    def __init__(self, now: float = 500.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_get_returns_what_was_set_or_the_default():
    cache = TTLCache(3, 10.0, Clock())
    cache.set("a", 1)
    cache.set(("b", 2), [2])
    assert cache.get("a") == 1
    assert cache.get(("b", 2)) == [2]
    assert cache.get("zzz") is None
    assert cache.get("zzz", "fallback") == "fallback"


@pytest.mark.parametrize("value", [None, 0, "", False])
def test_empty_looking_values_are_stored_like_any_other(value):
    cache = TTLCache(2, 10.0, Clock())
    cache.set("a", value)
    assert cache.get("a", "fallback") is value
    assert len(cache) == 1


def test_entry_expires_exactly_at_ttl():
    clock = Clock()
    cache = TTLCache(2, 10.0, clock)
    cache.set("a", 1)
    clock.now += 9.75
    assert cache.get("a") == 1
    clock.now += 0.25
    assert cache.get("a", "gone") == "gone"


def test_get_does_not_extend_the_life_of_an_entry():
    clock = Clock()
    cache = TTLCache(2, 10.0, clock)
    cache.set("a", 1)
    clock.now += 6.0
    assert cache.get("a") == 1
    clock.now += 4.0
    assert cache.get("a") is None


def test_least_recently_used_entry_is_evicted_and_get_counts_as_use():
    cache = TTLCache(3, 10.0, Clock())
    for key in ["a", "b", "c"]:
        cache.set(key, key.upper())
    assert cache.get("a") == "A"
    cache.set("d", "D")
    assert [cache.get(key) for key in ["a", "b", "c", "d"]] == ["A", None, "C", "D"]
    assert len(cache) == 3


def test_expired_entries_make_room_before_live_ones():
    clock = Clock()
    cache = TTLCache(3, 10.0, clock)
    cache.set("old", 1)
    clock.now += 5.0
    cache.set("b", 2)
    cache.set("c", 3)
    assert cache.get("old") == 1  # now the most recently used, but the first to expire
    clock.now += 5.0
    cache.set("d", 4)
    assert [cache.get(key) for key in ["old", "b", "c", "d"]] == [None, 2, 3, 4]


def test_setting_an_existing_key_renews_value_expiry_and_recency():
    clock = Clock()
    cache = TTLCache(2, 10.0, clock)
    cache.set("a", 1)
    cache.set("b", 2)
    clock.now += 6.0
    cache.set("a", 100)
    cache.set("c", 3)  # "b" is now the least recently used
    assert cache.get("b") is None
    clock.now += 6.0  # 12 seconds after "a" was first set, 6 after it was set again
    assert cache.get("a") == 100


def test_setting_an_existing_key_never_pushes_another_out():
    cache = TTLCache(2, 10.0, Clock())
    cache.set("a", 1)
    cache.set("b", 2)
    cache.set("b", 20)  # "a" is the least recently used, and must stay
    assert [cache.get("a"), cache.get("b")] == [1, 20]
    assert len(cache) == 2


def test_len_counts_only_live_entries():
    clock = Clock()
    cache = TTLCache(5, 10.0, clock)
    assert len(cache) == 0
    cache.set("a", 1)
    clock.now += 4.0
    cache.set("b", 2)
    cache.set("c", 3)
    assert len(cache) == 3
    clock.now += 6.0
    assert len(cache) == 2
    clock.now += 4.0
    assert len(cache) == 0


@pytest.mark.parametrize("max_size", [0, -3])
def test_max_size_below_one_raises_value_error(max_size):
    with pytest.raises(ValueError):
        TTLCache(max_size, 10.0, Clock())
