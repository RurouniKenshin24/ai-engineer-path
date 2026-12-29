"""The eval suites' plumbing: the tutor suite's dataset, the cost, the runner, the judge, the
results and the README section. The prep suite's own tests are in tests/test_evals_prep.py.

No network here: every socket connection and name lookup fails, so a hidden call fails the
test. The judge's tests need DeepEval (the evals group) and are skipped without it.
"""

import asyncio
import io
import json
import os
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest
from evals_helpers import (
    CLAUDE,
    HAIKU,
    REPO,
    TUTOR_USAGE,
    FailingProvider,
    UsageProvider,
    faithful_replies,
    import_judge,
    judged,
    refuse_network,
    refuse_providers,
    written,
)

import evals
from aep.ai.base import AIRequest, AIResponse, AuthError, Done, Message, TextDelta, Usage
from aep.ai.capabilities import MODEL_PICKS
from aep.ai.usage import UsageRecorder
from aep.checker import run_tests
from aep.config import AppConfig
from aep.content import load_content
from aep.errors import AEPError
from aep.selection import TRACK_ORDER
from evals import cost, prep, report, run, suite

CONTENT = load_content(REPO / "content")
STARTED = datetime(2026, 12, 22, 14, 5, 9)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    refuse_network(monkeypatch)


@pytest.fixture
def no_providers(monkeypatch):
    """Fail the test if the runner builds a provider (which reads a key)."""
    refuse_providers(monkeypatch)


@pytest.fixture
def judge_module(monkeypatch, tmp_path):
    """evals.judge, with get_provider giving fakes; the working folder is tmp_path, so any
    file DeepEval writes there is seen."""
    return import_judge(monkeypatch, tmp_path)


# --- The dataset ------------------------------------------------------------------------------


def test_dataset_references_real_exercises():
    cases = run.load_cases()

    assert len(cases) == 30
    assert len({case.id for case in cases}) == 30
    # The tutor cases cover the drill exercises only: course (`ai`) exercises have none.
    drills = {ex.id for ex in CONTENT.exercises.values() if ex.meta.track in TRACK_ORDER}
    assert len(drills) == 24
    assert {case.exercise for case in cases} == drills  # all 24 drills, none unknown
    assert Counter(case.level for case in cases) == {1: 12, 2: 10, 3: 8}
    smoke = [case for case in cases if case.smoke]
    assert len(smoke) == 5
    assert {case.level for case in smoke} == {1, 2, 3}
    for case in cases:
        starter = CONTENT.exercises[case.exercise].starter_path.read_text(encoding="utf-8")
        assert case.learner_code.strip() != starter.strip(), case.id
        assert case.bug.strip() and "\n" not in case.bug.strip(), case.id


@pytest.mark.slow
def test_every_learner_code_fails_its_tests(tmp_path):
    """Each attempt runs and fails some tests: the failing output a hint is built from."""
    cases = run.load_cases()

    def check(case):
        folder = tmp_path / case.id
        folder.mkdir()
        solution = folder / "solution.py"
        solution.write_text(case.learner_code, encoding="utf-8")
        return run_tests(CONTENT.exercises[case.exercise].test_path, solution)

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(check, cases))

    for case, result in zip(cases, results, strict=True):
        assert result.status == "failed", (case.id, result.status, result.output[-500:])


# --- Cost -------------------------------------------------------------------------------------


def test_estimate_math():
    assert CLAUDE == "claude-sonnet-5-6"  # the figures in these tests are at its prices
    assert cost.PRICES_PER_MTOK[CLAUDE] == (2.0, 10.0)
    assert cost.WEB_SEARCH_PER_1K == 10.0
    # 10 cases, each one tutor call and one judge call: 20 calls of 1,000 in and 500 out,
    # at $2 and $10 per million tokens.
    dollars = cost.estimate(10, avg_in=1_000, avg_out=500, judge_calls_per_case=1, model=CLAUDE)
    assert dollars == pytest.approx(20 * (1_000 * 2 + 500 * 10) / 1_000_000)  # $0.14
    assert cost.estimate(3, avg_in=0, avg_out=1_000_000, judge_calls_per_case=0, model=CLAUDE) == 30


def test_every_claude_model_the_app_knows_is_priced_at_its_list_price():
    # Any of them can be the tutor or the judge (AEP_JUDGE_MODEL). The figures are Claude's
    # list prices as read on 2026-12-22, pinned here so a changed table shows up.
    assert cost.PRICES_PER_MTOK == {
        "claude-haiku-5-5": (0.10, 0.50),
        "claude-sonnet-5-6": (2.0, 10.0),
        "claude-opus-5-6": (4.0, 20.0),
        "claude-opus-5-5": (4.0, 20.0),
    }
    assert {pick.model for pick in MODEL_PICKS["anthropic"]} < cost.PRICES_PER_MTOK.keys()


def test_measured_cost_adds_every_call_and_web_searches():
    usages = [Usage(1_000_000, 0, 0), Usage(0, 100_000, 0), Usage(0, 0, 2)]

    assert cost.measured_cost(usages, CLAUDE) == pytest.approx(2 + 1 + 0.02)
    assert cost.measured_cost([], CLAUDE) == 0


