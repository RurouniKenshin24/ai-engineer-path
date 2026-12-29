# Two numbers that add up to a target

Month-end reconciliation is off by a known amount, and finance suspects that two ledger
adjustments posted together explain the gap. Adjustments are whole numbers of cents, and
reversals make some of them negative. You want the positions of the pair that accounts for the
difference, so someone can look at those two entries first.

## Task

Write `pair_indices(nums, target)`. It returns a tuple `(i, j)` of two positions in `nums` with
`i < j` and `nums[i] + nums[j] == target`, or `None` if there is no such pair.

- The two positions must be different. An entry can pair with another entry of the same value,
  but never with itself.
- If several pairs add up to `target`, return the one with the smallest `j`. If several of those
  share that `j`, return the one with the smallest `i`.

## Examples

```python
pair_indices([1250, -400, 830, 2100], 430)
# (1, 2)    because -400 + 830 == 430

pair_indices([7, 1, 7, 6], 13)
# (0, 3)    7 + 6, using the first 7

pair_indices([1, 3, 3, 5], 6)
# (1, 2)    3 + 3 ends at position 2, before 1 + 5 ends at position 3

pair_indices([5], 10)
# None
```

## Constraints

- `nums` has at most 10,000 entries.
- Every entry and `target` are between -1,000,000,000 and 1,000,000,000.
