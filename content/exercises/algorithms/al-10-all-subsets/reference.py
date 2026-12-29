def all_subsets(items: list[int]) -> list[list[int]]:
    """Return every subset of items as a list in items' order; the subsets come in any order."""
    subsets: list[list[int]] = []
    chosen: list[int] = []

    def extend_from(start: int) -> None:
        # chosen is a subset in its own right. Then try each later item as its next one, so
        # every subset is built in items' order and is reached exactly once.
        subsets.append(chosen.copy())
        for index in range(start, len(items)):
            chosen.append(items[index])
            extend_from(index + 1)
            chosen.pop()

    extend_from(0)
    return subsets
