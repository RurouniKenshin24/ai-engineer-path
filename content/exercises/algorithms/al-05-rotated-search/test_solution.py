import math

import pytest
from solution import search_rotated


def rotated(values, start):
    """values turned so that it begins with values[start]."""
    return values[start:] + values[:start]


def refuse(how):
    def method(self, *args):
        raise AssertionError(f"{how} reads every item; only a few positions may be read")

    return method


class CountingList(list):
    """A list that records the positions read from it and refuses to be read from end to end."""

    def __init__(self, items):
        super().__init__(items)
        self.positions_read = set()

    def __getitem__(self, index):
        item = super().__getitem__(index)
        if isinstance(index, slice):
            self.positions_read.update(range(*index.indices(len(self))))
        else:
            self.positions_read.add(index % len(self))
        return item

    __iter__ = refuse("looping over nums")
    __reversed__ = refuse("reversed(nums)")
    __contains__ = refuse("`in` on nums")
    index = refuse("nums.index()")
    count = refuse("nums.count()")
    copy = refuse("nums.copy()")
    __add__ = __radd__ = refuse("joining nums to a list")
    __mul__ = __rmul__ = refuse("repeating nums")


SHORT_LISTS = [[-40, 17], [-40, -7, 3, 18, 26, 51, 90], [-40, -7, 3, 18, 26, 51, 90, 112]]


@pytest.mark.parametrize(
    "values, start",
    [
        pytest.param(values, start, id=f"{len(values)}-items-start-{start}")
        for values in SHORT_LISTS
        for start in range(len(values))
    ],
)
def test_every_item_is_found_whatever_the_rotation(values, start):
    nums = rotated(values, start)
    for position, value in enumerate(nums):
        assert search_rotated(nums, value) == position
    for missing in (-41, -8, 0, 20, 52, 91, 200):
        assert search_rotated(nums, missing) == -1


def test_a_list_that_is_not_rotated():
    nums = [2, 5, 9, 14, 20, 27]
    assert search_rotated(nums, 2) == 0
    assert search_rotated(nums, 14) == 3
    assert search_rotated(nums, 27) == 5
    assert search_rotated(nums, 10) == -1


def test_missing_targets_give_minus_one():
    nums = [61, 75, 98, 4, 19, 33]
    for missing in (0, 5, 50, 62, 99, 100):
        assert search_rotated(nums, missing) == -1


def test_a_single_item():
    assert search_rotated([8], 8) == 0
    assert search_rotated([8], 3) == -1
    assert search_rotated([8], 9) == -1


def test_an_empty_list_gives_minus_one():
    assert search_rotated([], 5) == -1


def test_a_million_items_need_only_a_few_reads():
    size = 1_000_000
    limit = math.floor(3 * math.log2(size) + 10)  # 69
    values = list(range(0, 2 * size, 2))  # the even numbers below 2,000,000
    # (rotation start, target, expected position); a missing target comes first.
    cases = [
        (400_000, 1_234_567, -1),
        (400_000, 1_400_000, 300_000),
        (400_000, 246_912, 723_456),
        (0, 1_999_998, 999_999),
        (999_999, 0, 1),
        (654_321, -6, -1),
        (654_321, 2_000_000, -1),
    ]
    for start, target, expected in cases:
        nums = CountingList(rotated(values, start))
        result = search_rotated(nums, target)
        assert result == expected, f"looked for {target:,} in a list rotated at {start:,}"
        reads = len(nums.positions_read)
        assert reads <= limit, (
            f"searching {size:,} items read {reads:,} positions (the limit is {limit})"
        )
