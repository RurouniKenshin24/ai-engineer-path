from datetime import UTC, datetime, timedelta

import pytest
from solution import LogEntry, parse_line

LINE = '203.0.113.9 - - [10/Oct/2026:13:55:36 +0000] "GET /api/items HTTP/1.1" 200 2326 0.043'


def test_parses_a_well_formed_line():
    assert parse_line(LINE) == LogEntry(
        ip="203.0.113.9",
        ts=datetime(2026, 10, 10, 13, 55, 36, tzinfo=UTC),
        method="GET",
        path="/api/items",
        status=200,
        size=2326,
        duration_s=0.043,
    )


def test_query_string_is_dropped_from_the_path():
    line = LINE.replace("/api/items", "/api/items?id=3&sort=desc")
    entry = parse_line(line)
    assert entry is not None
    assert entry.path == "/api/items"


def test_dash_size_counts_as_zero():
    line = '198.51.100.4 - - [10/Oct/2026:13:55:37 +0000] "DELETE /api/carts/88 HTTP/2.0" 204 - 2'
    entry = parse_line(line)
    assert entry is not None
    assert (entry.method, entry.status, entry.size, entry.duration_s) == ("DELETE", 204, 0, 2.0)


def test_timestamp_is_timezone_aware_with_the_logged_offset():
    line = LINE.replace("10/Oct/2026:13:55:36 +0000", "03/Feb/2026:07:01:02 -0500")
    entry = parse_line(line)
    assert entry is not None
    assert entry.ts.utcoffset() == timedelta(hours=-5)
    assert entry.ts == datetime(2026, 2, 3, 12, 1, 2, tzinfo=UTC)


@pytest.mark.parametrize("ip", ["2001:db8:85a3::8a2e:370:7334", "::1"])
def test_ipv6_client_address(ip):
    entry = parse_line(LINE.replace("203.0.113.9", ip))
    assert entry is not None
    assert entry.ip == ip


def test_trailing_newline_is_ignored():
    assert parse_line(LINE + "\n") is not None
    assert parse_line(LINE + "\n") == parse_line(LINE)


MALFORMED = {
    "empty": "",
    "not-a-log-line": "connection reset by peer",
    "missing-duration": LINE.removesuffix(" 0.043"),
    "extra-field": LINE + ' "curl/8.5.0"',
    "dash-request": LINE.replace('"GET /api/items HTTP/1.1"', '"-"'),
    "non-numeric-status": LINE.replace(" 200 ", " OK "),
    "non-numeric-size": LINE.replace(" 2326 ", " big "),
    "no-brackets": LINE.replace("[", "").replace("]", ""),
    "missing-offset": LINE.replace(" +0000]", "]"),
    "impossible-date": LINE.replace("10/Oct", "31/Feb"),
    "unknown-month": LINE.replace("Oct", "Okt"),
}


@pytest.mark.parametrize("line", MALFORMED.values(), ids=MALFORMED.keys())
def test_malformed_line_returns_none(line):
    assert parse_line(line) is None
