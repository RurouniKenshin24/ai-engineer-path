import json


class ConfigError(Exception):
    """The config cannot be used."""


class MissingKeysError(ConfigError):
    """Required keys are absent."""

    keys: list[str]  # every missing key, sorted

    def __init__(self, keys: list[str]) -> None:
        super().__init__(f"missing config keys: {', '.join(keys)}")
        self.keys = keys


class InvalidValueError(ConfigError):
    """A required key has a value of the wrong type."""

    key: str  # the key with the wrong value

    def __init__(self, key: str, expected: type, value: object) -> None:
        super().__init__(f"config key {key!r} must be {expected.__name__}, not {value!r}")
        self.key = key


def load_config(text: str, required: dict[str, type]) -> dict:
    """Parse the JSON config and check that the required keys are there with the right types."""
    try:
        config = json.loads(text)
    except json.JSONDecodeError as error:
        raise ConfigError(f"the config is not valid JSON: {error}") from error
    if not isinstance(config, dict):
        raise ConfigError("the config must be a JSON object")

    missing = sorted(required.keys() - config.keys())
    if missing:
        raise MissingKeysError(missing)

    for key, expected in required.items():
        value = config[key]
        # bool is a subclass of int, so isinstance alone would accept true as a number.
        if not isinstance(value, expected) or (expected is int and isinstance(value, bool)):
            raise InvalidValueError(key, expected, value)
    return config
