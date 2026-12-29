# Merge overlapping bookings

A meeting-room tool stores each booking exactly as it was made, so a room's bookings can overlap
and arrive in any order. The room's calendar view should show solid busy blocks instead: one
block for each stretch of time when the room is taken, however many bookings make it up.

## Task

Write `merge_bookings(bookings)`. Each booking is a tuple `(start, end)` of whole minutes, with
`start < end`. Return the busy blocks as a list of `(start, end)` tuples.

- Bookings that overlap belong to the same block, and so do bookings that touch, where one
  ends at the minute the next one starts: `(540, 600)` and `(600, 660)` make the block
  `(540, 660)`. A booking that lies inside another one adds nothing to its block.
- Each block runs from the earliest start to the latest end of the bookings in it. Blocks in
  the result neither overlap nor touch.
- The result is sorted by start time.
- Do not modify `bookings`: the booking tool shows that list as well, in its original order.

## Examples

```python
merge_bookings([(570, 630), (540, 600), (720, 780)])
# [(540, 630), (720, 780)]

merge_bookings([(600, 660), (540, 600), (480, 1020), (1080, 1140)])
# [(480, 1020), (1080, 1140)]    the first three bookings make one block

merge_bookings([])
# []
```

## Constraints

- `bookings` has at most 15,000 entries.
- `0 <= start < end <= 1,000,000` for every booking.
