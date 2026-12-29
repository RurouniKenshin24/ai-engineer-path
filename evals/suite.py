"""What every eval suite shares: a run's outcomes and cost, the per-case loop and
its errors, asking before spending, and writing the results, even for a run that stops.

Nothing here imports DeepEval, so the estimate needs neither the evals group nor a key.
"""

import json
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from rich.console import Console, RenderableType
from rich.table import Table

from aep.ai.base import AuthError, Usage
from aep.ai.redact import redact
from aep.errors import AEPError
from evals import cost, report
from evals.report import levels_label, rate_and_mean

if TYPE_CHECKING:
    from evals.judge import AEPJudge


class CaseError(AEPError):
    """A case that can't be run as it is."""


@dataclass(frozen=True)
class Score:
    metric: str
    score: float  # 0 to 1
    passed: bool
    reason: str


class Outcome(Protocol):
    """What the loop needs of a suite's per-case outcome."""

    id: str
    scores: list[Score]
    error: str | None  # the app's call failed, or the case can't be run
    judge_error: str | None  # the judge couldn't score the case


def metric_stats(scores: Sequence[Score]) -> dict:
    """How many cases a metric scored, how many passed, its pass rate and mean score."""
    passed = sum(score.passed for score in scores)
    return {
        "cases": len(scores),
        "passed": passed,
        "pass_rate": round(passed / len(scores), 4) if scores else None,
        "mean_score": round(sum(s.score for s in scores) / len(scores), 4) if scores else None,
    }


@dataclass
class SuiteRun:
    """A run so far: the cases done, and the usage of every call made, each paid for whether
    its case ended or not. A suite says which metrics it reports (metrics) and anything else
    its summary holds (extra_summary)."""

    suite: str
    model: str  # the app's
    judge_model: str
    outcomes: list = field(default_factory=list)
    app_usages: list[Usage] = field(default_factory=list)
    judge_usages: list[Usage] = field(default_factory=list)
    complete: bool = False  # every case ran

    def measured_cost(self) -> float:
        return cost.measured_cost(self.app_usages, self.model) + cost.measured_cost(
            self.judge_usages, self.judge_model
        )

    def scores(self, metric: str) -> list[Score]:
        """Every case's score for this metric."""
        return [s for outcome in self.outcomes for s in outcome.scores if s.metric == metric]

    def metrics(self) -> dict[str, dict]:
        raise NotImplementedError

    def extra_summary(self) -> dict:
        return {}

    def summary(self, *, started: datetime, smoke: bool, estimate: float, worst: float) -> dict:
        """What the results file holds: per-metric pass rates and mean scores, and the cost.

        estimate and worst are the figures printed before the run: the estimate at the
        assumed token counts, and the ceiling."""
        return {
            "suite": self.suite,
            "smoke": smoke,
            "complete": self.complete,
            "date": started.date().isoformat(),
            "time": started.strftime("%H:%M:%S"),
            "model": self.model,
            "judge_model": self.judge_model,
            "cases": len(self.outcomes),
            "errors": sum(o.error is not None for o in self.outcomes),
            "judge_errors": sum(o.judge_error is not None for o in self.outcomes),
            "metrics": self.metrics(),
            **self.extra_summary(),
            "estimated_cost_usd": round(estimate, 6),
            "estimated_worst_cost_usd": round(worst, 6),
            "measured_cost_usd": round(self.measured_cost(), 6),
        }

    def details(self) -> list[dict]:
        """Each case's outcome, for results/raw/ (kept out of git)."""
        return [asdict(outcome) for outcome in self.outcomes]


def results_table(title: str, summary: dict) -> Table:
    """A run's metrics: each one's cases, passes, pass rate and mean score, and its hint
    levels when it has them."""
    metrics = summary["metrics"]
    levels = report.has_levels(metrics)
    level_heading = ["Levels"] if levels else []
    table = Table(
        "Metric", *level_heading, "Cases", "Passed", "Pass rate", "Mean score", title=title
    )
    for name, metric in metrics.items():
        cells = [name, *([levels_label(metric["levels"])] if levels else [])]
        table.add_row(*cells, str(metric["cases"]), str(metric["passed"]), *rate_and_mean(metric))
    return table


