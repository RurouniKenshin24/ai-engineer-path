# Config loader with clear errors

A deploy keeps failing with a bare `KeyError: 'port'` five minutes after start-up. You have been
asked to check the config as soon as it is loaded, and to say exactly what is wrong with it.

## Task

Write `load_config(text, required)`. `text` is the JSON text of the config file, and `required`
maps each key the service needs to the type its value must have, such as
`{"host": str, "port": int}`. If the config is good, return it as a dict, with all its keys,
including ones that `required` does not mention.

Otherwise raise one of the exceptions defined in the starter:

- `ConfigError` if `text` is not valid JSON. The `json.JSONDecodeError` must be its direct cause
  (`__cause__`).
- `ConfigError` if the JSON is valid but its top level is not an object.
- `MissingKeysError` if any required key is absent. Its `keys` attribute lists **all** the
  missing keys, sorted.
- `InvalidValueError` if a required key has a value of the wrong type. Its `key` attribute names
  that key. If several values are wrong, name the one that comes first in `required`.

Missing keys are reported before wrong types. A value has the right type if it is an instance of
the required type, with one exception: `true` and `false` are not accepted where an `int` is
required. A `null` value is present, not missing. An integer such as `5` is not accepted where a
`float` is required.

## Examples

```python
load_config('{"host": "db1", "port": 5432, "note": "eu"}', {"host": str, "port": int})
# {"host": "db1", "port": 5432, "note": "eu"}

load_config('{"host": "db1"}', {"port": int, "host": str, "name": str})
# raises MissingKeysError, with keys == ["name", "port"]

load_config('{"host": "db1", "port": true}', {"host": str, "port": int})
# raises InvalidValueError, with key == "port"
```

## Constraints

- `text` is at most 100,000 characters long.
- The types in `required` are `str`, `int`, `float`, `bool`, `list` or `dict`.
