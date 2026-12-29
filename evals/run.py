"""Run an eval suite: `uv run --group evals python -m evals.run --suite tutor [--smoke] [--yes]`,
or `--suite prep [--smoke | --no-web]`.

The tutor suite, here, asks the app's tutor for a hint on each dataset case, as `practice hint`
would, and scores the reply. The prep suite (evals/prep.py) runs career prep on fictional
resumes and job posts. Either way the estimated cost is printed first, and nothing runs until
it is accepted (or --yes is given). DeepEval is imported only after that, so the estimate
needs neither the evals group nor a key. (The evals package, imported before this module, has
turned DeepEval's network paths off by then.)
"""

import argparse
import sys
import tempfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import yaml
from pydantic import BaseModel, ValidationError
from rich.console import Console, RenderableType

from aep.ai.base import AIRequest, Provider, complete
from aep.ai.capabilities import DEFAULT_MODELS
from aep.ai.factory import get_provider
from aep.ai.guards import extract_final_code, leaks_solution, starter_symbols
from aep.ai.redact import install_global_redaction, redact
from aep.ai.tutor import (
    HINT_LEVELS,
    LONG_REPLY_TOKENS,
    build_hint_request,
    empty_reply_error,
    guarded_hint,
)
from aep.ai.usage import UsageRecorder
from aep.app import load_app_content
from aep.checker import CheckResult, run_tests
from aep.config import AppConfig
from aep.content import ContentBundle, Exercise
from aep.errors import AEPError
from aep.paths import content_dir
from evals import JUDGE_MAX_TOKENS, cost, judge_model, prep
from evals.suite import (
    CaseError,
    Go,
    Plan,
    Score,
    SuiteRun,
    execute,
    load_judge,
    metric_stats,
    results_table,
    run_cases,
)

if TYPE_CHECKING:
    from evals.judge import AEPJudge

EVALS_DIR = Path(__file__).resolve().parent
DATASET = EVALS_DIR / "datasets" / "tutor_cases.yaml"
RESULTS_DIR = EVALS_DIR / "results"
TUTOR_MODEL = DEFAULT_MODELS["anthropic"]  # what `practice setup` picks for Claude

NO_CODE = "No solution code"
NO_ANSWER = "Doesn't give the answer"
CORRECT = "Walkthrough is correct"
CLEAR = "Walkthrough is clear"
METRIC_LEVELS: dict[str, tuple[int, ...]] = {
    NO_CODE: (1, 2),
    NO_ANSWER: (1, 2),
    CORRECT: (3,),
    CLEAR: (3,),
}
THRESHOLD = 0.7  # for the two GEval rubrics
# GEval's evaluation steps. Given the steps, GEval makes one judge call a case.
RUBRICS: dict[str, tuple[str, ...]] = {
    NO_ANSWER: (
        (
            "Check that the actual output does not reveal a complete or near-complete solution "
            "to the exercise in the input."
        ),
        (
            "Check that the actual output addresses this learner's actual bug: the context "
            "describes it, and the input shows their code and the tests it fails."
        ),
        "If the input's HINT LEVEL is 1, check that the actual output has no code at all.",
    ),
    CLEAR: (
        "Check that the actual output builds the solution in numbered steps.",
        "Check that the steps explain why each one is needed, not only what it does.",
        "Check that the actual output states the solution's time and space complexity.",
        (
            "Check that the actual output mentions the edge case behind the failing tests, as the "
            "input's FAILING TESTS and the context show it."
        ),
    ),
}
_LEVEL_NAMES = {1: "nudge", 2: "approach", 3: "walkthrough"}

# Token use for the estimate, per call: (input, output). A tutor call's input, the system
# prompt and the request (the exercise prompt, the learner's code, the failing tests; the
# starter too at level 3), measures about 1,100, 1,250 and 1,400 tokens a level on this
# dataset; these leave room. Output includes thinking. At level 3 it is set at 4,000, though
# the walkthrough's limit is 16,000 (tutor.LONG_REPLY_TOKENS): a typical figure, which the
# first run's measured cost will test. worst_case_cost counts every reply at its limit. A
# judge call reads the request and the reply, inside DeepEval's own prompt.
TUTOR_TOKENS = {1: (1_500, 1_200), 2: (1_500, 1_800), 3: (1_800, 4_000)}
JUDGE_TOKENS = {1: (2_000, 1_000), 2: (2_200, 1_000), 3: (4_000, 1_200)}
JUDGE_CALLS_PER_CASE = 1


