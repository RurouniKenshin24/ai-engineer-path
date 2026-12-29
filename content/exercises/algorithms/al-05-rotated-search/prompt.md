# Search a rotated sorted list

A data logger keeps the ids of its latest readings in a ring buffer: a fixed row of slots that it
fills in order, going back to the first slot after the last one and overwriting the oldest
reading. Ids only go up, so a dump of the slots is in sorted order except that it starts partway
through, wherever the oldest reading sits. Support looks readings up by id, and needs the slot
that holds one.

## Task

Write `search_rotated(nums, target)`. `nums` is a list of different integers that was sorted in
increasing order and then rotated: some of its first items, possibly none, were moved to the
end, keeping their order. Return the position of `target` in `nums`, or `-1` if it isn't there.

- `nums` may be empty, and it may not be rotated at all.
- Reading a slot from the logger is slow, so the search may read only a few of them: at most
  `3 * log2(n) + 10` different positions of a list of `n` items, which is 69 for a million.
  Reading a position again is free, and a slice reads every position in it.
- Anything that goes through the whole list, such as a loop over `nums`, `in`, `index()` or
  `count()`, fails the test that counts reads.

## Examples

```python
search_rotated([907, 911, 920, 801, 845, 860], 845)
# 4

search_rotated([907, 911, 920, 801, 845, 860], 850)
# -1

search_rotated([12, 30, 41], 12)
# 0    this list isn't rotated
```

## Constraints

- `nums` has at most 1,000,000 items.
