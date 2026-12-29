from collections.abc import Callable, Iterator


class PaginationError(Exception):
    """The server's pages do not come to an end."""


def iter_items(get_page: Callable[[str | None], dict], *, max_pages: int = 1000) -> Iterator[dict]:
    """Yield the items of every page, requesting each page only when it is needed."""
    cursor: str | None = None
    seen: set[str] = set()
    for _ in range(max_pages):
        page = get_page(cursor)
        yield from page["items"]
        cursor = page["next"]
        if cursor is None:
            return
        if cursor in seen:
            raise PaginationError(f"the server repeated the cursor {cursor!r}")
        seen.add(cursor)
    raise PaginationError(f"there are more than {max_pages} pages")


def fetch_all(get_page: Callable[[str | None], dict], *, max_pages: int = 1000) -> list[dict]:
    """Return the items of every page as one list."""
    return list(iter_items(get_page, max_pages=max_pages))
