import csv
from collections import defaultdict
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation
from typing import TextIO


def iter_sales(stream: TextIO) -> Iterator[tuple[str, Decimal]]:
    """Yield (region, amount) for each valid row of the CSV stream, as each row is read."""
    rows = csv.reader(stream)
    next(rows, None)  # the header; an empty stream has none
    for row in rows:
        if len(row) != 3:
            continue
        region, amount = row[1].strip(), _parse_amount(row[2])
        if region and amount is not None:
            yield region, amount


def total_by_region(stream: TextIO) -> dict[str, Decimal]:
    """Return the exact total amount for each region in the CSV stream."""
    totals: defaultdict[str, Decimal] = defaultdict(Decimal)
    for region, amount in iter_sales(stream):
        totals[region] += amount
    return dict(totals)


def _parse_amount(text: str) -> Decimal | None:
    """The amount as a Decimal, or None if it is not a finite number."""
    try:
        amount = Decimal(text.strip())
    except InvalidOperation:
        return None
    return amount if amount.is_finite() else None
