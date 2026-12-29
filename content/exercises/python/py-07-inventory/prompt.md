# Inventory with dataclasses

A small warehouse tracks its stock in Python. Items used to be plain dicts that any part of the
code could change, and counts drifted. Now an item is an immutable record: a change in stock
makes a new one.

The starter defines `Item`, a frozen dataclass with a `sku`, a `name`, a quantity `qty` and a
tuple of `tags`.

## Task

Write two functions:

- `restock(item, n)` returns an item like `item` with `n` more in stock. Everything else is the
  same, and `item` itself is not changed. If `n` is zero or negative, raise `ValueError`.
- `low_stock(items, threshold)` returns a list of the items whose `qty` is `threshold` or less,
  ordered by `qty`, lowest first. Items with the same `qty` are ordered by `sku`. `items` can be
  any iterable and is not changed.

## Examples

```python
tape = Item("TP-1", "Packing tape", qty=3, tags=("supplies",))

restock(tape, 10)
# Item(sku="TP-1", name="Packing tape", qty=13, tags=("supplies",))

box = Item("BX-9", "Small box", qty=3)
bag = Item("BG-2", "Mailer bag", qty=40)

low_stock([tape, bag, box], 3)
# [box, tape]

low_stock([bag], 5)
# []
```

## Constraints

- At most 100,000 items.
- `qty` and `threshold` are 0 or more.
