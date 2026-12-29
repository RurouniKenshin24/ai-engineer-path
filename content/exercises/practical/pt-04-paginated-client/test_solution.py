import pytest
from solution import PaginationError, fetch_all, iter_items


class Server:
    """A fake get_page that serves fixed pages and records the cursors it is asked for."""

    def __init__(self, pages: dict[str | None, tuple[list[int], str | None]]) -> None:
        self.pages = pages
        self.cursors: list[str | None] = []

    def __call__(self, cursor: str | None) -> dict:
        self.cursors.append(cursor)
        assert len(self.cursors) <= 50, "get_page was called over and over"
        ids, following = self.pages[cursor]
        return {"items": [{"id": i} for i in ids], "next": following}


class Endless:
    """A fake get_page whose every page has one item and a new cursor."""

    def __init__(self, last: int | None = None) -> None:
        self.last = last  # the number of the final page, or None for no final page
        self.calls = 0

    def __call__(self, cursor: str | None) -> dict:
        self.calls += 1
        assert self.calls <= 1500, "get_page was called over and over"
        number = 1 if cursor is None else int(cursor)
        following = None if number == self.last else str(number + 1)
        return {"items": [{"id": number}], "next": following}


def ids(items) -> list[int]:
    return [item["id"] for item in items]


def test_single_page():
    server = Server({None: ([4, 5, 6], None)})
    assert ids(fetch_all(server)) == [4, 5, 6]
    assert server.cursors == [None]
    assert ids(iter_items(Server({None: ([], None)}))) == []


def test_follows_each_cursor_in_order():
    server = Server({None: ([1, 2], "k9"), "k9": ([3], "b2"), "b2": ([4, 5], None)})
    assert ids(iter_items(server)) == [1, 2, 3, 4, 5]
    assert server.cursors == [None, "k9", "b2"]


def test_empty_pages_do_not_end_the_stream():
    server = Server({None: ([], "a"), "a": ([1], "b"), "b": ([], "c"), "c": ([2], None)})
    assert ids(fetch_all(server)) == [1, 2]


def test_empty_string_is_a_cursor_like_any_other():
    server = Server({None: ([1], ""), "": ([2], None)})
    assert ids(fetch_all(server)) == [1, 2]
    assert server.cursors == [None, ""]


@pytest.mark.parametrize(
    ("pages", "cursors"),
    [
        ({None: ([1], "a"), "a": ([2], "a")}, [None, "a"]),
        ({None: ([1], "a"), "a": ([2], "b"), "b": ([3], "a")}, [None, "a", "b"]),
    ],
    ids=["same-cursor-again", "longer-cycle"],
)
def test_repeated_cursor_raises_without_requesting_it_again(pages, cursors):
    server = Server(pages)
    with pytest.raises(PaginationError):
        fetch_all(server)
    assert server.cursors == cursors


@pytest.mark.parametrize("fetch", [fetch_all, lambda *a, **k: list(iter_items(*a, **k))])
def test_more_than_max_pages_raises_after_max_pages_calls(fetch):
    server = Endless()
    with pytest.raises(PaginationError):
        fetch(server, max_pages=3)
    assert server.calls == 3


def test_exactly_max_pages_is_allowed():
    assert ids(fetch_all(Endless(last=3), max_pages=3)) == [1, 2, 3]
    assert ids(fetch_all(Endless(last=1), max_pages=1)) == [1]


def test_default_limit_is_1000_pages():
    assert ids(fetch_all(Endless(last=1000))) == list(range(1, 1001))
    server = Endless()
    with pytest.raises(PaginationError):
        fetch_all(server)
    assert server.calls == 1000


def test_pages_are_requested_only_when_needed():
    server = Server({None: ([1, 2], "a"), "a": ([3], "b"), "b": ([4], None)})
    items = iter(iter_items(server))
    assert server.cursors == []
    assert next(items) == {"id": 1}
    assert len(server.cursors) == 1
    assert next(items) == {"id": 2}
    assert len(server.cursors) == 1
    assert next(items) == {"id": 3}
    assert len(server.cursors) == 2