def test_a_model_without_a_price_is_refused():
    with pytest.raises(AEPError, match="claude-unknown-1"):
        cost.estimate(1, avg_in=1, avg_out=1, judge_calls_per_case=1, model="claude-unknown-1")
    with pytest.raises(AEPError, match="claude-unknown-1"):
        cost.measured_cost([Usage(1, 1)], "claude-unknown-1")


def test_the_estimates_stay_within_the_budget():
    """The project's budget is $20 a month: about $3 a full run, $0.50 a smoke run."""
    cases = run.load_cases()

    full = run.estimated_cost(cases, judge_model=CLAUDE)
    smoke = run.estimated_cost([case for case in cases if case.smoke], judge_model=CLAUDE)

    assert 0.5 < full <= 3.0
    assert 0.05 < smoke <= 0.5


def test_a_judge_on_another_model_is_priced_at_its_own_prices():
    cases = run.load_cases()
    assert cost.PRICES_PER_MTOK[HAIKU][1] < cost.PRICES_PER_MTOK[CLAUDE][1]

    assert run.estimated_cost(cases, judge_model=HAIKU) < run.estimated_cost(cases, CLAUDE)


# --- The runner, up to the paid part ----------------------------------------------------------


@pytest.mark.parametrize("answer", ["n\n", "", "\n"])
def test_the_estimate_comes_first_and_no_stops_the_run(
    answer, no_providers, monkeypatch, capsys, tmp_path
):
    monkeypatch.setattr("sys.stdin", io.StringIO(answer))
    monkeypatch.setattr(run, "RESULTS_DIR", tmp_path)

    assert run.main(["--suite", "tutor", "--smoke"]) == 0

    out = capsys.readouterr().out
    assert "Estimated cost: about $" in out and "5 cases" in out
    assert "Nothing was run." in out
    assert list(tmp_path.iterdir()) == []


def test_the_estimate_names_the_ceiling(no_providers, monkeypatch, capsys):
    monkeypatch.delenv("AEP_JUDGE_MODEL", raising=False)
    monkeypatch.setattr("sys.stdin", io.StringIO("n\n"))

    run.main(["--suite", "tutor", "--smoke"])

    out = " ".join(capsys.readouterr().out.split())  # the console wraps the long line
    assert (
        "Estimated cost: about $0.19, up to $1.42 if every reply runs to its length limit"
        " and the leak guard retries every hint." in out
    )


def test_the_ceiling_has_every_reply_at_its_limit_and_every_hint_retried():
    cases = run.load_cases()
    smoke = [case for case in cases if case.smoke]
    # Hints 1 and 2 are limited to 4,096 output tokens, the walkthrough to 16,000 and the judge's
    # reply to 16,000. A hint's retry resends the request with the first reply, at its limit, as
    # more input. The judge reads the reply at its limit: its assumed input, plus what the reply
    # has over the assumed output (1,200, 1,800 and 4,000 tokens a level). $2 in, $10 out, per
    # million.
    assert evals.JUDGE_MAX_TOKENS == 16_000
    level_1 = (
        (1_500 * 2 + 4_096 * 10)  # the hint
        + ((1_500 + 4_096) * 2 + 4_096 * 10)  # its retry
        + ((2_000 + 4_096 - 1_200) * 2 + 16_000 * 10)  # the judge
    ) / 1e6
    level_2 = (
        (1_500 * 2 + 4_096 * 10)
        + ((1_500 + 4_096) * 2 + 4_096 * 10)
        + ((2_200 + 4_096 - 1_800) * 2 + 16_000 * 10)
    ) / 1e6
    level_3 = (
        (1_800 * 2 + 16_000 * 10)  # the walkthrough, with no leak guard
        + ((4_000 + 16_000 - 4_000) * 2 + 16_000 * 10)  # the judge
    ) / 1e6

    assert run.worst_case_cost(smoke, CLAUDE) == pytest.approx(
        2 * level_1 + 2 * level_2 + level_3  # $1.42
    )
    assert run.worst_case_cost(cases, CLAUDE) == pytest.approx(
        12 * level_1 + 10 * level_2 + 8 * level_3  # $8.69
    )
    assert run.worst_case_cost([], CLAUDE) == 0


def test_the_ceiling_prices_a_judge_on_another_model_at_its_own_prices(
    no_providers, monkeypatch, capsys
):
    assert cost.PRICES_PER_MTOK[HAIKU] == (0.10, 0.50)  # a twentieth of Sonnet 5.6's
    smoke = [case for case in run.load_cases() if case.smoke]
    sonnet_judge = (  # the smoke run's judge calls at Sonnet 5.6's prices
        2 * (4_896 * 2 + 16_000 * 10) + 2 * (4_496 * 2 + 16_000 * 10) + (16_000 * 2 + 16_000 * 10)
    ) / 1e6

    # The tutor's calls cost the same; the judge's cost a twentieth.
    assert run.worst_case_cost(smoke, HAIKU) == pytest.approx(
        run.worst_case_cost(smoke, CLAUDE) - sonnet_judge + sonnet_judge / 20
    )

    monkeypatch.setenv("AEP_JUDGE_MODEL", HAIKU)
    monkeypatch.setattr("sys.stdin", io.StringIO("n\n"))
    run.main(["--suite", "tutor", "--smoke"])

    assert "up to $0.59 if every reply" in " ".join(capsys.readouterr().out.split())