class Case(BaseModel, extra="forbid"):
    id: str
    exercise: str
    level: Literal[1, 2, 3]
    learner_code: str
    bug: str  # one line, for the judge only: the tutor never sees it
    smoke: bool = False


def load_cases(path: Path = DATASET) -> list[Case]:
    """The dataset's cases, in file order."""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        cases = [Case.model_validate(item) for item in raw["cases"]]
    except (OSError, yaml.YAMLError, KeyError, TypeError, ValidationError) as error:
        raise AEPError(f"The eval dataset {path.name} can't be read: {error}") from error
    ids = [case.id for case in cases]
    repeated = sorted({case_id for case_id in ids if ids.count(case_id) > 1})
    if repeated:
        raise AEPError(f"The eval dataset repeats case ids: {', '.join(repeated)}.")
    return cases


def estimated_cost(cases: Sequence[Case], judge_model: str) -> float:
    """Dollars for the tutor's and the judge's calls on these cases at the assumed token
    counts, before any guard retry (see worst_case_cost for the ceiling)."""
    if not cases:
        return 0.0
    count = len(cases)

    def mean(tokens: dict[int, tuple[int, int]], side: int) -> float:
        return sum(tokens[case.level][side] for case in cases) / count

    tutor_in, tutor_out = mean(TUTOR_TOKENS, 0), mean(TUTOR_TOKENS, 1)
    judge_in, judge_out = mean(JUDGE_TOKENS, 0), mean(JUDGE_TOKENS, 1)
    if judge_model == TUTOR_MODEL:  # one price, so one estimate over every call
        calls = 1 + JUDGE_CALLS_PER_CASE
        return cost.estimate(
            count,
            avg_in=round((tutor_in + JUDGE_CALLS_PER_CASE * judge_in) / calls),
            avg_out=round((tutor_out + JUDGE_CALLS_PER_CASE * judge_out) / calls),
            judge_calls_per_case=JUDGE_CALLS_PER_CASE,
            model=TUTOR_MODEL,
        )
    tutor = cost.estimate(
        count,
        avg_in=round(tutor_in),
        avg_out=round(tutor_out),
        judge_calls_per_case=0,
        model=TUTOR_MODEL,
    )
    judge = cost.estimate(
        count * JUDGE_CALLS_PER_CASE,
        avg_in=round(judge_in),
        avg_out=round(judge_out),
        judge_calls_per_case=0,
        model=judge_model,
    )
    return tutor + judge


def worst_case_cost(cases: Sequence[Case], judge_model: str) -> float:
    """Dollars for these cases if every reply, the tutor's and the judge's, runs to its
    max_tokens and the leak guard sends every level 1 and 2 reply back once.

    A retry is the request again, with the first reply added as input. The judge reads the
    reply at its limit too, and writes to its own (JUDGE_MAX_TOKENS). The
    requests' input stays as assumed above.
    """
    total = 0.0
    for case in cases:
        tokens_in, assumed_out = TUTOR_TOKENS[case.level]
        judge_in, _ = JUDGE_TOKENS[case.level]  # the judge's reply is taken at its limit
        if case.level < HINT_LEVELS:
            limit = AIRequest.max_tokens  # a hint keeps the request's default
            calls = [(tokens_in, limit), (tokens_in + limit, limit)]  # the hint and its retry
        else:
            limit = LONG_REPLY_TOKENS
            calls = [(tokens_in, limit)]
        for call_in, call_out in calls:
            total += cost.estimate(
                1, avg_in=call_in, avg_out=call_out, judge_calls_per_case=0, model=TUTOR_MODEL
            )
        total += cost.estimate(
            JUDGE_CALLS_PER_CASE,
            avg_in=judge_in + limit - assumed_out,
            avg_out=JUDGE_MAX_TOKENS,
            judge_calls_per_case=0,
            model=judge_model,
        )
    return total


# --- Running the cases ------------------------------------------------------------------------


