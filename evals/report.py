"""Rewrite the eval results section of the repo README: `uv run python -m evals.report`.

The section, between the evals:start and evals:end markers, shows each suite's latest full run
(or, before there is one, its latest smoke run) metric by metric, the tutor suite's first, then
what every run cost. A run that stopped part way is shown only while its suite has no run that
finished, but its cost is always listed.
"""

import json
import sys
from pathlib import Path

from aep.errors import AEPError

START = "<!-- evals:start -->"
END = "<!-- evals:end -->"
REPO = Path(__file__).resolve().parents[1]
README = REPO / "README.md"
RESULTS_DIR = REPO / "evals" / "results"


def load_results(results_dir: Path) -> list[dict]:
    """Every run's results, oldest first (raw/ holds per-case details, not results)."""
    if not results_dir.is_dir():
        return []
    paths = sorted(results_dir.glob("*.json"))
    results = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    return sorted(results, key=lambda result: (result["date"], result["time"]))


def levels_label(levels: list[int]) -> str:
    """[1, 2] as "1–2", [3] as "3"."""
    return str(levels[0]) if len(levels) == 1 else f"{levels[0]}–{levels[-1]}"


def has_levels(metrics: dict[str, dict]) -> bool:
    """Whether a table of these metrics has a Levels column: any of them has hint levels."""
    return any("levels" in metric for metric in metrics.values())


def rate_and_mean(metric: dict) -> tuple[str, str]:
    """A metric's pass rate and mean score as table cells: "75%" and "0.80", or "—" for a
    metric that scored no case."""
    rate, mean = metric["pass_rate"], metric["mean_score"]
    return ("—" if rate is None else f"{rate:.0%}", "—" if mean is None else f"{mean:.2f}")


SUITES = ("tutor", "prep")
_NO_RUN = {
    "tutor": (
        "No tutor eval runs yet. `make evals-smoke` runs its 5 smoke cases; it prints the\n"
        "estimated cost and asks before it spends anything."
    ),
    "prep": (
        "No prep eval runs yet. `make evals-smoke SUITE=prep` runs its 2 smoke cases; it prints\n"
        "the estimated cost and asks before it spends anything."
    ),
}


def render_section(results: list[dict]) -> str:
    """The README section's Markdown, without the markers."""
    if not results:
        return (
            "No eval runs yet. `make evals-smoke` runs the tutor suite's 5 smoke cases and\n"
            "`make evals-smoke SUITE=prep` the prep suite's 2; each prints the estimated cost\n"
            "and asks before it spends anything."
        )
    parts = []
    for suite in SUITES:
        runs = [result for result in results if result["suite"] == suite]
        parts.append(_suite_part(suite, _shown(runs)) if runs else _NO_RUN[suite])
    lines = ["| Date | Suite | Run | Cases | Cost |", "|---|---|---|---|---|"]
    for result in reversed(results):
        run = "smoke" if result["smoke"] else "full"
        if _without_web(result):
            run += ", no web"
        if not result["complete"]:
            run += ", stopped"
        lines.append(
            f"| {result['date']} {result['time'][:5]} | {result['suite']} | {run} | "
            f"{result['cases']} | ${result['measured_cost_usd']:.2f} |"
        )
    parts.append("\n".join(lines))
    return "\n\n".join(parts)


def _shown(runs: list[dict]) -> dict:
    """The run a suite's part shows: its latest finished full run, else its latest finished
    smoke run, else (no run finished) its latest run."""
    finished = [result for result in runs if result["complete"]] or runs
    full = [result for result in finished if not result["smoke"]]
    return (full or finished)[-1]


def _without_web(result: dict) -> bool:
    """A full prep run with research skipped (--no-web); a smoke run always skips it."""
    return not result["smoke"] and result.get("web_search") is False


def _suite_part(suite: str, shown: dict) -> str:
    run_kind = "Smoke run" if shown["smoke"] else "Full run"
    if _without_web(shown):
        run_kind += " without web search"
    if shown["complete"]:
        run_kind += f" of {shown['cases']} cases"
    else:
        run_kind += f", stopped after {shown['cases']} cases,"
    counts = (
        f"judge `{shown['judge_model']}`, {shown['errors']} errors, "
        f"{shown['judge_errors']} judge errors, cost ${shown['measured_cost_usd']:.2f}."
    )
    if suite == "tutor":
        head = f"{run_kind} on {shown['date']}: tutor `{shown['model']}`, {counts}"
    else:
        head = (
            f"Prep evals, {run_kind.lower()} on {shown['date']}: app `{shown['model']}`, {counts}"
        )
    lines = [head, "", *_metric_table(shown["metrics"])]
    if suite == "tutor":
        guard = shown["guard"]
        lines += [
            "",
            (
                f"The leak guard sent {guard['retried']} first replies back and stripped code "
                f'from {guard["stripped"]}. "No solution code" scores the first reply, before '
                "the guard."
            ),
        ]
    return "\n".join(lines)


def _metric_table(metrics: dict[str, dict]) -> list[str]:
    """A row per metric, with a Levels column when the metrics have hint levels."""
    levels = has_levels(metrics)
    headings = ["Metric", *(["Levels"] if levels else []), "Cases", "Pass rate", "Mean score"]
    lines = ["| " + " | ".join(headings) + " |", "|" + "---|" * len(headings)]
    for name, metric in metrics.items():
        cells = [name, *([levels_label(metric["levels"])] if levels else [])]
        cells += [str(metric["cases"]), *rate_and_mean(metric)]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def update_readme(readme: Path, results_dir: Path) -> bool:
    """Replace what is between the markers with the section for these results. Returns
    whether the README changed."""
    text = readme.read_text(encoding="utf-8")
    start, end = text.find(START), text.find(END)
    if start < 0 or end < start:
        raise AEPError(
            f"{readme.name} has no {START} … {END} section.",
            hint="Put the two markers, each on its own line, where the eval results belong.",
        )
    section = render_section(load_results(results_dir))
    updated = f"{text[:start]}{START}\n{section}\n{text[end:]}"
    if updated == text:
        return False
    readme.write_text(updated, encoding="utf-8")
    return True


def main() -> int:
    try:
        changed = update_readme(README, RESULTS_DIR)
    except AEPError as error:
        print(error, error.hint or "", sep="\n")
        return 1
    print(f"{'Updated' if changed else 'Already up to date:'} the eval results in {README.name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
