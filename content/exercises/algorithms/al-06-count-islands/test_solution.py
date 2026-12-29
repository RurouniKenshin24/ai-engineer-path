import copy
import time

from solution import count_islands


def make_grid(*rows: str) -> list[list[str]]:
    return [list(row) for row in rows]


def test_counts_separate_islands():
    grid = make_grid(
        "01100",
        "00101",
        "11001",
        "10010",
    )
    assert count_islands(grid) == 4


def test_only_water_or_only_land():
    assert count_islands(make_grid("000", "000")) == 0
    assert count_islands(make_grid("1111", "1111", "1111")) == 1


def test_empty_grid_and_empty_rows_give_zero():
    assert count_islands([]) == 0
    assert count_islands([[]]) == 0
    assert count_islands([[], [], []]) == 0


def test_cells_touching_only_at_a_corner_are_separate_islands():
    assert count_islands(make_grid("101", "010", "101")) == 5


def test_a_winding_island_counts_once():
    assert count_islands(make_grid("10101", "10101", "11111")) == 1
    assert count_islands(make_grid("11111", "00001", "11111", "10000", "11111")) == 1


def test_the_grid_does_not_wrap_around_at_the_edges():
    assert count_islands(make_grid("101")) == 2
    assert count_islands(make_grid("1", "0", "1")) == 2
    assert count_islands(make_grid("1001", "0000", "1001")) == 4


def test_grid_is_not_modified():
    grid = make_grid("1100", "0110", "0001")
    before = copy.deepcopy(grid)
    assert count_islands(grid) == 2
    assert grid == before
    assert count_islands(grid) == 2


def test_100_by_100_all_land_grid_is_one_island():
    grid = [["1"] * 100 for _ in range(100)]  # one island of 10,000 cells
    started = time.perf_counter()
    result = count_islands(grid)
    elapsed = time.perf_counter() - started
    assert result == 1
    assert elapsed < 0.5, f"a 100x100 grid took {elapsed:.2f}s (the limit is 0.5s)"
