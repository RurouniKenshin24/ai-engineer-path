import heapq
from collections import Counter


def top_k_frequent(words: list[str], k: int) -> list[str]:
    """Return the k most frequent words, most frequent first, ties in alphabetical order."""
    counts = Counter(words)
    # The k smallest (-count, word) keys: highest count first, then alphabetical.
    return heapq.nsmallest(k, counts, key=lambda word: (-counts[word], word))
