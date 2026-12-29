# Parse access-log lines

Your API gateway writes one access-log line per request. To build a latency dashboard you need
each line as structured data instead of text:

```text
203.0.113.9 - - [10/Oct/2026:13:55:36 +0000] "GET /api/items?id=3 HTTP/1.1" 200 2326 0.043
```

## Task

Write `parse_line(line)`. It returns a `LogEntry` (defined in the starter) for a well-formed
line, or `None` for a malformed one.

A well-formed line has these parts, separated by single spaces:

1. The client address, which becomes `ip`: IPv4 such as `203.0.113.9` or IPv6 such as
   `2001:db8::17`. It contains no spaces and is kept as written; the address itself is not
   validated.
2. Two fields that are not used. They contain no spaces and are usually `-`.
3. The time in square brackets, as `[DD/Mon/YYYY:HH:MM:SS ±HHMM]`: a two-digit day, an English
   three-letter month such as `Oct`, a four-digit year, a 24-hour time and the offset from UTC.
   `ts` is a timezone-aware `datetime` with that same offset.
4. The request in double quotes: the method (uppercase letters), the target and the protocol,
   separated by single spaces, such as `"GET /api/items?id=3 HTTP/1.1"`. `method` is the method.
   `path` is the target without its query string: everything from the first `?` on is dropped.
5. `status`: a three-digit status code.
6. `size`: the response size in bytes, as digits, or `-` when no body was sent, which counts as
   `0`.
7. `duration_s`: how long the request took in seconds, as digits with an optional decimal part,
   such as `0.043` or `2`.

Whitespace at the start or end of the line, such as a trailing newline, is ignored.

A line is malformed if any part is missing, extra, or not in the form above. That includes a
request that is just `"-"` and a time that does not exist, such as `31/Feb/2026`.

## Examples

```python
parse_line('203.0.113.9 - - [10/Oct/2026:13:55:36 +0000] "GET /api/items?id=3 HTTP/1.1" 200 2326 0.043')
# LogEntry(ip='203.0.113.9', ts=datetime(2026, 10, 10, 13, 55, 36, tzinfo=UTC),
#          method='GET', path='/api/items', status=200, size=2326, duration_s=0.043)

parse_line('2001:db8::17 - - [03/Feb/2026:07:01:02 -0500] "DELETE /api/carts/88 HTTP/2.0" 204 - 0.120')
# LogEntry(ip='2001:db8::17', ts=datetime(2026, 2, 3, 7, 1, 2, tzinfo=timezone(timedelta(hours=-5))),
#          method='DELETE', path='/api/carts/88', status=204, size=0, duration_s=0.12)

parse_line('203.0.113.9 - - [10/Oct/2026:13:55:40 +0000] "-" 400 0 0.001')
# None
```

## Constraints

- A line is at most 8,000 characters long.
