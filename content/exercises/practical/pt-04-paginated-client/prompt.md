# Fetch every page

The billing service you are integrating with never returns all invoices at once. Each response is
one page: some items, plus a cursor that you send back to get the following page. You have
already seen it misbehave in staging, once handing out the same cursor over and over, so your
client must not loop forever on a broken server.

A function `get_page(cursor)` does the request. It returns a page:

```python
{"items": [{"id": 1}, {"id": 2}], "next": "p2"}
```

`items` is a list of dicts and may be empty. `next` is the cursor of the following page, a
string, or `None` on the last page.

## Task

Write two functions.

`iter_items(get_page, *, max_pages=1000)` yields every item of every page, in order.

- The first page is `get_page(None)`. Every later page is `get_page(cursor)`, where `cursor` is
  the `next` value of the page before it.
- Only `None` means there are no more pages. An empty `items` list does not, and neither does a
  cursor that is an empty string.
- Request a page only when the caller asks for an item that needs it: after the first item,
  `get_page` has been called once.
- If a page's `next` is a cursor that has been used already, raise `PaginationError` instead of
  requesting it again.
- Call `get_page` at most `max_pages` times. If the page from the last allowed call still has a
  `next` cursor, raise `PaginationError`.

`fetch_all(get_page, *, max_pages=1000)` returns the same items as a list, and raises the same
errors.

## Examples

```python
pages = {
    None: {"items": [{"id": 1}, {"id": 2}], "next": "p2"},
    "p2": {"items": [], "next": "p3"},
    "p3": {"items": [{"id": 3}], "next": None},
}
fetch_all(pages.__getitem__)
# [{"id": 1}, {"id": 2}, {"id": 3}]
```

```python
stuck = {
    None: {"items": [{"id": 1}], "next": "p2"},
    "p2": {"items": [{"id": 2}], "next": "p2"},
}
fetch_all(stuck.__getitem__)
# raises PaginationError after two calls to get_page
```

```python
first = next(iter_items(pages.__getitem__))
# {"id": 1}, and only the first page has been requested
```

## Constraints

- `max_pages` is from 1 to 10,000.
- A page has at most 1,000 items.
