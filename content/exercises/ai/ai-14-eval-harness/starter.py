from collections.abc import Callable

# A case is a dict: {"id": str, "input": str, "tags": list[str], distinct} plus exactly one of
#   "expected": str, graded with exact_match, or
#   "rubric": a list of (check, value) pairs, graded with rubric_score.
# A result is a dict: {"id", "tags", "output", "score", "passed", "error"} (see run_cases).


def exact_match(output: str, expected: str) -> bool:
    """Return True if output is expected, ignoring case and whitespace at both ends.

    Strip both strings, then compare them with str.casefold(). Nothing else is forgiven:
    "Paris." does not match "Paris", and "New  York" does not match "New York".
    """
    raise NotImplementedError


def rubric_score(output: str, rubric: list[tuple[str, str | int]]) -> float:
    """Return the share of the rubric's criteria that output meets, from 0.0 to 1.0.

    Each criterion is a (check, value) pair:
    - ("includes", text): text appears somewhere in output, ignoring case.
    - ("excludes", text): text appears nowhere in output, ignoring case.
    - ("max_words", n): output has at most n words, counted with output.split().

    The score is the number of criteria met divided by the number of criteria, as a float,
    not rounded. Raise ValueError if the rubric is empty or a check is none of the three.
    """
    raise NotImplementedError


def run_cases(app: Callable[[str], str], cases: list[dict]) -> list[dict]:
    """Run app on each case's input, in order, and return one graded result per case.

    Call app once per case, with case["input"]. Each result is a new dict:
    - "id" and "tags": copied from the case.
    - "output": the app's reply, unchanged.
    - "score": for a case with "expected", 1.0 if exact_match(output, expected) else 0.0;
      for a case with "rubric", rubric_score(output, rubric).
    - "passed": True only when the score is 1.0.
    - "error": None.

    If app raises an Exception, that case gets output None, score 0.0, passed False and,
    as error, the exception's class name (such as "TimeoutError"), and the run goes on.
    Catch only Exception and its subclasses, and only from app: KeyboardInterrupt still stops
    the run, and a broken rubric still raises ValueError.
    """
    raise NotImplementedError


def pass_rate_by_tag(results: list[dict]) -> dict[str, float]:
    """Return {tag: the share of the results with that tag that passed}.

    A result counts once under each of its tags. Results with no tags count under none.
    Rates are not rounded. No results, or none with tags, gives {}.
    """
    raise NotImplementedError


def regressions(before: dict[str, float], after: dict[str, float], tolerance: float) -> list[str]:
    """Return the tags whose pass rate fell by more than tolerance, sorted alphabetically.

    before and after map tags to pass rates, as pass_rate_by_tag returns them. Compare only
    tags that are in both. A tag regressed when before[tag] - after[tag] > tolerance: a drop
    of exactly tolerance is not a regression, and a rise never is.
    """
    raise NotImplementedError