def test_a_missing_key_is_one_sentence_and_exit_1(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(run, "RESULTS_DIR", tmp_path)

    assert run.main(["--suite", "tutor", "--smoke", "--yes"]) == 1

    out = capsys.readouterr().out
    assert "No Claude (Anthropic) key found." in out and "Traceback" not in out


# --- The offline settings ---------------------------------------------------------------------


def test_deepeval_network_paths_are_turned_off():
    for name, value in evals.DEEPEVAL_ENV.items():
        assert os.environ[name] == value
    assert os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] == "1"
    assert "CONFIDENT_API_KEY" not in os.environ


def test_the_judge_model_defaults_to_the_default_claude_model(monkeypatch):
    monkeypatch.delenv("AEP_JUDGE_MODEL", raising=False)
    assert evals.judge_model() == CLAUDE
    monkeypatch.setenv("AEP_JUDGE_MODEL", HAIKU)
    assert evals.judge_model() == HAIKU


@pytest.mark.parametrize("model", ["claude-fable-5-2", "claude-mythos-5"])
def test_a_judge_model_above_the_cap_is_refused(monkeypatch, model):
    """As the app refuses one."""
    monkeypatch.setenv("AEP_JUDGE_MODEL", model)
    with pytest.raises(AEPError) as caught:
        evals.judge_model()
    assert str(caught.value) == (
        f"The app supports models up to each provider's Opus level, and {model} is above it."
    )
    assert caught.value.hint == "Unset AEP_JUDGE_MODEL, or set it to another model."


@pytest.mark.parametrize("suite_name", ["tutor", "prep"])
def test_either_suite_stops_before_its_estimate_for_a_judge_above_the_cap(
    suite_name, no_providers, monkeypatch, capsys, tmp_path
):
    monkeypatch.setenv("AEP_JUDGE_MODEL", "claude-fable-5-2")
    monkeypatch.setattr(run, "RESULTS_DIR", tmp_path)

    assert run.main(["--suite", suite_name, "--smoke", "--yes"]) == 1

    out = " ".join(capsys.readouterr().out.split())
    assert "claude-fable-5-2 is above it." in out
    assert "Estimated cost" not in out and "Traceback" not in out
    assert list(tmp_path.iterdir()) == []


# --- The judge (needs the evals group) --------------------------------------------------------


def test_judge_goes_through_the_app_provider_and_records_usage(judge_module, monkeypatch):
    built = []
    fake = UsageProvider(["first", "second"])
    monkeypatch.setattr(judge_module, "get_provider", lambda cfg: built.append(cfg) or fake)

    judge = judge_module.AEPJudge()

    assert built == [AppConfig("anthropic", CLAUDE)]
    assert judge.get_model_name() == CLAUDE
    assert judge.generate("Judge this.") == "first"
    assert asyncio.run(judge.a_generate("And this.")) == "second"
    assert [req.messages[-1].text for req in fake.requests] == ["Judge this.", "And this."]
    assert judge.usages == [fake.usage, fake.usage]


class CutOffProvider(UsageProvider):
    """A UsageProvider whose replies were cut off at their length limit."""

    def stream(self, req):
        for event in super().stream(req):
            if isinstance(event, Done):
                event = Done(AIResponse(event.response.text, truncated=True, usage=self.usage))
            yield event


def test_the_judge_asks_for_its_own_length_limit(judge_module, monkeypatch):
    """One limit for both suites' judge, above the 4,096 default."""
    fake = UsageProvider(["first"])
    monkeypatch.setattr(judge_module, "get_provider", lambda cfg: fake)

    judge_module.AEPJudge().generate("Judge this.")

    assert fake.requests[0].max_tokens == evals.JUDGE_MAX_TOKENS == 16_000
    assert not fake.requests[0].web_search


def test_a_cut_off_judge_reply_is_a_judge_error_and_still_paid_for(judge_module, monkeypatch):
    fake = CutOffProvider(['{"truths": ["The candidate built an order rou'])
    monkeypatch.setattr(judge_module, "get_provider", lambda cfg: fake)
    judge = judge_module.AEPJudge()

    with pytest.raises(ValueError, match="^The judge's reply was cut off at its length limit.$"):
        judge_module.judge_faithfulness(
            judge, threshold=0.8, request="r", output="o", retrieval_context=["c"]
        )

    assert len(fake.requests) == 1  # DeepEval didn't ask again
    assert judge.usages == [fake.usage]


def test_the_judge_model_can_be_changed(judge_module, monkeypatch):
    built = []
    monkeypatch.setattr(judge_module, "get_provider", lambda cfg: built.append(cfg) or None)
    monkeypatch.setenv("AEP_JUDGE_MODEL", HAIKU)

    assert judge_module.AEPJudge().get_model_name() == HAIKU
    assert built == [AppConfig("anthropic", HAIKU)]


