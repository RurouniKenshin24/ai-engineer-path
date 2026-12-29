from solution import group_by_status


def test_groups_paths_by_status():
    lines = ["GET /home 200", "POST /login 401", "GET /cart 200", "GET /missing 404"]
    assert group_by_status(lines) == {
        200: ["/home", "/cart"],
        401: ["/login"],
        404: ["/missing"],
    }


def test_keeps_input_order_within_each_status():
    lines = ["GET /c 200", "GET /z 500", "GET /b 200", "GET /a 500", "GET /a 200"]
    assert group_by_status(lines) == {200: ["/c", "/b", "/a"], 500: ["/z", "/a"]}


def test_empty_input_gives_empty_dict():
    assert group_by_status([]) == {}


def test_skips_lines_without_exactly_three_fields():
    lines = ["GET /a 200", "", "GET /b", "GET /c 200 12ms", "200", "GET /d 200"]
    assert group_by_status(lines) == {200: ["/a", "/d"]}


def test_skips_lines_whose_status_is_not_an_integer():
    lines = ["GET /a OK", "GET /b 2.5", "GET /c 20x", "GET /d -", "GET /e 503"]
    assert group_by_status(lines) == {503: ["/e"]}


def test_keeps_duplicate_paths():
    lines = ["GET /health 200", "GET /health 200", "GET /health 200"]
    assert group_by_status(lines) == {200: ["/health", "/health", "/health"]}


def test_ignores_extra_whitespace_and_line_endings():
    lines = ["GET /a 200\n", "  POST   /b\t201  ", "GET /c 200\r\n"]
    assert group_by_status(lines) == {200: ["/a", "/c"], 201: ["/b"]}
