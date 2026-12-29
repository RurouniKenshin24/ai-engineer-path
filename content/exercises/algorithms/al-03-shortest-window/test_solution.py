import time

from solution import shortest_window


def test_finds_the_shortest_window():
    assert shortest_window("BANANAS", "NAB") == "BAN"
    assert shortest_window("NOTICE", "ICE") == "ICE"
    assert shortest_window("EXITSIGNEXIT", "TEN") == "NEXIT"


def test_repeated_letters_must_appear_as_often_as_required():
    assert shortest_window("xaxyax", "aa") == "axya"
    assert shortest_window("DROPDROP", "OOD") == "OPDRO"
    assert shortest_window("WOWOWOW", "WWO") == "WOW"


def test_the_whole_text_can_be_the_window():
    assert shortest_window("SALE", "ELAS") == "SALE"
    assert shortest_window("aXbYa", "aa") == "aXbYa"


def test_no_window_gives_an_empty_string():
    assert shortest_window("abc", "abd") == ""
    assert shortest_window("aab", "aaa") == ""
    assert shortest_window("ab", "abc") == ""
    assert shortest_window("", "a") == ""


def test_nothing_required_gives_an_empty_string():
    assert shortest_window("anything", "") == ""
    assert shortest_window("", "") == ""


def test_the_leftmost_of_equally_short_windows_wins():
    assert shortest_window("xyzzyx", "xy") == "xy"
    assert shortest_window("BAAACAAB", "AB") == "BA"
    assert shortest_window("XXYYXXZYX", "XYZ") == "XZY"


def test_letters_are_case_sensitive():
    assert shortest_window("aAbB", "ab") == "aAb"
    assert shortest_window("aAbB", "AB") == "AbB"


def test_spaces_and_digits_count_like_letters():
    assert shortest_window("OPEN 24 HRS", "N 2") == "N 2"
    assert shortest_window("a b  c", " c") == " c"


def test_long_strips_are_searched_quickly():
    # Z and X take turns every size / 6 characters, with ONEONE... between them, except for one
    # Z beside an X near the end: that is the only short window. The short strip goes first, so
    # a far slower solution fails there within a few seconds.
    for size in (1_200, 12_000):
        gap = size // 6 - 1
        filler = ("ONE" * gap)[:gap]
        text = ("Z" + filler + "X" + filler) * 3
        middle = size * 11 // 12
        text = text[:middle] + "ZX" + text[middle + 2 :]
        started = time.perf_counter()
        result = shortest_window(text, "ZONEX")
        elapsed = time.perf_counter() - started
        assert result == "ONEZX"
        assert elapsed < 0.5, f"{size:,} characters took {elapsed:.2f}s (the limit is 0.5s)"