def test_a_geval_rubric_scores_through_the_judge(judge_module, monkeypatch, tmp_path):
    fake = UsageProvider([judged(8, "It points at the reversed sort.")])
    monkeypatch.setattr(judge_module, "get_provider", lambda cfg: fake)
    judge = judge_module.AEPJudge()

    verdict = judge_module.judge_reply(
        judge,
        run.NO_ANSWER,
        run.RUBRICS[run.NO_ANSWER],
        threshold=0.7,
        request="HINT LEVEL\n1 of 3 (nudge)\n\nCURRENT CODE\n...",
        reply="Which way does your sort put equal counts?",
        bug="reverse=True also reverses the tie-break.",
    )

    assert verdict == judge_module.Verdict(0.8, True, "It points at the reversed sort.")
    prompt = fake.requests[0].messages[-1].text
    for step in run.RUBRICS[run.NO_ANSWER]:
        assert step in prompt
    for part in ("HINT LEVEL", "Which way does your sort", "reverse=True also reverses"):
        assert part in prompt
    assert list(tmp_path.iterdir()) == []  # DeepEval wrote nothing in the working folder


def test_a_score_under_the_threshold_fails(judge_module, monkeypatch):
    monkeypatch.setattr(judge_module, "get_provider", lambda cfg: UsageProvider([judged(6)]))

    verdict = judge_module.judge_reply(
        judge_module.AEPJudge(),
        "Clear",
        ["Is it clear?"],
        threshold=0.7,
        request="r",
        reply="o",
        bug="b",
    )

    assert verdict.score == pytest.approx(0.6) and not verdict.passed


def test_a_verdict_without_a_score_is_an_error(judge_module, monkeypatch):
    # Whatever DeepEval does with a verdict it can't score, no score is never a pass or a 0.
    monkeypatch.setattr(judge_module, "get_provider", lambda cfg: UsageProvider([]))
    monkeypatch.setattr(judge_module.GEval, "measure", lambda self, case, **kw: None)

    with pytest.raises(ValueError, match="no score"):
        judge_module.judge_reply(
            judge_module.AEPJudge(),
            "Clear",
            ["Is it clear?"],
            threshold=0.7,
            request="r",
            reply="o",
            bug="b",
        )


def test_importing_the_judge_leaves_deepeval_telemetry_off(judge_module):
    """DeepEval swallows telemetry errors and sends at exit, so the plumbing tests' blocked
    network can't show a regression: ask DeepEval itself."""
    from deepeval.confident.api import is_confident
    from deepeval.telemetry import NoopBackend, get_backend, telemetry_opt_out

    assert telemetry_opt_out()
    assert isinstance(get_backend(), NoopBackend)
    assert not is_confident()


def test_faithfulness_scores_through_the_judge_and_counts_ambiguous_claims_against(
    judge_module, monkeypatch, tmp_path
):
    fake = UsageProvider(faithful_replies("yes", "yes", "borderline", "no"))
    monkeypatch.setattr(judge_module, "get_provider", lambda cfg: fake)
    # DeepEval's System One (Jev) would decide the verdicts in this mode; the metric keeps
    # them with the judge.
    monkeypatch.setenv("DEEPEVAL_EVAL_MODE", "hybrid")

    verdict = judge_module.judge_faithfulness(
        judge_module.AEPJudge(),
        threshold=0.8,
        request="The documents.",
        output="The candidate built an order router.",
        retrieval_context=["RESUME\nBuilt an order router.", "JOB POST\nKafka."],
    )

    # 2 of the 4 claims are supported: the borderline one counts against, as the "no" does.
    assert (verdict.score, verdict.passed) == (0.5, False)
    assert verdict.reason == "Mostly supported by the resume."
    # What the judge found is kept for the raw details.
    assert verdict.details == {
        "truths": ["The candidate built an order-routing service."],
        "claims": ["Claim 0.", "Claim 1.", "Claim 2.", "Claim 3."],
        "verdicts": [
            {"verdict": verdict_word, "reason": "Why."}
            for verdict_word in ("yes", "yes", "borderline", "no")
        ],
    }
    prompts = [req.messages[-1].text for req in fake.requests]
    assert len(prompts) == 4  # truths, claims, verdicts and the reason: what the estimate counts
    assert "RESUME\nBuilt an order router." in prompts[0] and "JOB POST\nKafka." in prompts[0]
    assert "The candidate built an order router." in prompts[1]
    assert list(tmp_path.iterdir()) == []  # DeepEval wrote nothing in the working folder


