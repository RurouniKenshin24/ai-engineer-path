import pytest

from aep.content import RecallQuestion
from aep.recall import grade, normalize_output, normalize_short


def question(type, answer, **extra):
    return RecallQuestion(
        id="py-r001",
        track="python",
        level="easy",
        type=type,
        question="?",
        answer=answer,
        explanation="Because.",
        **extra,
    )


def test_grade_multiple_choice_by_text_or_index():
    q = question("multiple_choice", "[1, 2]", choices=["[1, 2]", "[2]"])
    assert grade(q, "[1, 2]")
    assert grade(q, " 1\n")
    assert not grade(q, "2")
    assert not grade(q, "[2]")


def test_grade_multiple_choice_choice_text_wins_over_index():
    q = question("multiple_choice", "1", choices=["3", "1", "2"])
    assert grade(q, "1")
    assert not grade(q, "2")  # the text of a wrong choice, not the answer's position


def test_grade_output_ignores_whitespace():
    q = question("output", "[1, 2]\n")
    assert grade(q, "[1,2]")
    assert not grade(q, "[2]")


def test_grade_short_accepts_alternatives():
    q = question("short", "O(n)", accept=["linear"])
    assert grade(q, "o(n)")
    assert grade(q, "Linear.")
    assert not grade(q, "O(n log n)")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("  Big \t\n O. ", "big o"),
        ("wait..", "wait."),
        ("STRASSE", "strasse"),
        ("ß", "ss"),
        ("linear .", "linear"),
    ],
)
def test_normalize_short(text, expected):
    assert normalize_short(text) == expected


def test_grade_short_ignores_a_space_before_the_full_stop():
    assert grade(question("short", "O(n)", accept=["linear"]), "Linear .")


def test_normalize_output_removes_all_whitespace_and_keeps_case():
    assert normalize_output(" True\n[1, 2] ") == "True[1,2]"


@pytest.mark.parametrize(
    ("answer", "response"),
    [
        ("['a', 'b']", '["a", "b"]'),
        ('["a"]', "['a']"),
        ("{'k': 'v'}", '{"k":"v"}'),
    ],
)
def test_grade_output_treats_both_quote_characters_alike(answer, response):
    assert grade(question("output", answer), response)


def test_grade_output_still_needs_the_quotes():
    assert not grade(question("output", "['a']"), "[a]")
