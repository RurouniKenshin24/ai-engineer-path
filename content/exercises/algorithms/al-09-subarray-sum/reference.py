def count_subarrays(nums: list[int], k: int) -> int:
    """Return how many runs of one or more consecutive entries in nums add up to k."""
    # How many prefixes (nums[:i] for each i so far) have each total; the empty prefix is 0.
    prefix_totals = {0: 1}
    total = 0
    count = 0
    for value in nums:
        total += value
        # nums[i:j] adds up to k exactly when the prefix before it totals (this total - k).
        count += prefix_totals.get(total - k, 0)
        # Recorded after counting, so the empty run nums[j:j] is never counted.
        prefix_totals[total] = prefix_totals.get(total, 0) + 1
    return count
