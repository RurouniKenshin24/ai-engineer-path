import random
import time

from solution import top_k_frequent


def test_returns_the_k_most_frequent_words_most_frequent_first():
    words = ["error", "warn", "error", "info", "error", "warn", "debug"]
    assert top_k_frequent(words, 2) == ["error", "warn"]
    assert top_k_frequent(words, 1) == ["error"]


def test_ties_are_in_alphabetical_order():
    words = ["pear", "fig", "apple", "fig", "pear", "apple", "kiwi"]
    assert top_k_frequent(words, 4) == ["apple", "fig", "pear", "kiwi"]
    # Python's < puts every uppercase letter before every lowercase one.
    assert top_k_frequent(["docs", "Wifi", "docs", "Wifi"], 2) == ["Wifi", "docs"]


def test_a_tie_at_the_cut_off_keeps_the_alphabetically_first_words():
    words = ["zeta", "mid", "beta", "zeta", "top", "mid", "top", "beta", "top"]
    assert top_k_frequent(words, 2) == ["top", "beta"]
    assert top_k_frequent(words, 3) == ["top", "beta", "mid"]


def test_k_larger_than_the_number_of_distinct_words_returns_them_all():
    assert top_k_frequent(["b", "a", "b"], 5) == ["b", "a"]
    assert top_k_frequent(["b", "a", "b"], 2) == ["b", "a"]


def test_k_zero_or_no_words_gives_an_empty_list():
    assert top_k_frequent(["alert", "alert"], 0) == []
    assert top_k_frequent([], 3) == []


def test_words_are_case_sensitive():
    words = ["Log", "log", "log", "LOG"]
    assert top_k_frequent(words, 3) == ["log", "LOG", "Log"]


def test_large_input_is_handled_quickly():
    hot = {
        "timeout": 600,
        "billing": 500,
        "refund": 500,
        "login": 400,
        "crash": 300,
        "export": 300,
        "invoice": 300,
        "sso": 200,
        "api": 150,
        "mobile": 150,
    }
    words = [word for word, count in hot.items() for _ in range(count)]
    # 8,300 more words that appear twice each: 20,000 words in all.
    words += [f"tag{n:05d}" for n in range(8_300) for _ in range(2)]
    random.Random(7).shuffle(words)
    started = time.perf_counter()
    result = top_k_frequent(words, 10)
    elapsed = time.perf_counter() - started
    assert result == list(hot)
    assert elapsed < 0.25, f"20,000 words took {elapsed:.2f}s (the limit is 0.25s)"
