from collections.abc import Iterator
from decimal import Decimal
from typing import TextIO


def iter_sales(stream: TextIO) -> Iterator[tuple[str, Decimal]]:
    """Yield (region, amount) for each valid row of the CSV stream, as each row is read."""
    raise NotImplementedError


def total_by_region(stream: TextIO) -> dict[str, Decimal]:
    """Return the exact total amount for each region in the CSV stream."""
    raise NotImplementedError
