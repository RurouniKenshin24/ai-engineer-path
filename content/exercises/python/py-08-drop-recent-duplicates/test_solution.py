from collections.abc import Iterator
from itertools import count, islice

import pytest
from solution import drop_recent_duplicates


class EndlessFeed:
    """An endless feed, "e0", "e0", "e1", "e1", ...; counts the events read from it.

    It gives up after 1,000 events, so that reading ahead without end fails instead of hanging.
    """

    def __init__(self) -> None:
        self.read = 0

    def __iter__(self) -> Iterator[str]:
        for number in count():
            assert self.read < 1_000, "read 1,000 events from an endless feed without stopping"
            self.read += 1
            yield f"e{number // 2}"


def kept(events: list[str], window: int) -> list[str]:
    return list(drop_recent_duplicates(events, window))


def test_drops_an_event_seen_within_the_window():
    assert kept(["a", "b", "a", "c", "b", "d"], 3) == ["a", "b", "c", "d"]


def test_window_of_zero_keeps_everything():
    events = ["a", "a", "a", "b", "b"]
    assert kept(events, 0) == events


def test_a_repeat_just_outside_the_window_is_kept():
    events = ["a", "b", "c", "a"]
    assert kept(events, 2) == ["a", "b", "c", "a"]
    assert kept(events, 3) == ["a", "b", "c"]


def test_window_counts_input_events_including_dropped_ones():
    assert kept(["a", "a", "a", "a", "a"], 1) == ["a"]
    assert kept(["a", "b", "a", "b", "a", "b"], 2) == ["a", "b"]
    # Over the input, the last "a" has only "b", "b" before it; the kept events end "a", "b".
    assert kept(["a", "b", "b", "a"], 2) == ["a", "b", "a"]


def test_a_later_copy_still_counts_after_an_earlier_one_leaves_the_window():
    assert kept(["a", "a", "b", "a", "c", "a"], 2) == ["a", "b", "c"]


def test_reads_a_one_shot_iterator_and_each_call_starts_from_nothing():
    assert list(drop_recent_duplicates(iter(["x", "y", "x"]), 5)) == ["x", "y"]
    assert list(drop_recent_duplicates(iter(["y", "x", "y"]), 5)) == ["y", "x"]
    assert kept([], 5) == []


def test_takes_ten_events_from_an_endless_feed():
    result = drop_recent_duplicates(EndlessFeed(), 4)
    assert list(islice(result, 10)) == [f"e{number}" for number in range(10)]


def test_reads_no_further_than_the_event_it_hands_out():
    feed = EndlessFeed()
    result = drop_recent_duplicates(feed, 4)
    assert feed.read == 0, f"calling the function already read {feed.read} events"
    for wanted, position in [("e0", 1), ("e1", 3), ("e2", 5)]:
        assert next(result) == wanted
        assert feed.read == position, (
            f"read {feed.read} events to hand out {wanted!r}, which is event number {position}"
        )


@pytest.mark.parametrize("window", [-1, -100])
def test_negative_window_raises_value_error_at_the_call(window):
    with pytest.raises(ValueError):
        drop_recent_duplicates(["a"], window)
