from collections.abc import Callable, Iterator


class PaginationError(Exception):
    """The server's pages do not come to an end."""


def iter_items(get_page: Callable[[str | None], dict], *, max_pages: int = 1000) -> Iterator[dict]:
    """Yield the items of every page, requesting each page only when it is needed."""
    raise NotImplementedError


def fetch_all(get_page: Callable[[str | None], dict], *, max_pages: int = 1000) -> list[dict]:
    """Return the items of every page as one list."""
    raise NotImplementedError
