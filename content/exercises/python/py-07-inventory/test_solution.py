from dataclasses import FrozenInstanceError

import pytest
from solution import Item, low_stock, restock


def test_items_cannot_be_assigned_to():
    item = Item("GL-1", "Glue", 2)
    with pytest.raises(FrozenInstanceError):
        item.qty = 5


def test_items_can_be_kept_in_a_set():
    items = {Item("GL-1", "Glue", 2), Item("GL-1", "Glue", 2), Item("GL-1", "Glue", 3)}
    assert len(items) == 2


def test_restock_adds_to_the_quantity_and_keeps_the_rest():
    item = Item("LB-4", "Labels", 7, ("print", "office"))
    assert restock(item, 5) == Item("LB-4", "Labels", 12, ("print", "office"))
    assert restock(Item("PN-1", "Pen"), 1) == Item("PN-1", "Pen", 1)


def test_restock_returns_a_new_item_and_leaves_the_original_unchanged():
    item = Item("LB-4", "Labels", 7, ("print",))
    result = restock(item, 3)
    assert result is not item
    assert item == Item("LB-4", "Labels", 7, ("print",))


@pytest.mark.parametrize("n", [0, -1, -50])
def test_restock_by_zero_or_less_raises_value_error(n):
    with pytest.raises(ValueError):
        restock(Item("LB-4", "Labels", 7), n)


def test_low_stock_includes_items_at_the_threshold():
    empty = Item("A", "a", 0)
    at = Item("B", "b", 5)
    above = Item("C", "c", 6)
    assert low_stock([above, at, empty], 5) == [empty, at]
    assert low_stock([above, at, empty], 0) == [empty]


def test_low_stock_orders_by_quantity_then_sku():
    items = [
        Item("D-4", "Drill", 2),
        Item("B-2", "Bolt", 9),
        Item("C-3", "Clamp", 2),
        Item("A-1", "Anchor", 4),
        Item("E-5", "Epoxy", 1),
    ]
    assert [item.sku for item in low_stock(items, 10)] == ["E-5", "C-3", "D-4", "A-1", "B-2"]


def test_low_stock_does_not_change_the_input():
    items = [Item("B", "b", 2), Item("C", "c", 50), Item("A", "a", 1)]
    original = list(items)
    low_stock(items, 10)
    assert items == original


def test_low_stock_reads_a_one_shot_iterable():
    items = (Item(sku, sku, qty) for sku, qty in [("X", 3), ("Y", 1), ("Z", 30)])
    assert [item.sku for item in low_stock(items, 3)] == ["Y", "X"]


def test_low_stock_with_nothing_low_gives_an_empty_list():
    assert low_stock([], 5) == []
    assert low_stock([Item("A", "a", 6)], 5) == []
