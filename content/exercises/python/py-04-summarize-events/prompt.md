# Summarise JSON-lines events

A mobile app uploads its analytics in JSON Lines format: one JSON object per line, such as
`{"type": "page_view", "ts": "2026-03-02T14:05:09Z", "user": "u81"}`. Before a batch is loaded
into the warehouse, you want a short summary of what it holds and which lines are broken.

## Task

Write `summarize_events(lines)`. It returns an `EventSummary` (defined in the starter) with:

- `counts`: the number of valid events of each `type`.
- `invalid_lines`: the line numbers of the invalid lines, in increasing order.
- `first_ts` and `last_ts`: the earliest and the latest `ts` among the valid events, exactly as
  written in the input, or `None` if no valid event has one.

The rules:

- Line numbers start at 1 and count every line, blank ones included.
- A blank line (empty, or only whitespace) is skipped. It is not invalid.
- A line is invalid if it is not valid JSON; if it is valid JSON but not an object (for example
  `[1, 2]` or `"login"`); or if the object has no `"type"` key, or its `"type"` is not a string.
- Invalid lines do not count towards `counts`, `first_ts` or `last_ts`.
- `ts` is optional. When it is a string, it is a UTC time in the fixed format
  `YYYY-MM-DDTHH:MM:SSZ`. When it is missing or not a string, the event still counts but is
  left out of `first_ts` and `last_ts`.
- Events are not necessarily in time order.
- `lines` can be any iterable of strings, such as an open file, so a line may end with `\n`.
  It can be read only once.

## Examples

```python
summarize_events([
    '{"type": "login", "ts": "2026-03-02T09:00:00Z"}',
    '',
    '{"type": "page_view", "ts": "2026-03-02T08:59:30Z"}',
    '{"type": "login"',
    '{"type": "login"}',
])
# EventSummary(counts={"login": 2, "page_view": 1}, invalid_lines=[4],
#              first_ts="2026-03-02T08:59:30Z", last_ts="2026-03-02T09:00:00Z")

summarize_events(['[1, 2]', '{"ts": "2026-03-02T09:00:00Z"}', '{"type": 7}'])
# EventSummary(counts={}, invalid_lines=[1, 2, 3], first_ts=None, last_ts=None)
```

## Constraints

- At most 1,000,000 lines, each at most 10,000 characters long.