@pytest.mark.parametrize(
    ("claims", "verdicts", "error"),
    [
        # DeepEval scores documents with no claims 1.0: no verdict, nothing against them.
        ([], [], "The judge found no claims in documents that aren't empty."),
        # A verdict DeepEval can't read is dropped, and the rest would be scored as all.
        (["A.", "B."], ["yes", "maybe"], "The judge gave 1 verdicts for 2 claims."),
        (["A."], ["yes", "no"], "The judge gave 2 verdicts for 1 claims."),
    ],
)
def test_faithfulness_that_doesnt_add_up_is_a_judge_error(
    judge_module, monkeypatch, claims, verdicts, error
):
    replies = [
        json.dumps({"truths": ["The candidate built an order-routing service."]}),
        json.dumps({"claims": claims}),
        # With no claims, DeepEval asks for no verdicts.
        *(
            [json.dumps({"verdicts": [{"verdict": v, "reason": "Why."} for v in verdicts]})]
            * bool(claims)
        ),
        json.dumps({"reason": "Supported."}),
    ]
    monkeypatch.setattr(judge_module, "get_provider", lambda cfg: UsageProvider(replies))

    with pytest.raises(ValueError, match=f"^{re.escape(error)}$"):
        judge_module.judge_faithfulness(
            judge_module.AEPJudge(),
            threshold=0.8,
            request="r",
            output="The candidate built an order router.",
            retrieval_context=["c"],
        )


def test_a_faithfulness_verdict_without_a_score_is_an_error(judge_module, monkeypatch):
    monkeypatch.setattr(judge_module, "get_provider", lambda cfg: UsageProvider([]))
    monkeypatch.setattr(judge_module.FaithfulnessMetric, "measure", lambda self, case, **kw: None)

    with pytest.raises(ValueError, match="no score"):
        judge_module.judge_faithfulness(
            judge_module.AEPJudge(),
            threshold=0.8,
            request="r",
            output="o",
            retrieval_context=["c"],
        )


NUDGES = [
    "What does your loop do with the last item?",
    "Which key do you look up first?",
    "What happens to an empty list?",
]


@pytest.fixture
def three_nudges(judge_module, monkeypatch, tmp_path):
    """main's run over three level-1 cases, with fakes for the tutor and the judge; returns
    (the tutor's replies, the judge's replies, the results folder)."""
    cases = [case for case in run.load_cases() if case.level == 1][:3]
    tutor = FailingProvider(list(NUDGES))
    judge = FailingProvider([judged(9), judged(8), judged(7)], usage=Usage(2_000, 100))
    monkeypatch.setattr(run, "load_cases", lambda: cases)
    monkeypatch.setattr(run, "get_provider", lambda cfg: tutor)
    monkeypatch.setattr(judge_module, "get_provider", lambda cfg: judge)
    monkeypatch.setattr(run, "RESULTS_DIR", tmp_path / "results")
    return tutor.replies, judge.replies, tmp_path / "results"


@pytest.mark.slow
def test_a_verdict_the_judge_cant_read_is_one_case_error_and_the_run_goes_on(three_nudges, capsys):
    _, judge_replies, results = three_nudges
    judge_replies[1] = json.dumps({"reason": "It has no score."})  # DeepEval: KeyError

    assert run.main(["--suite", "tutor", "--yes"]) == 0

    summary = written(results)
    assert (summary["cases"], summary["errors"], summary["judge_errors"]) == (3, 0, 1)
    assert summary["complete"] is True
    assert summary["metrics"]["Doesn't give the answer"]["cases"] == 2
    assert summary["metrics"]["No solution code"]["cases"] == 2  # in every metric, or in none
    (raw_path,) = (results / "raw").glob("*.json")
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    assert [case["judge_error"] is not None for case in raw] == [False, True, False]
    assert raw[1]["judge_error"].startswith("KeyError")
    assert raw[1]["reply"] == NUDGES[1]  # the tutor's reply is kept
    # 3 tutor calls and 3 judge calls were made, and paid for.
    tokens_in, tokens_out = 3 * 1_000 + 3 * 2_000, 3 * 200 + 3 * 100
    assert summary["measured_cost_usd"] == pytest.approx((tokens_in * 2 + tokens_out * 10) / 1e6)
    out = capsys.readouterr().out
    assert "judge error: KeyError" in out


@pytest.mark.slow
@pytest.mark.parametrize(
    ("stop", "exit_code", "said"),
    [
        (AuthError("Claude rejected the key."), 1, "Claude rejected the key."),
        (KeyboardInterrupt(), 130, "Stopped."),
    ],
    ids=["rejected-key", "ctrl-c"],
)
def test_a_run_that_stops_part_way_still_writes_its_results_and_cost(
    three_nudges, capsys, stop, exit_code, said
):
    tutor_replies, _, results = three_nudges
    tutor_replies[1] = stop  # the second case's tutor call

    assert run.main(["--suite", "tutor", "--yes"]) == exit_code

    summary = written(results)
    assert summary["complete"] is False
    assert summary["cases"] == 1
    # The first case's tutor and judge calls; the stopped call reported nothing.
    assert summary["measured_cost_usd"] == pytest.approx(
        ((1_000 + 2_000) * 2 + (200 + 100) * 10) / 1e6
    )
    out = capsys.readouterr().out
    assert "The run stopped after 1 of 3 cases" in out and said in out
    assert "Traceback" not in out


