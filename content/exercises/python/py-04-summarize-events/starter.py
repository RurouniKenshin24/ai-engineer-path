from collections.abc import Iterable
from dataclasses import dataclass


@dataclass
class EventSummary:
    counts: dict[str, int]  # valid events per type
    invalid_lines: list[int]  # 1-based, in increasing order
    first_ts: str | None  # earliest ts among valid events
    last_ts: str | None  # latest ts among valid events


def summarize_events(lines: Iterable[str]) -> EventSummary:
    """Summarise JSON-lines analytics events: counts per type, invalid lines, time range."""
    raise NotImplementedError
