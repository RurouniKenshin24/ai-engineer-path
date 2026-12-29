def merge_bookings(bookings: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Return the bookings merged into separate busy blocks, sorted by start time."""
    blocks: list[tuple[int, int]] = []
    for start, end in sorted(bookings):  # sorted() makes a new list: bookings stays as it is
        if blocks and start <= blocks[-1][1]:
            # Overlaps or touches the last block: extend it, unless this booking sits inside.
            blocks[-1] = (blocks[-1][0], max(blocks[-1][1], end))
        else:
            blocks.append((start, end))
    return blocks
