import random
import string
import time

from solution import is_clean_palindrome


def test_a_plain_palindrome_is_recognised():
    assert is_clean_palindrome("level") is True
    assert is_clean_palindrome("noon") is True
    assert is_clean_palindrome("q") is True


def test_text_that_is_not_a_palindrome_is_rejected():
    assert is_clean_palindrome("rotors") is False
    assert is_clean_palindrome("ab") is False
    assert is_clean_palindrome("ab, ca") is False


def test_spaces_and_punctuation_are_skipped():
    assert is_clean_palindrome("Was a tab, a saw.") is False
    assert is_clean_palindrome("no, on!") is True
    # The marks sit on one side only, so the two ends skip different amounts.
    assert is_clean_palindrome("a,,  b a") is True
    assert is_clean_palindrome("snake_case esac ekans") is True


def test_upper_and_lower_case_letters_match():
    assert is_clean_palindrome("Kayak") is True
    assert is_clean_palindrome("Top SPOT") is True
    assert is_clean_palindrome("TaCoCaT") is True


def test_digits_count_like_letters():
    assert is_clean_palindrome("Plan 2: 2 nalp") is True
    assert is_clean_palindrome("12 21") is True
    assert is_clean_palindrome("x1x2x") is False
    assert is_clean_palindrome("0o") is False  # the digit 0 is not the letter o


def test_empty_text_is_a_palindrome():
    assert is_clean_palindrome("") is True


def test_text_without_letters_or_digits_is_a_palindrome():
    assert is_clean_palindrome("?!") is True
    assert is_clean_palindrome(" \t\n") is True
    assert is_clean_palindrome("-- ... ,;_") is True


def test_long_texts_are_checked_quickly():
    # Letters and digits that read the same both ways, in mixed case, written as five-character
    # words that each end in a space or punctuation mark. Each size has its own limit.
    for size, limit in ((240_000, 0.7), (600_000, 1.8)):
        rng = random.Random(25)
        half = rng.choices(string.ascii_lowercase + string.digits, k=size * 5 // 12)
        chars = [ch.upper() if rng.random() < 0.5 else ch for ch in half + half[::-1]]
        marks = rng.choices(" ,.!?-", k=size // 6)
        text = "".join("".join(chars[5 * i : 5 * i + 5]) + mark for i, mark in enumerate(marks))
        started = time.perf_counter()
        result = is_clean_palindrome(text)
        elapsed = time.perf_counter() - started
        assert result is True
        assert elapsed < limit, f"{size:,} characters took {elapsed:.2f}s (the limit is {limit}s)"
