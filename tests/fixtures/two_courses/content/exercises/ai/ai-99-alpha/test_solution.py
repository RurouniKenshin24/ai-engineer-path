from solution import count_words


def test_counts_two_words():
    assert count_words("red apple") == 2


def test_empty_text_has_no_words():
    assert count_words("") == 0