def run_cases[C, O: Outcome, T](
    cases: Iterable[C],
    run: SuiteRun,
    *,
    start: Callable[[C], O],
    app: Callable[[C, O], T],
    judge: Callable[[C, O, T], None],
    on_case: Callable[[O], None] = lambda outcome: None,
) -> SuiteRun:
    """Run each case, adding its outcome to run as it ends.

    start makes the case's outcome. app makes the app's calls and scores what needs no
    judge; judge scores what app returned. An AEPError from app (a failed call, or a case
    that can't be run) is the case's error, and any exception from judge is its judge error:
    either way the case leaves every metric and the run goes on. A rejected key stops the
    run, as Ctrl+C does; run then holds the cases done and the usage of every call made.
    """
    for case in cases:
        outcome = start(case)
        try:
            made = app(case, outcome)
        except AuthError:
            raise
        except AEPError as error:
            outcome.error = redact(str(error)) or type(error).__name__
            outcome.scores.clear()  # a case counts in every metric, or in none
        else:
            try:
                judge(case, outcome, made)
            except AuthError:
                raise
            # DeepEval raises KeyError, TypeError, ValueError or a bare Exception for a
            # verdict it can't read, and a failed judge call lands here too.
            except Exception as error:  # noqa: BLE001
                outcome.judge_error = redact(f"{type(error).__name__}: {error}")
                outcome.scores.clear()
        run.outcomes.append(outcome)
        on_case(outcome)
    run.complete = True
    return run


# --- Asking, running and writing ---------------------------------------------------------------


@dataclass(frozen=True)
class Plan:
    """A run before it starts: what it runs, and what that is estimated to cost."""

    title: str  # the first line printed
    estimate: float  # at the assumed token counts
    worst: float  # the ceiling
    ceiling: str  # what the ceiling assumes, after "if"
    cases: int
    smoke: bool


# What runs the cases, given what to call as each ends.
Go = Callable[[Callable[[Outcome], None]], object]


def execute(
    console: Console,
    plan: Plan,
    *,
    ask: bool,
    start: Callable[[], tuple[SuiteRun, Go]],
    show: Callable[[dict], Iterable[RenderableType]],
    results_dir: Path,
) -> int:
    """Print the plan and its cost, and, once that is accepted (or ask is False), run it.

    start builds the providers and the judge, and returns the run and what runs its cases.
    The results are written whether the run ends or stops; show gives what is printed of a
    run that ended, before its cost.
    """
    console.print(plan.title)
    console.print(
        f"Estimated cost: about ${plan.estimate:.2f}, up to ${plan.worst:.2f} if {plan.ceiling}."
    )
    if ask and not confirm(console):
        console.print("Nothing was run.")
        return 0
    suite_run, go = start()
    started = datetime.now()
    try:
        go(_progress(console))
    finally:
        # Here, so a run that stops part way still records what it did and what it cost.
        summary = suite_run.summary(
            started=started, smoke=plan.smoke, estimate=plan.estimate, worst=plan.worst
        )
        path = write_results(summary, suite_run.details(), results_dir)
        _report(console, summary, total=plan.cases, show=show)
        console.print(f"Wrote {path}.")
    return 0


def load_judge(model: str) -> "AEPJudge":
    """The judge, once DeepEval (the evals group) is known to be there."""
    try:
        from evals.judge import AEPJudge
    except ImportError as error:
        raise AEPError(
            "DeepEval isn't installed.",
            hint="Run with `uv run --group evals python -m evals.run`, or `make evals-smoke`.",
        ) from error
    return AEPJudge(model)


def confirm(console: Console) -> bool:
    console.print("Run it? [y/N] ", end="")
    try:
        answer = sys.stdin.readline()
    except KeyboardInterrupt:
        answer = ""
    if not answer or not sys.stdin.isatty():  # nothing echoed the end of the line
        console.print()
    return answer.strip().lower() in ("y", "yes")


def write_results(summary: dict, details: list[dict], results_dir: Path) -> Path:
    """Write results/<date>-<time>-<suite>[-smoke].json, and the cases' details under the
    same name in results/raw/. The time is when the run started, so every run keeps its own
    file."""
    stamp = f"{summary['date']}-{summary['time'].replace(':', '')}"
    name = f"{stamp}-{summary['suite']}{'-smoke' if summary['smoke'] else ''}.json"
    raw = results_dir / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    path = results_dir / name
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    detail_text = redact(json.dumps(details, indent=2, ensure_ascii=False))
    (raw / name).write_text(detail_text + "\n", encoding="utf-8")
    return path


def _progress(console: Console) -> Callable[[Outcome], None]:
    """A line per case as it ends: each metric's pass or FAIL, or what went wrong."""

    def show(outcome: Outcome) -> None:
        marks = " ".join(f"{s.metric}: {'pass' if s.passed else 'FAIL'}" for s in outcome.scores)
        if outcome.judge_error is not None:
            marks = f"judge error: {outcome.judge_error}"
        console.print(f"{outcome.id}: {outcome.error or marks}")

    return show


def _report(
    console: Console,
    summary: dict,
    *,
    total: int,
    show: Callable[[dict], Iterable[RenderableType]],
) -> None:
    """The results, or, for a run that stopped part way, how far it got and its cost."""
    measured = f"${summary['measured_cost_usd']:.2f} measured"
    if not summary["complete"]:
        console.print(
            f"The run stopped after {summary['cases']} of {total} cases. Cost so far: {measured}."
        )
        return
    for part in show(summary):
        console.print(part)
    console.print(f"Cost: {measured}, ${summary['estimated_cost_usd']:.2f} estimated.")
