def pair_indices(nums: list[int], target: int) -> tuple[int, int] | None:
    """Return (i, j) with i < j and nums[i] + nums[j] == target, or None if no pair exists."""
    first_position: dict[int, int] = {}
    for j, value in enumerate(nums):
        # Only entries before j are in the dict, so j can never pair with itself.
        i = first_position.get(target - value)
        if i is not None:
            return i, j
        # Keep the earliest position of each value: it gives the smallest i.
        first_position.setdefault(value, j)
    return None
