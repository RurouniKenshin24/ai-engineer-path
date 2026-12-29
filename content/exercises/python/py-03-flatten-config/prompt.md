# Flatten a nested config

A service keeps its settings in nested dicts, but the dashboard that shows them (and the tool
that compares two environments) wants one flat list of `path = value` pairs.

## Task

Write `flatten(config, sep=".")`. It returns a new dict with one entry for each value in
`config`, however deeply it is nested. The entry's key is the path to the value: the keys on the
way to it, joined with `sep`.

- Every key in the result is a string. A key that is not a string, such as `8080`, is written as
  `str(key)`.
- A non-empty dict is not a value itself: its contents are flattened. An empty nested dict is
  kept, as `{}`, at its own path.
- Everything else is a value and is left as it is. This includes lists, even lists that hold
  dicts.
- If two different entries would end up with the same key, raise `ValueError`, even if their
  values are equal. Nothing may be silently overwritten.
- `config` is not changed.
- The order of the result's keys does not matter.

## Examples

```python
flatten({"db": {"host": "db1", "pool": {"size": 5}}, "debug": False})
# {"db.host": "db1", "db.pool.size": 5, "debug": False}

flatten({"ports": {80: "http"}, "plugins": {}, "tags": ["a", "b"]}, sep="/")
# {"ports/80": "http", "plugins": {}, "tags": ["a", "b"]}

flatten({"log.level": "info", "log": {"level": "debug"}})
# raises ValueError
```

## Constraints

- `config` holds at most 10,000 values and is nested at most 100 dicts deep.
- `sep` is a non-empty string.