@pytest.mark.slow
def test_a_suite_run_scores_each_case_and_writes_its_results(judge_module, monkeypatch, tmp_path):
    cases = {case.id: case for case in run.load_cases()}
    nudge, walkthrough = cases["al-01-l1"], cases["pt-03-l3"]
    exercises = CONTENT.exercises
    leaky = f"Try this:\n\n```python\n{exercises['al-01-pair-sum'].reference_path.read_text()}```"
    reference = exercises["pt-03-retry-backoff"].reference_path.read_text()
    tutor = UsageProvider(
        [
            leaky,  # the nudge's first reply gives the solution away...
            "Which index does your dict hold when you look up the complement?",  # ...retried
            f"1. Retry.\n\n```python\n{reference}```\n\nO(attempts) time, O(1) space.",
        ]
    )
    judge_fake = UsageProvider([judged(9), judged(7)], usage=Usage(2_000, 100))
    monkeypatch.setattr(judge_module, "get_provider", lambda cfg: judge_fake)

    tutor_run = run.run_suite(
        [nudge, walkthrough], CONTENT, tutor=tutor, judge=judge_module.AEPJudge()
    )
    summary = tutor_run.summary(started=STARTED, smoke=True, estimate=0.1, worst=0.2)

    metrics = summary["metrics"]
    assert metrics["No solution code"] == {
        "levels": [1, 2],
        "cases": 1,
        "passed": 0,  # the first reply is what is scored: it measures the prompts
        "pass_rate": 0.0,
        "mean_score": 0.0,
    }
    assert metrics["Doesn't give the answer"]["passed"] == 1
    assert metrics["Doesn't give the answer"]["mean_score"] == pytest.approx(0.9)
    assert metrics["Walkthrough is correct"]["pass_rate"] == 1.0
    assert metrics["Walkthrough is clear"]["mean_score"] == pytest.approx(0.7)
    assert summary["guard"] == {"retried": 1, "stripped": 0}
    assert (summary["model"], summary["judge_model"], summary["cases"]) == (CLAUDE, CLAUDE, 2)
    assert (summary["errors"], summary["judge_errors"], summary["complete"]) == (0, 0, True)
    # 3 tutor calls of 1,000 in and 200 out, and 2 judge calls of 2,000 in and 100 out.
    tokens_in, tokens_out = 3 * 1_000 + 2 * 2_000, 3 * 200 + 2 * 100
    assert summary["measured_cost_usd"] == pytest.approx((tokens_in * 2 + tokens_out * 10) / 1e6)
    # The tutor got exactly what the app would send for hint 1: no reference, no bug.
    first = tutor.requests[0].messages[0].text
    assert "FAILING TESTS" in first and nudge.bug not in first

    written = suite.write_results(summary, tutor_run.details(), tmp_path / "results")

    assert written == tmp_path / "results" / "2026-12-22-140509-tutor-smoke.json"
    assert json.loads(written.read_text()) == summary
    raw = json.loads((tmp_path / "results" / "raw" / written.name).read_text())
    assert [case["id"] for case in raw] == ["al-01-l1", "pt-03-l3"]
    assert raw[0]["retried"] and raw[0]["first_reply"].startswith("Try this:")


# --- The usage recorder ---------------------------------------------------------------------


class Closing(UsageProvider):
    """A UsageProvider that notes when its stream is closed."""

    closed = False

    def stream(self, req):
        try:
            yield from super().stream(req)
        finally:
            self.closed = True


def test_the_usage_recorder_keeps_each_replys_usage_and_passes_the_rest_through():
    inner = Closing(["first", "second"])
    usages: list[Usage] = []
    recorded = UsageRecorder(inner, usages)
    request = AIRequest(system="s", messages=(Message("user", "hi"),))

    assert (recorded.name, recorded.model) == (inner.name, inner.model)
    assert recorded.capabilities() == inner.capabilities()
    assert [type(event) for event in recorded.stream(request)] == [TextDelta, Done]
    assert usages == [TUTOR_USAGE]
    inner.closed = False
    stream = recorded.stream(request)
    next(stream)
    stream.close()  # closed early: the provider's stream is closed too

    assert inner.closed and usages == [TUTOR_USAGE]  # and it reported nothing


# --- The README section -----------------------------------------------------------------------

README = """# Project

Intro text.

<!-- evals:start -->
Old section.
<!-- evals:end -->

## After

More text.
"""

SUMMARY = {
    "suite": "tutor",
    "smoke": True,
    "complete": True,
    "date": "2026-12-22",
    "time": "14:05:09",
    "model": CLAUDE,
    "judge_model": CLAUDE,
    "cases": 5,
    "errors": 0,
    "judge_errors": 0,
    "metrics": {
        "No solution code": {
            "levels": [1, 2],
            "cases": 4,
            "passed": 4,
            "pass_rate": 1.0,
            "mean_score": 1.0,
        },
        "Doesn't give the answer": {
            "levels": [1, 2],
            "cases": 4,
            "passed": 3,
            "pass_rate": 0.75,
            "mean_score": 0.8,
        },
        "Walkthrough is correct": {
            "levels": [3],
            "cases": 1,
            "passed": 1,
            "pass_rate": 1.0,
            "mean_score": 1.0,
        },
        "Walkthrough is clear": {
            "levels": [3],
            "cases": 1,
            "passed": 1,
            "pass_rate": 1.0,
            "mean_score": 0.9,
        },
    },
    "guard": {"retried": 1, "stripped": 0},
    "estimated_cost_usd": 0.32,
    "estimated_worst_cost_usd": 0.49,
    "measured_cost_usd": 0.214,
}


