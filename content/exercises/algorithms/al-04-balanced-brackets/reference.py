OPENER_TO_CLOSER = {"(": ")", "[": "]", "{": "}"}
CLOSERS = frozenset(OPENER_TO_CLOSER.values())


def is_balanced(text: str) -> bool:
    """Return True if the brackets ()[]{} in text are balanced, ignoring every other character."""
    # For each bracket still open, the closer it needs; the most recent one is last.
    expected_closers: list[str] = []
    for char in text:
        if char in OPENER_TO_CLOSER:
            expected_closers.append(OPENER_TO_CLOSER[char])
        elif char in CLOSERS and (not expected_closers or expected_closers.pop() != char):
            return False
    return not expected_closers
