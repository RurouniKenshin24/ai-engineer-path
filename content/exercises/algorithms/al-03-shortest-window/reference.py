from collections import Counter


def shortest_window(text: str, required: str) -> str:
    """Return the shortest, then leftmost, substring of text holding every character of required."""
    if not required:
        return ""
    # How many more of each character the window needs; below zero means it has spares.
    still_needed = Counter(required)
    missing = len(required)  # characters the window still lacks, counting repeats
    best_start, best_end = 0, 0  # an empty best means no window found yet
    left = 0
    for right, char in enumerate(text):
        if still_needed[char] > 0:
            missing -= 1
        still_needed[char] -= 1
        if missing:
            continue
        # text[left : right + 1] has everything: drop the spare characters on its left.
        while still_needed[text[left]] < 0:
            still_needed[text[left]] += 1
            left += 1
        # Only a strictly shorter window replaces the best, so a tie keeps the leftmost.
        if best_end == 0 or right + 1 - left < best_end - best_start:
            best_start, best_end = left, right + 1
        # Give up the window's first character, which it needs, and look for the next window.
        still_needed[text[left]] += 1
        missing += 1
        left += 1
    return text[best_start:best_end]
