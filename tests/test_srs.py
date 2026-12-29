from datetime import date, timedelta

from aep.srs import Card, pick_questions, review

D = date(2027, 1, 4)


def test_first_correct_answer_goes_to_box_1_due_tomorrow():
    assert review(None, True, D) == Card(box=1, due=D + timedelta(days=1), seen=1, correct=1)


def test_correct_answers_move_up_and_cap_at_box_5():
    c = review(None, True, D)
    for _ in range(6):  # each answered on the day it is due
        c = review(c, True, c.due)
    assert c.box == 5 and c.seen == c.correct == 7
    assert review(c, True, c.due) == Card(5, c.due + timedelta(days=30), 8, 8)


def test_right_answer_before_due_counts_but_keeps_box_and_due():
    card = Card(box=3, due=D + timedelta(days=5), seen=4, correct=3)
    assert review(card, True, D) == Card(box=3, due=D + timedelta(days=5), seen=5, correct=4)
    new = review(None, True, D)
    assert review(new, True, D) == Card(box=1, due=D + timedelta(days=1), seen=2, correct=2)


def test_wrong_answer_before_due_still_resets_to_box_1_due_today():
    card = Card(box=4, due=D + timedelta(days=10), seen=6, correct=6)
    assert review(card, False, D) == Card(box=1, due=D, seen=7, correct=6)


def test_right_answer_on_or_after_due_moves_up():
    for today in (D, D + timedelta(days=2)):
        card = review(Card(box=2, due=D, seen=2, correct=2), True, today)
        assert card == Card(box=3, due=today + timedelta(days=7), seen=3, correct=3)


def test_wrong_answer_resets_to_box_1_due_today():
    assert review(Card(4, D, 5, 4), False, D) == Card(box=1, due=D, seen=6, correct=4)


def test_first_wrong_answer_is_due_today():
    assert review(None, False, D) == Card(box=1, due=D, seen=1, correct=0)


def test_pick_questions_due_first_then_unseen_never_future():
    cards = {"a": Card(2, D - timedelta(1), 2, 2), "b": Card(1, D + timedelta(3), 1, 1)}
    assert pick_questions(["a", "b", "c", "d"], cards, D, limit=3) == ["a", "c", "d"]


def test_pick_questions_orders_due_cards_by_due_then_box_then_id():
    cards = {
        "a": Card(3, D, 1, 1),
        "b": Card(1, D, 1, 0),
        "c": Card(1, D, 1, 0),
        "d": Card(5, D - timedelta(2), 5, 5),
    }
    assert pick_questions(["new", "c", "b", "a", "d"], cards, D, limit=10) == [
        "d",
        "b",
        "c",
        "a",
        "new",
    ]


def test_pick_questions_applies_limit_and_ignores_cards_for_removed_questions():
    cards = {"gone": Card(1, D, 1, 0), "a": Card(1, D, 1, 0), "b": Card(2, D, 1, 1)}
    assert pick_questions(["a", "b", "c"], cards, D, limit=1) == ["a"]
    assert pick_questions(["a", "b", "c"], cards, D, limit=0) == []
