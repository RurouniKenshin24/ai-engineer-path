def search_rotated(nums: list[int], target: int) -> int:
    """Return the position of target in nums, a rotated sorted list of different ints, or -1."""
    low, high = 0, len(nums) - 1
    while low <= high:
        mid = (low + high) // 2
        middle = nums[mid]
        if middle == target:
            return mid
        # At least one of the halves low..mid and mid..high is in sorted order. If target's
        # value falls inside that half's range, it can only be there; otherwise it's in the other.
        if nums[low] <= middle:
            if nums[low] <= target < middle:
                high = mid - 1
            else:
                low = mid + 1
        elif middle < target <= nums[high]:
            low = mid + 1
        else:
            high = mid - 1
    return -1
