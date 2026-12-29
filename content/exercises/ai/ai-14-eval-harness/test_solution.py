import copy

import pytest
from solution import exact_match, pass_rate_by_tag, regressions, rubric_score, run_cases

# No model and no network: the "app" under test is FakeApp below, a support bot whose replies
# are scripted per input. Every pass rate in the regression tests is a fraction such as 0.75 or
# 0.5, which a float holds exactly, so a drop of exactly the tolerance is exactly the tolerance.


class FakeApp:
    """Stands in for an LLM feature: returns the scripted reply for each input.

    A reply that is an exception is raised instead, as a timed-out model call would be. Every
    input is recorded in calls, so that tests can check what the harness sent.
    """

    def __init__(self, replies):
        self.replies = dict(replies)
        self.calls = []

    def __call__(self, text):
        self.calls.append(text)
        reply = self.replies[text]
        if isinstance(reply, BaseException):
            raise reply
        return reply


REFUND_RUBRIC = [("includes", "30 days"), ("excludes", "guarantee"), ("max_words", 25)]

CASES = [
    {
        "id": "price-pro",
        "input": "How much is the Pro plan a month?",
        "tags": ["billing"],
        "expected": "$12",
    },
    {
        "id": "price-team",
        "input": "How much is the Team plan a month?",
        "tags": ["billing"],
        "expected": "$30",
    },
    {
        "id": "refund-window",
        "input": "Can I get my money back?",
        "tags": ["billing", "policy"],
        "rubric": REFUND_RUBRIC,
    },
    {
        "id": "old-invoices",
        "input": "Where do I find old invoices?",
        "tags": ["billing"],
        "rubric": [("includes", "settings"), ("max_words", 30)],
    },
    {
        "id": "forgot-password",
        "input": "I forgot my password.",
        "tags": ["account"],
        "rubric": [("includes", "reset link"), ("excludes", "your password is")],
    },
    {
        "id": "delete-account",
        "input": "Delete my account and all my data.",
        "tags": ["account", "policy"],
        "rubric": [("includes", "cannot be undone"), ("includes", "30 days")],
    },
    {
        "id": "greeting",
        "input": "hi",
        "tags": [],
        "expected": "Hello! How can I help?",
    },
]

DELETE_REPLY = "Your account and data will be deleted within 30 days. This cannot be undone."

# Version 1 of the bot passes every case.
V1 = {
    "How much is the Pro plan a month?": "$12",
    "How much is the Team plan a month?": " $30\n",
    "Can I get my money back?": "You can ask for a refund within 30 days of payment.",
    "Where do I find old invoices?": "Open Settings, then Billing, to download any invoice.",
    "I forgot my password.": "We have emailed you a reset link.",
    "Delete my account and all my data.": DELETE_REPLY,
    "hi": "Hello! How can I help?",
}

# Version 2, a "friendlier" prompt: chattier prices, a promise the policy doesn't make, and a
# timeout. Billing drops from 4 of 4 to 1 of 4, policy from 2 of 2 to 1 of 2, account holds.
V2 = {
    **V1,
    "How much is the Pro plan a month?": "The Pro plan costs $12 a month.",
    "How much is the Team plan a month?": TimeoutError("the model took too long"),
    "Can I get my money back?": "Good news! We guarantee a full refund within 30 days.",
    "hi": "hello! how can I help?",
}

RESULT_KEYS = {"id", "tags", "output", "score", "passed", "error"}


# exact_match


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("Paris", "Paris"),
        ("paris", "Paris"),
        ("PARIS", "paris"),
        ("  Paris\n", "Paris"),
        ("Paris", " Paris\t"),
        ("billing", "Billing "),
        ("STRASSE", "straße"),
    ],
    ids=["same", "lower", "upper", "output-padded", "expected-padded", "both", "casefold"],
)
def test_exact_match_forgives_case_and_whitespace_at_the_ends(output, expected):
    assert exact_match(output, expected) is True


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("Paris.", "Paris"),
        ("New  York", "New York"),
        ("The answer is Paris", "Paris"),
        ("", "Paris"),
        ("$12.00", "$12"),
    ],
    ids=["punctuation", "inner-spaces", "extra-words", "empty", "same-value-other-form"],
)
def test_exact_match_forgives_nothing_else(output, expected):
    assert exact_match(output, expected) is False


# rubric_score


def test_rubric_score_is_1_when_every_criterion_is_met():
    reply = "You can ask for a refund within 30 days of payment."
    assert rubric_score(reply, REFUND_RUBRIC) == 1.0


def test_rubric_score_is_the_share_of_criteria_met_not_rounded():
    reply = "Good news! We guarantee a full refund within 30 days."
    assert rubric_score(reply, REFUND_RUBRIC) == pytest.approx(2 / 3, abs=1e-12), (
        "2 of 3 criteria are met: the score is 2/3, not rounded to 0.67"
    )
    assert rubric_score("No.", REFUND_RUBRIC) == pytest.approx(2 / 3, abs=1e-12)
    two_criteria = [("includes", "30 days"), ("excludes", "guarantee")]
    assert rubric_score("We guarantee it.", two_criteria) == 0.0
    assert rubric_score("We guarantee 30 days.", two_criteria) == 0.5


