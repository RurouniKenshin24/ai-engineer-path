# All subsets

Before a release, the QA team runs the smoke tests once for every combination of the optional
feature flags, from all of them off to all of them on. Each flag has a numeric id, and the test
runner needs the combinations as lists of the ids to switch on.

## Task

Write `all_subsets(items)`. It returns every subset of `items`, each as a list.

- The integers in `items` are all different. Every subset appears exactly once, including the
  empty subset and the whole of `items`.
- Inside each subset, the items keep the order they have in `items`: from `[3, 1]` you get
  `[3, 1]`, never `[1, 3]`.
- The subsets themselves can come in any order.
- Do not modify `items`: the test runner uses it again for its report.

## Examples

```python
all_subsets([4, 9])
# [[], [4], [9], [4, 9]]    the subsets may come in another order

all_subsets([7, 2, 5])
# [[], [7], [2], [5], [7, 2], [7, 5], [2, 5], [7, 2, 5]]    again in any order

all_subsets([])
# [[]]    one subset: the empty one
```

## Constraints

- `items` has at most 12 entries.
