# Shortest window containing all required letters

A sign shop prints letters on long paper strips, and customers cut out the ones they need.
Leftover strips pile up, so for each new sign the shop looks for the shortest stretch of an old
strip that holds every letter the sign needs, and cuts out only that. A sign reading `TOOT` needs
two `T`s and two `O`s from the same stretch, in any order.

## Task

Write `shortest_window(text, required)`. It returns the shortest substring of `text` that
contains every character of `required`, at least as many times as `required` does.

- Characters match exactly: `"a"` and `"A"` are different, and a space or a digit counts like
  any other character.
- The characters can be in any order, and the substring may hold other characters as well.
- If several substrings are equally short, return the one that starts first.
- Return `""` if no substring holds all of `required`, or if `required` is empty.

## Examples

```python
shortest_window("XTOQOTPTO", "TOOT")
# "TOQOT"    two Ts and two Os

shortest_window("ZYXWXYZ", "XY")
# "YX"    "XY" is just as short, but "YX" starts first

shortest_window("SALE", "SALES")
# ""    the strip has only one S
```

## Constraints

- `text` has at most 12,000 characters.
- `required` has at most 50 characters.
