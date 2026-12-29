import json
from collections import Counter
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
    counts: Counter[str] = Counter()
    invalid_lines: list[int] = []
    first_ts: str | None = None
    last_ts: str | None = None

    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            invalid_lines.append(number)
            continue
        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
            invalid_lines.append(number)
            continue

        counts[event["type"]] += 1
        ts = event.get("ts")
        if isinstance(ts, str):
            # The fixed-width UTC format sorts the same way as the times it stands for.
            first_ts = ts if first_ts is None else min(first_ts, ts)
            last_ts = ts if last_ts is None else max(last_ts, ts)

    return EventSummary(dict(counts), invalid_lines, first_ts, last_ts)
