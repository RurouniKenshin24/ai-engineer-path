from solution import hit_rate


def test_share_of_hits():
    assert hit_rate(3, 1) == 0.75


def test_no_lookups():
    assert hit_rate(0, 0) == 0.0