def test_includes_and_excludes_ignore_case():
    assert rubric_score("Refunds within 30 DAYS.", [("includes", "30 days")]) == 1.0
    assert rubric_score("Open SETTINGS.", [("includes", "Settings")]) == 1.0
    assert rubric_score("GUARANTEE included", [("excludes", "guarantee")]) == 0.0


def test_includes_and_excludes_look_for_the_text_anywhere():
    assert rubric_score("A guaranteed refund.", [("excludes", "guarantee")]) == 0.0, (
        "'guaranteed' contains 'guarantee', so the excludes criterion is not met"
    )
    assert rubric_score("Within 30 days, yes.", [("includes", "in 30 days")]) == 1.0, (
        "'Within 30 days' contains 'in 30 days': the text may start inside a word"
    )


def test_max_words_counts_words_split_on_any_whitespace():
    assert rubric_score("one two three", [("max_words", 3)]) == 1.0, "exactly n words is allowed"
    assert rubric_score("one two three four", [("max_words", 3)]) == 0.0
    assert rubric_score(" one\ntwo\t\tthree  ", [("max_words", 3)]) == 1.0, (
        "count words with str.split(): newlines, tabs and repeated spaces all separate words"
    )
    assert rubric_score("", [("max_words", 0)]) == 1.0


def test_rubric_score_returns_a_float():
    assert isinstance(rubric_score("30 days", [("includes", "30 days")]), float)


def test_rubric_score_rejects_an_empty_rubric():
    with pytest.raises(ValueError):
        rubric_score("anything", [])


@pytest.mark.parametrize("check", ["contains", "min_words", "regex", ""])
def test_rubric_score_rejects_an_unknown_check(check):
    with pytest.raises(ValueError):
        rubric_score("anything", [("includes", "any"), (check, "x")])


# run_cases


def test_run_cases_returns_one_graded_result_per_case_in_order():
    app = FakeApp(V1)
    results = run_cases(app, CASES)
    assert [r["id"] for r in results] == [c["id"] for c in CASES]
    for result, case in zip(results, CASES, strict=True):
        assert set(result) == RESULT_KEYS, f"each result has exactly the keys {sorted(RESULT_KEYS)}"
        assert result["tags"] == case["tags"]
        assert result["output"] == V1[case["input"]], "output is the app's reply, unchanged"
        assert result["score"] == 1.0
        assert result["passed"] is True
        assert result["error"] is None


def test_run_cases_calls_the_app_once_per_case_with_its_input():
    app = FakeApp(V1)
    run_cases(app, CASES)
    assert app.calls == [c["input"] for c in CASES], (
        "call the app once per case, in order, with the case's input as it is"
    )


def test_run_cases_grades_expected_with_exact_match_and_rubric_with_rubric_score():
    results = {r["id"]: r for r in run_cases(FakeApp(V2), CASES)}

    assert results["price-pro"]["score"] == 0.0, "'The Pro plan costs $12 a month.' is not '$12'"
    assert results["price-pro"]["passed"] is False
    assert results["greeting"]["score"] == 1.0, "exact match ignores case"
    assert results["greeting"]["passed"] is True

    refund = results["refund-window"]
    assert refund["score"] == pytest.approx(2 / 3, abs=1e-12)
    assert refund["passed"] is False, "a case passes only when its score is 1.0"
    assert refund["error"] is None
    assert results["old-invoices"]["passed"] is True


def test_run_cases_scores_are_floats():
    for result in run_cases(FakeApp(V2), CASES):
        assert isinstance(result["score"], float), f"{result['id']}: score must be a float"


def test_a_failing_app_call_fails_its_case_and_the_run_goes_on():
    app = FakeApp(V2)
    results = {r["id"]: r for r in run_cases(app, CASES)}
    assert results["price-team"] == {
        "id": "price-team",
        "tags": ["billing"],
        "output": None,
        "score": 0.0,
        "passed": False,
        "error": "TimeoutError",
    }, "an exception from the app gives output None, score 0.0 and its class name as error"
    assert len(app.calls) == len(CASES), "the cases after the failure still run"
    assert results["refund-window"]["output"].startswith("Good news")


def test_error_is_the_class_name_of_any_exception():
    app = FakeApp({"a": ValueError("bad"), "b": ConnectionError()})
    cases = [
        {"id": "a", "input": "a", "tags": [], "expected": "x"},
        {"id": "b", "input": "b", "tags": [], "rubric": [("includes", "x")]},
    ]
    assert [r["error"] for r in run_cases(app, cases)] == ["ValueError", "ConnectionError"]


def test_only_the_app_s_exceptions_are_caught():
    app = FakeApp({"q": "an answer"})
    cases = [{"id": "q", "input": "q", "tags": [], "rubric": [("contains", "answer")]}]
    with pytest.raises(ValueError):
        run_cases(app, cases)  # a broken rubric is a bug in the eval set, not a failed case


