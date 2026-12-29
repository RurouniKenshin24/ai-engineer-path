from solution import add


def test_adds_positive_numbers():
    assert add(2, 3) == 5


def test_adds_a_negative_number():
    assert add(-4, 1) == -3
