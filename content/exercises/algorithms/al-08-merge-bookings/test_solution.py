import random
import time

from solution import merge_bookings


def test_overlapping_bookings_merge():
    assert merge_bookings([(1, 4), (3, 6), (8, 10)]) == [(1, 6), (8, 10)]
    assert merge_bookings([(1, 3), (2, 5), (4, 7)]) == [(1, 7)]
    assert merge_bookings([(1, 3), (1, 3)]) == [(1, 3)]


def test_touching_bookings_merge():
    assert merge_bookings([(1, 2), (2, 3)]) == [(1, 3)]
    assert merge_bookings([(5, 8), (1, 5)]) == [(1, 8)]


def test_bookings_with_a_gap_stay_separate():
    assert merge_bookings([(1, 2), (3, 4)]) == [(1, 2), (3, 4)]


def test_nested_bookings_are_absorbed():
    assert merge_bookings([(1, 10), (2, 3), (4, 8)]) == [(1, 10)]
    assert merge_bookings([(2, 3), (1, 10), (11, 12)]) == [(1, 10), (11, 12)]


def test_unsorted_input_gives_sorted_output():
    bookings = [(20, 25), (1, 3), (10, 12), (2, 4)]
    assert merge_bookings(bookings) == [(1, 4), (10, 12), (20, 25)]


def test_empty_input_gives_empty_list():
    assert merge_bookings([]) == []


def test_a_single_booking_comes_back_unchanged():
    assert merge_bookings([(4, 9)]) == [(4, 9)]


def test_input_is_not_modified():
    bookings = [(5, 7), (1, 3), (2, 6)]
    before = list(bookings)
    assert merge_bookings(bookings) == [(1, 7)]
    assert bookings == before


def test_15_000_bookings_are_merged_quickly():
    # 7,500 busy blocks, each made of two overlapping bookings, in shuffled order.
    bookings = [(10 * k, 10 * k + 5) for k in range(7_500)]
    bookings += [(10 * k + 3, 10 * k + 8) for k in range(7_500)]
    random.Random(8).shuffle(bookings)
    started = time.perf_counter()
    result = merge_bookings(bookings)
    elapsed = time.perf_counter() - started
    assert result == [(10 * k, 10 * k + 8) for k in range(7_500)]
    assert elapsed < 0.5, f"15,000 bookings took {elapsed:.2f}s (the limit is 0.5s)"
