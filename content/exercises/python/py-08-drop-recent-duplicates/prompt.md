# Drop recently repeated events

A monitoring agent sends the same alert over and over while a problem lasts, and the on-call
channel fills up. You are writing a filter that sits on the live event feed and drops an event
that was seen a moment ago. The feed never ends.

## Task

Write `drop_recent_duplicates(events, window)`. It returns an iterator over the events to keep,
in the order they arrive. An event is kept unless an equal event is among the `window` **input**
events just before it.

- The window counts events that came in, whether they were kept or dropped. An event that keeps
  repeating stays dropped.
- A `window` of 0 keeps everything.
- If `window` is negative, raise `ValueError` as soon as the function is called, before anything
  is iterated.
- The function is lazy. Calling it reads nothing, and each kept event is handed out as soon as
  it has been read, without reading further ahead.
- `events` can be any iterable, including one that can be read only once or one that never ends.

## Examples

```python
list(drop_recent_duplicates(["cpu", "disk", "cpu", "net", "disk", "cpu"], 2))
# ["cpu", "disk", "net", "disk", "cpu"]

list(drop_recent_duplicates(["up", "up", "up", "up"], 1))
# ["up"]

list(drop_recent_duplicates(["up", "up"], 0))
# ["up", "up"]
```

## Constraints

- The feed can be endless.
- `window` is at most 1,000.
