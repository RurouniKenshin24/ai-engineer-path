from itertools import combinations

from solution import all_subsets


def expected_subsets(items):
    """Every subset of items as a list in items' order, sorted so results compare in any order."""
    return sorted(list(c) for size in range(len(items) + 1) for c in combinations(items, size))


def test_an_empty_list_has_only_the_empty_subset():
    assert all_subsets([]) == [[]]


def test_one_item_gives_the_empty_subset_and_itself():
    assert sorted(all_subsets([5])) == [[], [5]]


def test_three_items_give_all_eight_subsets():
    expected = [[], [4], [4, 8], [4, 8, 15], [4, 15], [8], [8, 15], [15]]
    assert sorted(all_subsets([4, 8, 15])) == expected


def test_each_subset_is_a_list():
    result = all_subsets([6, 8])
    assert [type(subset).__name__ for subset in result] == ["list"] * 4


def test_n_items_give_2_to_the_n_subsets():
    for n in range(13):
        items = [(17 * i) % 29 for i in range(n)]  # n different numbers, not in sorted order
        result = all_subsets(items)
        assert len(result) == 2**n, f"{n} items gave {len(result)} subsets"


def test_no_subset_appears_twice():
    result = all_subsets([10, 20, 30, 40, 50, 60, 70, 80])
    assert len(result) == 256
    assert len({tuple(subset) for subset in result}) == 256


def test_each_subset_keeps_the_input_order():
    items = [9, 2, 7, 4]
    assert sorted(all_subsets(items)) == expected_subsets(items)
    assert [7, 2] not in all_subsets([2, 7])
    assert [7, 2] in all_subsets([7, 2])


def test_negative_numbers_and_zero_are_ordinary_items():
    items = [0, -3, 5, -1]
    assert sorted(all_subsets(items)) == expected_subsets(items)


def test_input_is_not_modified():
    items = [13, 2, 7]
    all_subsets(items)
    assert items == [13, 2, 7]
