from solution import top_words


def test_most_common_words_come_first():
    text = "disk full disk slow disk full"
    assert top_words(text, 3) == [("disk", 3), ("full", 2), ("slow", 1)]


def test_ties_are_in_alphabetical_order():
    text = "zip apple mango zip apple mango"
    assert top_words(text, 3) == [("apple", 2), ("mango", 2), ("zip", 2)]


def test_alphabetical_order_decides_which_tied_words_make_the_cut():
    text = "printer wifi badge wifi printer badge vpn vpn vpn"
    assert top_words(text, 2) == [("vpn", 3), ("badge", 2)]


def test_words_are_counted_without_case_and_returned_in_lower_case():
    assert top_words("Error ERROR error Warning", 2) == [("error", 3), ("warning", 1)]


def test_punctuation_digits_and_underscores_separate_words():
    text = "sync,sync;(sync) re-sync sync_job v2beta...beta"
    assert top_words(text, 10) == [
        ("sync", 5),
        ("beta", 2),
        ("job", 1),
        ("re", 1),
        ("v", 1),
    ]


def test_apostrophes_are_part_of_a_word():
    text = "Won't print. WON'T scan. The users' files won t open."
    result = dict(top_words(text, 20))
    assert result["won't"] == 2
    assert result["users'"] == 1
    assert result["won"] == 1
    assert result["t"] == 1


def test_n_larger_than_the_number_of_words_gives_them_all():
    assert top_words("beta alpha beta", 50) == [("beta", 2), ("alpha", 1)]


def test_n_of_zero_gives_an_empty_list():
    assert top_words("beta alpha beta", 0) == []


def test_text_without_words_gives_an_empty_list():
    assert top_words("", 3) == []
    assert top_words("  123 -- !? 4.5\n", 3) == []