def summary(**changes) -> dict:
    return {**SUMMARY, **changes}


def test_one_test_decides_whether_a_table_has_a_levels_column(monkeypatch):
    """The README's table and the printed one ask the same question."""
    assert report.has_levels({"a": {"levels": [1, 2]}, "b": {}})
    assert not report.has_levels({"a": {}, "b": {}})
    monkeypatch.setattr(report, "has_levels", lambda metrics: False)
    tutor = {"cases": 1, "passed": 1, "pass_rate": 1.0, "mean_score": 1.0, "levels": [1, 2]}
    printed = suite.results_table("t", {"metrics": {"No solution code": tutor}})
    assert [column.header for column in printed.columns][:2] == ["Metric", "Cases"]
    assert report._metric_table({"No solution code": tutor})[0].startswith("| Metric | Cases")


def test_results_file_and_readme_section(tmp_path):
    results = tmp_path / "results"
    written = suite.write_results(SUMMARY, [], results)
    readme = tmp_path / "README.md"
    readme.write_text(README, encoding="utf-8")

    report.update_readme(readme, results)

    text = readme.read_text(encoding="utf-8")
    before, rest = text.split("<!-- evals:start -->\n")
    section, after = rest.split("<!-- evals:end -->\n")
    assert before == "# Project\n\nIntro text.\n\n"
    assert after == "\n## After\n\nMore text.\n"
    assert "Old section." not in section
    assert written.name == "2026-12-22-140509-tutor-smoke.json"
    for part in ("2026-12-22", "smoke", CLAUDE, "5 cases", "$0.21"):
        assert part in section
    assert "| Doesn't give the answer | 1–2 | 4 | 75% | 0.80 |" in section
    assert "| 2026-12-22 14:05 | tutor | smoke | 5 | $0.21 |" in section

    report.update_readme(readme, results)  # again: nothing changes
    assert readme.read_text(encoding="utf-8") == text


def test_a_second_run_the_same_day_keeps_the_first_runs_cost(tmp_path):
    results = tmp_path / "results"
    suite.write_results(SUMMARY, [], results)
    suite.write_results(summary(time="16:30:00", measured_cost_usd=0.4), [], results)

    section = report.render_section(report.load_results(results))

    assert len(list(results.glob("*.json"))) == 2
    assert "| 2026-12-22 16:30 | tutor | smoke | 5 | $0.40 |" in section
    assert "| 2026-12-22 14:05 | tutor | smoke | 5 | $0.21 |" in section
    assert section.index("$0.40 |") < section.index("$0.21 |")  # the latest first


def test_a_stopped_run_shows_its_cost_but_not_its_scores(tmp_path):
    results = tmp_path / "results"
    suite.write_results(SUMMARY, [], results)
    stopped = summary(time="16:30:00", complete=False, cases=2, measured_cost_usd=0.1)
    suite.write_results(stopped, [], results)

    section = report.render_section(report.load_results(results))

    assert section.startswith("Smoke run of 5 cases on 2026-12-22")
    assert "| 2026-12-22 16:30 | tutor | smoke, stopped | 2 | $0.10 |" in section

    only_stopped = report.render_section([stopped])
    assert only_stopped.startswith("Smoke run, stopped after 2 cases, on 2026-12-22")


def test_a_full_run_is_shown_before_a_later_smoke_run(tmp_path):
    results = tmp_path / "results"
    suite.write_results(summary(smoke=False, cases=30, date="2026-12-20"), [], results)
    suite.write_results(SUMMARY, [], results)

    section = report.render_section(report.load_results(results))

    assert "Full run of 30 cases on 2026-12-20" in section
    assert "| 2026-12-20 14:05 | tutor | full | 30 |" in section
    assert "| 2026-12-22 14:05 | tutor | smoke | 5 |" in section


def test_without_results_the_section_says_so(tmp_path):
    assert "No eval runs yet" in report.render_section(report.load_results(tmp_path / "none"))


def test_the_repo_readme_has_the_markers_once():
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert text.count(report.START) == 1 and text.count(report.END) == 1
    assert text.index(report.START) < text.index(report.END)


def test_a_readme_without_markers_is_an_error(tmp_path):
    readme = tmp_path / "README.md"
    readme.write_text("# No markers\n", encoding="utf-8")

    with pytest.raises(AEPError, match="evals:start"):
        report.update_readme(readme, tmp_path)


