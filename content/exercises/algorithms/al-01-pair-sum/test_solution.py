import random
import time

from solution import pair_indices


def test_finds_the_pair_that_adds_up_to_target():
    assert pair_indices([40, 15, 70, 25], 85) == (1, 2)
    assert pair_indices([8, 1], 9) == (0, 1)


def test_handles_negative_numbers():
    assert pair_indices([1250, -400, 830, 2100], 430) == (1, 2)
    assert pair_indices([-7, 3, -5, 9], -12) == (0, 2)
    assert pair_indices([6, -6, 11], 0) == (0, 1)


def test_equal_values_at_different_positions_form_a_pair():
    assert pair_indices([4, 4], 8) == (0, 1)
    assert pair_indices([5, 2, 5], 10) == (0, 2)
    assert pair_indices([0, 4, 0], 0) == (0, 2)


def test_a_number_is_never_paired_with_itself():
    assert pair_indices([3], 6) is None
    assert pair_indices([3, 4], 6) is None


def test_no_pair_gives_none():
    assert pair_indices([1, 2, 4], 100) is None
    assert pair_indices([], 0) is None


def test_the_pair_with_the_smallest_j_wins():
    # 3 + 3 (positions 1 and 2) ends earlier than 1 + 5 (positions 0 and 3).
    assert pair_indices([1, 3, 3, 5], 6) == (1, 2)


def test_the_smallest_i_wins_for_the_same_j():
    assert pair_indices([1, 1, 5, 9], 6) == (0, 2)
    assert pair_indices([7, 1, 7, 6], 13) == (0, 3)


def test_large_input_is_handled_quickly():
    # No two of the sampled numbers (all below 400 million) reach the target,
    # so only the last two entries form a pair.
    nums = random.Random(12).sample(range(400_000_000), 9_998) + [450_000_000] * 2
    started = time.perf_counter()
    result = pair_indices(nums, 900_000_000)
    elapsed = time.perf_counter() - started
    assert result == (9_998, 9_999)
    assert elapsed < 0.1, f"10,000 numbers took {elapsed:.2f}s (the limit is 0.1s)"
