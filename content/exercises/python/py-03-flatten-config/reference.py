from collections.abc import Iterator


def flatten(config: dict, sep: str = ".") -> dict[str, object]:
    """Return the nested config as one dict whose keys are the paths joined with sep."""
    flat: dict[str, object] = {}
    for path, value in _leaves(config):
        key = sep.join(path)
        if key in flat:
            raise ValueError(f"two settings flatten to {key!r}")
        flat[key] = value
    return flat


def _leaves(config: dict, path: tuple[str, ...] = ()) -> Iterator[tuple[tuple[str, ...], object]]:
    """Yield (path, value) for everything that is not a non-empty dict."""
    for key, value in config.items():
        here = (*path, str(key))
        if isinstance(value, dict) and value:
            yield from _leaves(value, here)
        else:
            yield here, value
