from solution import shared_words


def test_counts_a_shared_word():
    assert shared_words("red apple", "An apple a day") == 1


def test_counts_each_word_once_ignoring_case():
    assert shared_words("Red red", "red") == 1
