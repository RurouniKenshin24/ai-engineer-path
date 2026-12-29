from collections.abc import Iterable, Iterator


def drop_recent_duplicates(events: Iterable[str], window: int) -> Iterator[str]:
    """Yield each event unless it appeared among the previous `window` input events."""
    raise NotImplementedError
