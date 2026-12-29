class ConfigError(Exception):
    """The config cannot be used."""


class MissingKeysError(ConfigError):
    """Required keys are absent."""

    keys: list[str]  # every missing key, sorted


class InvalidValueError(ConfigError):
    """A required key has a value of the wrong type."""

    key: str  # the key with the wrong value


def load_config(text: str, required: dict[str, type]) -> dict:
    """Parse the JSON config and check that the required keys are there with the right types."""
    raise NotImplementedError