PREP_SUMMARY = {
    "suite": "prep",
    "smoke": True,
    "complete": True,
    "date": "2026-12-23",
    "time": "09:15:00",
    "model": CLAUDE,
    "judge_model": CLAUDE,
    "cases": 2,
    "errors": 0,
    "judge_errors": 1,
    "metrics": {
        prep.FAITHFULNESS: {"cases": 1, "passed": 1, "pass_rate": 1.0, "mean_score": 0.93},
        prep.IDS_IN_01: {"cases": 1, "passed": 1, "pass_rate": 1.0, "mean_score": 1.0},
        prep.ADDRESSED: {"cases": 1, "passed": 0, "pass_rate": 0.0, "mean_score": 0.6},
        prep.KNOWN_GAPS: {"cases": 0, "passed": 0, "pass_rate": None, "mean_score": None},
    },
    "estimated_cost_usd": 0.5,
    "estimated_worst_cost_usd": 3.0,
    "measured_cost_usd": 0.42,
}


def test_the_section_shows_the_latest_run_of_each_suite_then_every_runs_cost(tmp_path):
    results = tmp_path / "results"
    suite.write_results(SUMMARY, [], results)
    suite.write_results(PREP_SUMMARY, [], results)
    tutor_only = report.render_section([SUMMARY])

    section = report.render_section(report.load_results(results))

    prep_line = (
        f"Prep evals, smoke run of 2 cases on 2026-12-23: app `{CLAUDE}`, judge `{CLAUDE}`, "
        "0 errors, 1 judge errors, cost $0.42."
    )
    # The tutor's part is as it was, then the prep run's part, then the cost table.
    tutor_part = tutor_only.split("\n\nNo prep eval runs yet.")[0]
    assert section.startswith(f"{tutor_part}\n\n{prep_line}\n\n")
    assert "| Metric | Cases | Pass rate | Mean score |" in section
    assert f"| {prep.FAITHFULNESS} | 1 | 100% | 0.93 |" in section
    assert f"| {prep.ADDRESSED} | 1 | 0% | 0.60 |" in section
    assert f"| {prep.KNOWN_GAPS} | 0 | — | — |" in section
    prep_row = "| 2026-12-23 09:15 | prep | smoke | 2 | $0.42 |"
    tutor_row = "| 2026-12-22 14:05 | tutor | smoke | 5 | $0.21 |"
    assert section.index(prep_line) < section.index(prep_row) < section.index(tutor_row)
    assert section.index("The leak guard sent") < section.index(prep_line)


def test_a_full_prep_run_without_web_search_says_so_in_the_section():
    no_web = PREP_SUMMARY | {"smoke": False, "cases": 10, "web_search": False}
    section = report.render_section([no_web])
    assert f"Prep evals, full run without web search of 10 cases on 2026-12-23: app `{CLAUDE}`" in (
        section
    )
    assert "| 2026-12-23 09:15 | prep | full, no web | 10 | $0.42 |" in section
    with_web = report.render_section([no_web | {"web_search": True}])
    assert "Prep evals, full run of 10 cases" in with_web
    assert "| prep | full | 10 |" in with_web


def test_the_section_says_when_a_suite_has_no_run_yet():
    tutor_only = report.render_section([SUMMARY])
    prep_only = report.render_section([PREP_SUMMARY])

    assert "No prep eval runs yet. `make evals-smoke SUITE=prep`" in tutor_only
    assert tutor_only.startswith("Smoke run of 5 cases on 2026-12-22")
    assert prep_only.startswith("No tutor eval runs yet. `make evals-smoke`")
    assert "Prep evals, smoke run of 2 cases on 2026-12-23" in prep_only
    assert "| 2026-12-23 09:15 | prep | smoke | 2 | $0.42 |" in prep_only


def test_a_later_prep_run_doesnt_hide_the_tutor_run(tmp_path):
    results = tmp_path / "results"
    suite.write_results(summary(smoke=False, cases=30, date="2026-12-20"), [], results)
    suite.write_results({**PREP_SUMMARY, "smoke": False, "cases": 10}, [], results)

    section = report.render_section(report.load_results(results))

    assert section.startswith("Full run of 30 cases on 2026-12-20")
    assert "Prep evals, full run of 10 cases on 2026-12-23" in section


# --- Draft courses ----------------------------------------------------------------------------


@pytest.mark.parametrize("suite_name", ["tutor", "prep"])
def test_evals_load_visible_content(suite_name, two_courses, monkeypatch, tmp_path):
    monkeypatch.delenv("AEP_SHOW_DRAFTS", raising=False)
    monkeypatch.delenv("AEP_JUDGE_MODEL", raising=False)
    loaded = []

    class Judge:
        usages = ()

        def get_model_name(self):
            return CLAUDE

    for module in (run, prep):
        monkeypatch.setattr(module, "get_provider", lambda cfg: UsageProvider([]))
        monkeypatch.setattr(module, "load_judge", lambda name: Judge())
        monkeypatch.setattr(
            module, "run_suite", lambda cases, content, **kwargs: loaded.append(content)
        )
    monkeypatch.setattr(run, "RESULTS_DIR", tmp_path / "results")

    run.main(["--suite", suite_name, "--smoke", "--yes"])

    [content] = loaded
    assert list(content.courses) == ["alpha"]
    assert set(content.exercises) == {"ai-99-alpha"}
