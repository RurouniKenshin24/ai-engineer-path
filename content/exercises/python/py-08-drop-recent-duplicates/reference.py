from collections import Counter, deque
from collections.abc import Iterable, Iterator


def drop_recent_duplicates(events: Iterable[str], window: int) -> Iterator[str]:
    """Yield each event unless it appeared among the previous `window` input events."""
    # Not a generator itself: a generator would only check window once iterated.
    if window < 0:
        raise ValueError(f"window must be 0 or more, not {window}")
    return _filtered(events, window)


def _filtered(events: Iterable[str], window: int) -> Iterator[str]:
    recent: deque[str] = deque()
    counts: Counter[str] = Counter()  # how often each event is in recent
    for event in events:
        if not counts[event]:
            yield event
        recent.append(event)
        counts[event] += 1
        if len(recent) > window:
            oldest = recent.popleft()
            counts[oldest] -= 1
            if not counts[oldest]:
                del counts[oldest]
