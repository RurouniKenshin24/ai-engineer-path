# Count subarrays that sum to k

A bookkeeper is chasing a bank deposit whose amount doesn't match any single day in a shop's
records. The shop logs one net cash figure per day: takings minus refunds and payouts, so some
days are negative. The deposit could cover any run of consecutive days, and before checking the
runs one by one, the bookkeeper wants to know how many of them add up to the amount.

## Task

Write `count_subarrays(nums, k)`. It returns how many runs of consecutive entries in `nums` add
up to exactly `k`.

- A run is one or more entries next to each other: `nums[i:j]` for some `i < j`. Runs at
  different positions count separately, even when they hold the same values.
- Entries can be negative or zero, and so can `k`.
- Do not modify `nums`: the shop's report shows the same list afterwards.

## Examples

```python
count_subarrays([30, -10, 20, 10], 20)
# 3    [30, -10], [20] and [-10, 20, 10]

count_subarrays([0, 0], 0)
# 3    each [0] on its own, and [0, 0]

count_subarrays([5, 5], 3)
# 0
```

## Constraints

- `nums` has at most 10,000 entries.
- Every entry and `k` are between -1,000,000 and 1,000,000.
