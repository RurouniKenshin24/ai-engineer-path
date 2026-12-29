import io
import time
from collections.abc import Iterator
from decimal import Decimal

from solution import iter_sales, total_by_region

HEADER = "order_id,region,amount\n"


def csv_stream(*rows: str) -> io.StringIO:
    return io.StringIO(HEADER + "".join(f"{row}\n" for row in rows))


class LinesOnDemand(io.RawIOBase):
    """Raw bytes made from a generator of lines only as they are read; counts the lines made."""

    def __init__(self, lines: Iterator[str]) -> None:
        super().__init__()
        self._lines = lines
        self._pending = b""
        self.lines_made = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: memoryview) -> int:
        while len(self._pending) < len(buffer):
            line = next(self._lines, None)
            if line is None:
                break
            self.lines_made += 1
            self._pending += line.encode()
        size = min(len(buffer), len(self._pending))
        buffer[:size] = self._pending[:size]
        self._pending = self._pending[size:]
        return size


def million_rows() -> Iterator[str]:
    yield HEADER
    for order_id in range(1_000_000):
        yield f"{order_id},EU,{order_id % 500}.99\n"


def test_yields_region_and_decimal_amount_for_each_row():
    stream = csv_stream("1001,EU,19.99", "1002,US,5.00", "1003,APAC,-4.50")
    sales = list(iter_sales(stream))
    assert sales == [("EU", Decimal("19.99")), ("US", Decimal("5.00")), ("APAC", Decimal("-4.50"))]
    assert all(isinstance(amount, Decimal) for _, amount in sales)


def test_header_only_gives_nothing():
    assert list(iter_sales(io.StringIO(HEADER))) == []
    assert total_by_region(io.StringIO(HEADER)) == {}


def test_empty_stream_gives_nothing():
    assert list(iter_sales(io.StringIO(""))) == []
    assert total_by_region(io.StringIO("")) == {}


def test_rows_with_a_bad_amount_are_skipped():
    stream = csv_stream(
        "1,EU,", "2,EU,twelve", "3,EU,1.2.3", "4,EU,NaN", "5,EU,Infinity", "6,EU,$5", "7,EU,7.25"
    )
    assert list(iter_sales(stream)) == [("EU", Decimal("7.25"))]


def test_rows_with_missing_fields_or_region_are_skipped():
    stream = csv_stream("1,EU", "2,EU,3.00,gift", "3,,4.00", "4,   ,5.00", "", "5,US,6.00")
    assert list(iter_sales(stream)) == [("US", Decimal("6.00"))]


def test_whitespace_around_fields_is_ignored():
    stream = csv_stream("1, EU ,10.00", "2,EU, 2.50 ", " 3 ,  US,1")
    assert total_by_region(stream) == {"EU": Decimal("12.50"), "US": Decimal(1)}


def test_quoted_region_may_contain_a_comma():
    stream = csv_stream('1,"Asia, Pacific",8.00', "2,EU,1.00")
    assert list(iter_sales(stream)) == [("Asia, Pacific", Decimal("8.00")), ("EU", Decimal("1.00"))]


def test_totals_are_exact_decimals():
    stream = csv_stream("1,EU,0.1", "2,EU,0.2", "3,US,0.10", "4,US,0.20", "5,US,-0.30")
    totals = total_by_region(stream)
    assert totals == {"EU": Decimal("0.3"), "US": Decimal(0)}
    assert all(isinstance(total, Decimal) for total in totals.values())


def test_first_sale_comes_back_without_reading_the_whole_stream():
    source = LinesOnDemand(million_rows())  # 1M rows, made only as they are read
    stream = io.TextIOWrapper(io.BufferedReader(source), encoding="utf-8", newline="")
    started = time.perf_counter()
    first = next(iter(iter_sales(stream)), None)
    elapsed = time.perf_counter() - started
    assert source.lines_made < 100_000, (
        f"iter_sales read {source.lines_made:,} lines before yielding the first sale"
    )
    assert elapsed < 0.5, f"the first sale took {elapsed:.2f}s to come back"
    assert first == ("EU", Decimal("0.99"))
