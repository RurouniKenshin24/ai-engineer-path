from solution import double


def test_doubles_a_positive_number():
    assert double(4) == 8


def test_doubles_a_negative_number():
    assert double(-3) == -6
