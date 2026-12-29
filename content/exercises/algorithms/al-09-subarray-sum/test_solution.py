import random
import time

from solution import count_subarrays


def test_counts_every_run_that_adds_up_to_k():
    assert count_subarrays([2, 3, 5, 1, 4], 5) == 3
    assert count_subarrays([4, 2, 2, 6], 4) == 2


def test_overlapping_runs_all_count():
    assert count_subarrays([1, 2, 1, 2, 1], 3) == 4
    assert count_subarrays([1, 2, 1, 2, 1], 6) == 2


def test_negative_numbers_are_handled():
    assert count_subarrays([3, -1, 4, -3, 2], 3) == 4
    assert count_subarrays([-2, -3, 1], -5) == 1
    assert count_subarrays([2, -2, 2], 2) == 3


def test_zeros_with_k_zero_count_every_run():
    assert count_subarrays([0, 0, 0], 0) == 6
    assert count_subarrays([0, 0, 0, 0], 0) == 10


def test_runs_that_cancel_out_add_up_to_zero():
    assert count_subarrays([5, -5, 5, -5], 0) == 4
    assert count_subarrays([6, -2, -4, 3, 3], 0) == 2


def test_a_single_entry():
    assert count_subarrays([7], 7) == 1
    assert count_subarrays([7], 3) == 0
    assert count_subarrays([0], 0) == 1


def test_no_matching_run_gives_zero():
    assert count_subarrays([1, 2, 4], 100) == 0
    assert count_subarrays([], 0) == 0


def test_input_is_not_modified():
    nums = [4, -1, 3, 0, 2]
    before = list(nums)
    assert count_subarrays(nums, 3) == 3
    assert nums == before


def test_long_lists_are_counted_quickly():
    # The shorter list comes first, so a far slower solution fails there within a second.
    for size, expected in ((1_000, 680), (10_000, 29_133)):
        nums = random.Random(41).choices(range(-30, 31), k=size)
        started = time.perf_counter()
        result = count_subarrays(nums, 45)
        elapsed = time.perf_counter() - started
        assert result == expected
        assert elapsed < 0.1, f"{size:,} numbers took {elapsed:.2f}s (the limit is 0.1s)"
