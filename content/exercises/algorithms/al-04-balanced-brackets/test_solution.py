import time

from solution import is_balanced


def test_text_without_brackets_is_balanced():
    assert is_balanced("") is True
    assert is_balanced("no brackets here") is True


def test_matching_pairs_are_balanced():
    assert is_balanced("[]") is True
    assert is_balanced("{}()[]") is True


def test_nested_brackets_are_balanced():
    assert is_balanced("{[()]}") is True
    assert is_balanced("([]{()})[{}]") is True


def test_crossed_brackets_are_not_balanced():
    assert is_balanced("[(])") is False
    assert is_balanced("{(})") is False


def test_mismatched_kinds_are_not_balanced():
    assert is_balanced("[)") is False
    assert is_balanced("{)") is False


def test_closing_bracket_first_is_not_balanced():
    assert is_balanced(")(") is False
    assert is_balanced("]") is False
    assert is_balanced("()}{") is False


def test_unclosed_opening_brackets_are_not_balanced():
    assert is_balanced("(") is False
    assert is_balanced("{[(") is False
    assert is_balanced("(()") is False


def test_other_characters_are_ignored():
    assert is_balanced('if (items[0] == "a") { total += 1; }') is True
    assert is_balanced("a < b > c") is True
    assert is_balanced("print(x]") is False


def test_brackets_inside_quotes_still_count():
    assert is_balanced('print(")")') is False
    assert is_balanced("label = '{'") is False


def test_long_deeply_nested_input_is_checked_quickly():
    # 210,000 characters: 45,000 brackets open, then 60,000 pairs inside them, then the closers.
    text = "{[(" * 15_000 + "()[]{}" * 20_000 + ")]}" * 15_000
    started = time.perf_counter()
    result = is_balanced(text)
    elapsed = time.perf_counter() - started
    assert result is True
    assert elapsed < 0.5, f"210,000 characters took {elapsed:.2f}s (the limit is 0.5s)"
