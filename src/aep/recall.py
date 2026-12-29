"""Grading of recall answers without AI. Pure."""

from aep.content import RecallQuestion


def normalize_short(text: str) -> str:
    """Ignore case, extra whitespace and one trailing full stop."""
    return " ".join(text.casefold().split()).removesuffix(".").rstrip()


def normalize_output(text: str) -> str:
    """Ignore all whitespace and which quote is used; case matters in program output."""
    return "".join(text.split()).replace('"', "'")


def grade(q: RecallQuestion, response: str) -> bool:
    match q.type:
        case "multiple_choice":
            return _grade_choice(q, response.strip())
        case "output":
            return normalize_output(response) == normalize_output(q.answer)
        case "short":
            accepted = {normalize_short(a) for a in [q.answer, *q.accept]}
            return normalize_short(response) in accepted


def _grade_choice(q: RecallQuestion, response: str) -> bool:
    """Accept a choice's text or its 1-based position.

    Text is matched first: with numeric choices, "2" may be both.
    """
    assert q.choices is not None  # guaranteed by RecallQuestion for multiple_choice
    answer = q.answer.strip()
    choices = [choice.strip() for choice in q.choices]
    if response in choices:
        return response == answer
    return response == str(choices.index(answer) + 1)
