def hit_rate(hits: int, misses: int) -> float:
    """Return the share of lookups the cache answered, or 0.0 when there were none."""
    total = hits + misses
    return hits / total if total else 0.0
