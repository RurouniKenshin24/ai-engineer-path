from collections.abc import Iterable
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Item:
    sku: str
    name: str
    qty: int = 0
    tags: tuple[str, ...] = ()


def restock(item: Item, n: int) -> Item:
    """Return a copy of the item with n more in stock. n must be positive."""
    if n <= 0:
        raise ValueError(f"restock needs a positive number, not {n}")
    return replace(item, qty=item.qty + n)


def low_stock(items: Iterable[Item], threshold: int) -> list[Item]:
    """Return the items with qty at or below threshold, ordered by qty and then sku."""
    low = (item for item in items if item.qty <= threshold)
    return sorted(low, key=lambda item: (item.qty, item.sku))