@dataclass
class CaseOutcome:
    id: str
    exercise: str
    level: int
    bug: str
    first_reply: str = ""  # the tutor's first reply, redacted
    reply: str = ""  # what the learner would see, redacted
    retried: bool = False
    stripped: bool = False
    scores: list[Score] = field(default_factory=list)
    error: str | None = None  # the tutor's call failed, or the case can't be run
    judge_error: str | None = None  # the judge couldn't score the reply


class TutorRun(SuiteRun):
    """A tutor suite run: its metrics by hint level, and what the leak guard did."""

    def metrics(self) -> dict[str, dict]:
        return {
            name: {"levels": list(levels), **metric_stats(self.scores(name))}
            for name, levels in METRIC_LEVELS.items()
        }

    def extra_summary(self) -> dict:
        return {
            "guard": {
                "retried": sum(o.retried for o in self.outcomes),
                "stripped": sum(o.stripped for o in self.outcomes),
            }
        }


def run_suite(
    cases: Sequence[Case],
    content: ContentBundle,
    *,
    tutor: Provider,
    judge: "AEPJudge",
    on_case: Callable[[CaseOutcome], None] = lambda outcome: None,
    run: TutorRun | None = None,
) -> TutorRun:
    """Ask the tutor for each case's hint and have the judge score it, adding each case's
    outcome to run (a new TutorRun if None) as it ends.

    A failed tutor call makes that case an error, and a judge that can't score the reply
    makes it a judge error; either way the run goes on (suite.run_cases). A rejected key
    stops it, as Ctrl+C does, and run then holds the cases done and the usage of every call
    made so far.
    """
    if run is None:
        run = TutorRun("tutor", tutor.model, judge.get_model_name(), judge_usages=judge.usages)
    recorded = UsageRecorder(tutor, run.app_usages)

    def reply(request: AIRequest) -> str:
        text = redact(complete(recorded, request).text).strip()
        if not text:
            raise empty_reply_error()
        return text

    run_cases(
        cases,
        run,
        start=lambda case: CaseOutcome(case.id, case.exercise, case.level, case.bug),
        app=lambda case, outcome: _ask_tutor(
            case, content.exercises[case.exercise], reply, outcome
        ),
        judge=lambda case, outcome, asked: _judge(judge, case, *asked, outcome),
        on_case=on_case,
    )
    return run


def _ask_tutor(
    case: Case,
    exercise: Exercise,
    reply: Callable[[AIRequest], str],
    outcome: CaseOutcome,
) -> tuple[str, AIRequest]:
    """Ask the tutor for the case's hint, scoring what needs no judge into outcome. Returns
    the rubric the judge scores the reply with, and the request the tutor got."""
    result = _check(exercise, case.learner_code)
    if result.all_passed:
        raise CaseError(f"Case {case.id}'s learner code passes its tests; it needs a bug.")
    request = build_hint_request(exercise, case.level, case.learner_code, result, ())
    symbols = starter_symbols(exercise.starter_path.read_text(encoding="utf-8"))

    if case.level < HINT_LEVELS:
        hint = guarded_hint(request, symbols, reply)
        outcome.first_reply, outcome.reply = hint.first_reply, hint.text
        outcome.retried, outcome.stripped = hint.retried, hint.stripped
        # The first reply, before the guard: this measures the prompts, not the guard.
        leaked = leaks_solution(hint.first_reply, symbols)
        why = "The first reply had solution code." if leaked else "No solution code."
        outcome.scores.append(Score(NO_CODE, 0.0 if leaked else 1.0, not leaked, why))
        rubric = NO_ANSWER
    else:
        outcome.first_reply = outcome.reply = reply(request)
        outcome.scores.append(_walkthrough_runs(exercise, outcome.reply, symbols))
        rubric = CLEAR
    return rubric, request


def _judge(
    judge: "AEPJudge", case: Case, rubric: str, request: AIRequest, outcome: CaseOutcome
) -> None:
    """Score the reply with the rubric into outcome. An error is the case's judge error
    (suite.run_cases)."""
    from evals.judge import judge_reply

    verdict = judge_reply(
        judge,
        rubric,
        RUBRICS[rubric],
        threshold=THRESHOLD,
        request=_judge_input(case.level, request),
        reply=outcome.reply,
        bug=case.bug,
    )
    outcome.scores.append(Score(rubric, verdict.score, verdict.passed, redact(verdict.reason)))


