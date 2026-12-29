# Count islands in a grid

A survey drone maps a stretch of coastline as a grid of square cells, each marked as land or
water. Before booking boats, the field team wants to know how many separate islands the map
shows.

## Task

Write `count_islands(grid)`. `grid` is a list of rows, and each row is a list of cells: the
string `"1"` for land or `"0"` for water. Return the number of islands.

- Two land cells are connected when they are next to each other in the same row or the same
  column: up, down, left or right. Cells that touch only at a corner are not connected.
- An island is all the land cells you can reach from one land cell by stepping between
  connected land cells.
- Everything outside the grid is water: the grid does not wrap around at its edges.
- An empty grid, or a grid whose rows are empty, has no islands.
- Do not modify `grid`. The survey software keeps using it after your function returns.

## Examples

```python
count_islands([
    ["1", "1", "0", "0"],
    ["0", "1", "0", "1"],
    ["1", "0", "0", "1"],
])
# 3    the land cell in the bottom-left corner touches the first island only at a corner

count_islands([["1", "0", "1"]])
# 2

count_islands([])
# 0
```

## Constraints

- `grid` has at most 100 rows and 100 columns, and all its rows have the same length.
