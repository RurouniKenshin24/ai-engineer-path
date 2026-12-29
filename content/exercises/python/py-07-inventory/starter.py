from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Item:
    sku: str
    name: str
    qty: int = 0
    tags: tuple[str, ...] = ()


def restock(item: Item, n: int) -> Item:
    """Return a copy of the item with n more in stock. n must be positive."""
    raise NotImplementedError


def low_stock(items: Iterable[Item], threshold: int) -> list[Item]:
    """Return the items with qty at or below threshold, ordered by qty and then sku."""
    raise NotImplementedError
