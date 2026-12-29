def count_islands(grid: list[list[str]]) -> int:
    """Return the number of islands: groups of "1" cells joined up, down, left or right."""
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    seen = [[False] * cols for _ in range(rows)]
    islands = 0
    for start_row in range(rows):
        for start_col in range(cols):
            if grid[start_row][start_col] != "1" or seen[start_row][start_col]:
                continue
            islands += 1
            # An explicit stack instead of recursion: one island can hold 10,000 cells.
            seen[start_row][start_col] = True
            to_visit = [(start_row, start_col)]
            while to_visit:
                row, col = to_visit.pop()
                for r, c in ((row - 1, col), (row + 1, col), (row, col - 1), (row, col + 1)):
                    if 0 <= r < rows and 0 <= c < cols and grid[r][c] == "1" and not seen[r][c]:
                        seen[r][c] = True
                        to_visit.append((r, c))
    return islands