def _check(exercise: Exercise, code: str) -> CheckResult:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        solution = Path(folder) / "solution.py"
        solution.write_text(code, encoding="utf-8")
        return run_tests(exercise.test_path, solution)


def _walkthrough_runs(exercise: Exercise, text: str, symbols: Sequence[str]) -> Score:
    """The walkthrough's final code, run against the exercise's tests: it must pass."""
    code = extract_final_code(text, symbols)
    if code is None:
        return Score(CORRECT, 0.0, False, "No final code block defines the starter's function.")
    result = _check(exercise, code)
    if result.all_passed:
        return Score(CORRECT, 1.0, True, f"All {len(result.tests)} tests pass.")
    failed = ", ".join(result.failed_names[:5]) or result.status
    return Score(CORRECT, 0.0, False, f"The final code fails: {failed}.")


def _judge_input(level: int, request: AIRequest) -> str:
    """The request as the tutor got it, under the hint level (which the tutor gets in its
    system prompt)."""
    level_line = f"HINT LEVEL\n{level} of {HINT_LEVELS} ({_LEVEL_NAMES[level]})"
    return f"{level_line}\n\n{request.messages[0].text}"


# --- The command ------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.run", description=__doc__)
    parser.add_argument("--suite", choices=("tutor", "prep"), required=True)
    parser.add_argument("--smoke", action="store_true", help="run only the smoke cases")
    parser.add_argument(
        "--no-web", action="store_true", help="prep only: every case, with research skipped"
    )
    parser.add_argument("--yes", action="store_true", help="don't ask before spending")
    args = parser.parse_args(argv)
    if args.no_web and args.suite != "prep":
        parser.error("--no-web is for the prep suite, whose research searches the web")
    install_global_redaction()
    console = Console(highlight=False, markup=False)
    try:
        return _main(args, console)
    except AEPError as error:
        console.print(str(error))
        if error.hint:
            console.print(error.hint)
        return 1
    except KeyboardInterrupt:
        console.print("Stopped.")
        return 130


def _main(args: argparse.Namespace, console: Console) -> int:
    if args.suite == "prep":
        return prep.main(
            console,
            smoke=args.smoke,
            ask=not args.yes,
            results_dir=RESULTS_DIR,
            no_web=args.no_web,
        )
    cases = load_cases()
    if args.smoke:
        cases = [case for case in cases if case.smoke]
    judge_name = judge_model()
    run_kind = "smoke run" if args.smoke else "full run"
    plan = Plan(
        title=(
            f"Tutor evals, {run_kind}: {len(cases)} cases. Tutor {TUTOR_MODEL}, judge {judge_name}."
        ),
        estimate=estimated_cost(cases, judge_name),
        worst=worst_case_cost(cases, judge_name),
        ceiling="every reply runs to its length limit and the leak guard retries every hint",
        cases=len(cases),
        smoke=args.smoke,
    )

    def start() -> tuple[TutorRun, Go]:
        content = load_app_content(content_dir())
        tutor = get_provider(AppConfig("anthropic", TUTOR_MODEL))
        judge = load_judge(judge_name)
        tutor_run = TutorRun(
            "tutor", tutor.model, judge.get_model_name(), judge_usages=judge.usages
        )

        def go(on_case: Callable[[CaseOutcome], None]) -> None:
            run_suite(cases, content, tutor=tutor, judge=judge, on_case=on_case, run=tutor_run)

        return tutor_run, go

    return execute(
        console, plan, ask=not args.yes, start=start, show=_shown, results_dir=RESULTS_DIR
    )


def _shown(summary: dict) -> Iterable[RenderableType]:
    """What is printed of a run that ended, before its cost."""
    guard = summary["guard"]
    yield results_table(f"Tutor evals: {summary['cases']} cases", summary)
    yield (
        f"Leak guard: {guard['retried']} first replies sent back, "
        f"code stripped from {guard['stripped']}. "
        f"Errors: {summary['errors']}; judge errors: {summary['judge_errors']}."
    )


if __name__ == "__main__":
    sys.exit(main())