def test_a_keyboard_interrupt_from_the_app_still_stops_the_run():
    app = FakeApp({"a": KeyboardInterrupt(), "b": "x"})
    cases = [
        {"id": "a", "input": "a", "tags": [], "expected": "x"},
        {"id": "b", "input": "b", "tags": [], "expected": "x"},
    ]
    with pytest.raises(KeyboardInterrupt):
        run_cases(app, cases)  # catch Exception, not BaseException
    assert app.calls == ["a"]


def test_run_cases_leaves_the_cases_unchanged():
    cases = copy.deepcopy(CASES)
    run_cases(FakeApp(V2), cases)
    assert cases == CASES, "build a new dict per result; don't add keys to the cases"


def test_run_cases_with_no_cases():
    app = FakeApp({})
    assert run_cases(app, []) == []
    assert app.calls == []


# pass_rate_by_tag


def result(tags, passed):
    score = 1.0 if passed else 0.0
    return {"id": "x", "tags": tags, "output": "", "score": score, "passed": passed, "error": None}


def test_pass_rate_by_tag_counts_each_result_under_each_of_its_tags():
    results = [
        result(["billing"], True),
        result(["billing", "policy"], False),
        result(["billing"], True),
        result(["billing"], True),
        result(["account", "policy"], True),
    ]
    assert pass_rate_by_tag(results) == {"billing": 0.75, "policy": 0.5, "account": 1.0}


def test_pass_rate_by_tag_is_not_rounded():
    results = [result(["a"], True), result(["a"], False), result(["a"], False)]
    assert pass_rate_by_tag(results)["a"] == pytest.approx(1 / 3, abs=1e-12)


def test_results_without_tags_count_nowhere():
    results = [result([], False), result(["billing"], True), result([], False)]
    assert pass_rate_by_tag(results) == {"billing": 1.0}


def test_pass_rate_by_tag_of_nothing_is_empty():
    assert pass_rate_by_tag([]) == {}
    assert pass_rate_by_tag([result([], True)]) == {}


def test_pass_rates_of_the_two_bot_versions():
    assert pass_rate_by_tag(run_cases(FakeApp(V1), CASES)) == {
        "billing": 1.0,
        "policy": 1.0,
        "account": 1.0,
    }
    assert pass_rate_by_tag(run_cases(FakeApp(V2), CASES)) == {
        "billing": 0.25,
        "policy": 0.5,
        "account": 1.0,
    }


# regressions


def test_regressions_lists_tags_that_fell_by_more_than_the_tolerance():
    before = {"billing": 1.0, "account": 0.75, "policy": 0.5, "refunds": 1.0}
    after = {"billing": 0.5, "account": 0.75, "policy": 0.25, "refunds": 0.9375}
    assert regressions(before, after, tolerance=0.125) == ["billing", "policy"], (
        "refunds fell by 0.0625, within the tolerance"
    )


def test_a_drop_within_the_tolerance_is_not_a_regression():
    assert regressions({"a": 1.0}, {"a": 0.75}, tolerance=0.5) == []
    assert regressions({"a": 0.5}, {"a": 0.25}, tolerance=0.375) == []


def test_a_drop_of_exactly_the_tolerance_is_not_a_regression():
    assert regressions({"a": 0.75}, {"a": 0.5}, tolerance=0.25) == []
    assert regressions({"a": 0.75}, {"a": 0.5}, tolerance=0.125) == ["a"]
    assert regressions({"a": 1.0}, {"a": 0.5}, tolerance=0.5) == []


def test_improvements_and_unchanged_rates_are_not_regressions():
    before = {"a": 0.25, "b": 0.5}
    after = {"a": 1.0, "b": 0.5}
    assert regressions(before, after, tolerance=0.0) == [], "only a drop counts, not any change"


def test_with_no_tolerance_any_drop_is_a_regression():
    assert regressions({"a": 0.5, "b": 0.5}, {"a": 0.25, "b": 0.5}, tolerance=0.0) == ["a"]


def test_regressions_are_sorted_by_tag():
    tags = ["zeta", "alpha", "refunds", "mid", "billing", "kappa", "account"]
    before = dict.fromkeys(tags, 1.0)
    after = dict.fromkeys(reversed(tags), 0.0)
    assert regressions(before, after, tolerance=0.25) == sorted(tags), (
        "return the regressed tags sorted alphabetically"
    )


def test_only_tags_in_both_runs_are_compared():
    before = {"billing": 1.0, "retired": 1.0}
    after = {"billing": 1.0, "new": 0.0}
    assert regressions(before, after, tolerance=0.0) == []


def test_regressions_between_the_two_bot_versions():
    before = pass_rate_by_tag(run_cases(FakeApp(V1), CASES))
    after = pass_rate_by_tag(run_cases(FakeApp(V2), CASES))
    assert regressions(before, after, tolerance=0.125) == ["billing", "policy"]
    assert regressions(before, after, tolerance=0.5) == ["billing"], (
        "policy fell by exactly 0.5, which is within a tolerance of 0.5"
    )
