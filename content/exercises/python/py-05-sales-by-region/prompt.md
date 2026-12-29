# Total sales from a CSV stream

Every night the shop's order system exports the day's orders as CSV. Finance wants the total
per region. On busy days the export runs to millions of rows, so the code must be able to work
through it as it is read instead of loading it all first.

## Task

Write two functions that take a text stream, such as an open file:

- `iter_sales(stream)` yields a `(region, amount)` tuple for each valid row, in file order, with
  `amount` as a `Decimal`. It is lazy: each sale is yielded as soon as its row has been read,
  without reading the rest of the stream first.
- `total_by_region(stream)` returns a dict that maps each region to the sum of its amounts, as
  a `Decimal`.

The stream is CSV text:

- The first row is the header `order_id,region,amount`, and the columns are always in that
  order. An empty stream has no header and no rows.
- `order_id` is not used.
- Fields use standard CSV quoting: a region that contains a comma is wrapped in double quotes,
  like `"Asia, Pacific"`. There are no spaces outside the quotes of a quoted field.
- Spaces around a field are ignored: ` EU ` is the region `EU`, and ` 2.50 ` is `2.50`.
- Skip a row if it does not have exactly three fields, if its region is empty, or if its amount
  is not a finite decimal number (for example an empty field, `twelve`, `1.2.3` or `NaN`).
- Amounts can be negative (refunds). Totals must be exact: `0.1` plus `0.2` is `0.3`.

## Examples

```python
import io
from decimal import Decimal

export = (
    "order_id,region,amount\n"
    "1001,EU,19.99\n"
    "1002, US ,5.00\n"
    "1003,EU,abc\n"
    "1004,EU,-4.99\n"
)

list(iter_sales(io.StringIO(export)))
# [("EU", Decimal("19.99")), ("US", Decimal("5.00")), ("EU", Decimal("-4.99"))]

total_by_region(io.StringIO(export))
# {"EU": Decimal("15.00"), "US": Decimal("5.00")}

total_by_region(io.StringIO('order_id,region,amount\n7,"Asia, Pacific",0.1\n8,"Asia, Pacific",0.2\n'))
# {"Asia, Pacific": Decimal("0.3")}
```

## Constraints

- The stream can hold millions of rows.
- No amount in the export has more than 10 digits before the decimal point or more than 2
  after it.
