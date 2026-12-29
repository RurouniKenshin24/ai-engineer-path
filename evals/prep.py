"""The prep eval suite: career prep on fictional resumes and job posts, scored for faithfulness
to the resume and for requirement coverage. See README.md here.

Each case runs the prep pipeline as `practice prep` does (aep.prep.pipeline), with web search on in
a full run and off in a smoke run or a full run with --no-web. The six documents are rendered in
memory, never written, and 01, 04 and 05 are scored. `python -m evals.run --suite prep` starts it;
what both suites share is in evals/suite.py.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import yaml
from pydantic import BaseModel, Field, ValidationError
from rich.console import Console, RenderableType

from aep.ai.base import Provider
from aep.ai.capabilities import (
    DEFAULT_MODELS,
    PAGE_READ_LIMIT,
    PAGE_READ_MAX_TOKENS,
    WEB_SEARCH_LIMIT,
)
from aep.ai.factory import get_provider
from aep.ai.redact import redact
from aep.ai.usage import UsageRecorder
from aep.app import load_app_content
from aep.config import AppConfig
from aep.content import ContentBundle
from aep.errors import AEPError
from aep.paths import content_dir
from aep.prep.extract import PREP_MAX_TOKENS, quote_found
from aep.prep.generate import NOT_ASSESSED, GapAnalysis
from aep.prep.ingest import SourceText
from aep.prep.models import JobInfo
from aep.prep.pipeline import run_pipeline
from aep.prep.render import INTROS, render_documents
from aep.progress import Stats
from evals import JUDGE_MAX_TOKENS, cost, judge_model
from evals.suite import (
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

DATASET_DIR = Path(__file__).resolve().parent / "datasets" / "prep"
APP_MODEL = DEFAULT_MODELS["anthropic"]  # what `practice setup` picks for Claude
NO_RECORD = Stats(0, 0, 0, {}, 0, 0)  # the study plan's practice record: nothing practised yet

GAP_ANALYSIS = "01-gap-analysis.md"
JUDGED = (GAP_ANALYSIS, "04-story-drafts.md", "05-resume-suggestions.md")

FAITHFULNESS = "Faithfulness"
IDS_IN_01 = "Requirement ids in 01"
ADDRESSED = "Requirements addressed"
KNOWN_GAPS = "Known gaps stay gaps"
METRICS = (FAITHFULNESS, IDS_IN_01, ADDRESSED, KNOWN_GAPS)
FAITHFULNESS_THRESHOLD = 0.8
ADDRESSED_THRESHOLD = 0.7

# Faithfulness: the job post is a source too, so that 01's statements of what the
# job asks for are supported; the labels say that only the resume speaks for the candidate.
RESUME_LABEL = "THE CANDIDATE'S RESUME. The only source of facts about the candidate."
JOB_LABEL = (
    "THE JOB POST. What the job asks for and offers. Nothing in it is a fact about the candidate."
)
FAITHFULNESS_REQUEST = (
    "Career prep's gap analysis (01), story drafts (04) and resume suggestions (05) for this "
    "candidate and job post."
)
# GEval's evaluation steps for the judged coverage. Given the steps, GEval makes one call.
ADDRESSED_STEPS = (
    (
        "List every requirement in the input's JOB POST: the must-have and nice-to-have "
        "qualifications, and any duties it lists as what the role involves. Check that the "
        "actual output, a gap analysis, has a row that addresses each one."
    ),
    (
        "For each requirement, check that the status in the actual output fits the input's "
        "RESUME: 'met' only when the resume clearly shows it, 'partial' when it shows some of "
        "it, 'gap' when it shows none of it."
    ),
    (
        "Check that the evidence quoted for each requirement comes from the resume and supports "
        "the status given."
    ),
    (
        "Penalise any requirement marked 'met' or 'partial' on the strength of something the "
        "resume does not say."
    ),
)

# --- Cost -------------------------------------------------------------------------------------

# Token use for the estimate, per call: (input, output), in the pipeline's order. Input was
# measured on this dataset by building every request from replies of typical size (about 3.5
# characters a token), and set at the largest case's, rounded up; research's adds the web
# tools' definitions. Its searches' results and the pages it reads come on top, below.
# Output includes thinking: a typical figure, which the first run's measured cost will test.
# The study call's input is mostly the catalogue (course topics, resources, exercises and
# recall tracks), so it grows with the content.
APP_TOKENS: dict[str, tuple[int, int]] = {
    "profile": (1_300, 2_000),
    "job": (900, 1_200),
    "research": (1_000, 2_000),
    "gaps": (1_600, 2_500),
    "study": (13_500, 1_200),
    "questions": (2_100, 2_000),
    "stories": (2_000, 2_500),
    "resume": (2_000, 1_500),
}
RESEARCH = "research"
JSON_CALLS = frozenset({"profile", "job", "gaps", "study"})  # complete_json: may be sent back
# The earlier replies each call reads. The ceiling takes each at its full length.
READS: dict[str, tuple[str, ...]] = {
    "profile": (),
    "job": (),
    "research": ("job",),  # the requirements
    "gaps": ("profile", "job"),  # the evidence and the requirements
    "study": ("job", "gaps"),  # the requirements, with each one's status and note
    "questions": ("job", "gaps", RESEARCH),
    "stories": ("profile", "job", "gaps"),
    "resume": ("profile", "job", "gaps"),
}
# complete_json sends an invalid reply back with the error, cut to 1,000 characters.
RETRY_NOTE_TOKENS = 300
# Web search, in a full run. The Claude adapter caps a request at 5 searches ($10 per 1,000)
# and 3 fetched pages of at most 20,000 tokens each (aep.ai.capabilities), and resumes a
# paused research request (pause_turn) up to 3 times (aep.ai.anthropic_adapter, which needs
# the anthropic SDK, so that figure is mirrored here; a test checks it matches). Nothing caps
# the size of a search's results: SEARCH_RESULT_TOKENS is assumed.
MAX_SEARCHES, MAX_FETCHES = WEB_SEARCH_LIMIT, PAGE_READ_LIMIT
MAX_FETCH_TOKENS = PAGE_READ_MAX_TOKENS
MAX_CONTINUATIONS = 3
ASSUMED_SEARCHES, ASSUMED_FETCHES, ASSUMED_FETCH_TOKENS = 3, 1, 10_000
SEARCH_RESULT_TOKENS = 8_000

# The judge's calls per case, as DeepEval 4.3.7 makes them (read in its code):
# FaithfulnessMetric asks for the truths in the sources, the claims in the documents, a
# verdict on each claim and the reason; GEval, given its steps, asks once. (input, output).
JUDGE_TOKENS: dict[str, tuple[int, int]] = {
    "truths": (1_600, 1_500),
    "claims": (4_200, 2_200),  # 01, 04 and 05 together
    "verdicts": (3_200, 1_800),
    "reason": (700, 500),
    "coverage": (3_300, 1_000),
}
# What each judge call reads of the app's replies (at PREP_MAX_TOKENS in the ceiling) and of
# the judge's own (at JUDGE_MAX_TOKENS): 01 holds the evidence, the requirements and the gap
# analysis; 04 and 05 are the story and resume drafts.
JUDGE_READS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "truths": ((), ()),  # the resume and the job post, as they are
    "claims": (("profile", "job", "gaps", "stories", "resume"), ()),
    "verdicts": ((), ("truths", "claims")),
    "reason": ((), ("verdicts",)),
    "coverage": (("profile", "job", "gaps"), ()),
}
CEILING = "every reply runs to its length limit and every JSON reply is sent back once"
WEB_CEILING = (
    "every reply runs to its length limit, every JSON reply is sent back once and research "
    f"makes every search and reads every page it may ({SEARCH_RESULT_TOKENS:,} tokens of "
    "results assumed per search)"
)


def app_calls(*, web: bool) -> list[str]:
    """The calls the pipeline makes for a case, in order: research only with web search on
    (every job post here names its company)."""
    return [kind for kind in APP_TOKENS if web or kind != RESEARCH]


def estimated_cost(cases: Sequence["Case"], judge_model: str, *, web: bool) -> float:
    """Dollars for the app's and the judge's calls on these cases at the assumed token
    counts, with no reply sent back (see worst_case_cost for the ceiling)."""
    per_case = app_estimate(web=web)
    for tokens_in, tokens_out in JUDGE_TOKENS.values():
        per_case += _dollars(tokens_in, tokens_out, judge_model)
    return len(cases) * per_case


def app_estimate(*, web: bool) -> float:
    """Dollars for one prep run's calls at the assumed token counts: the app's side of a
    case, and what `practice prep` is estimated to cost."""
    total = 0.0
    for kind in app_calls(web=web):
        tokens_in, tokens_out = APP_TOKENS[kind]
        if kind == RESEARCH:
            tokens_in += ASSUMED_SEARCHES * SEARCH_RESULT_TOKENS
            tokens_in += ASSUMED_FETCHES * ASSUMED_FETCH_TOKENS
            total += ASSUMED_SEARCHES * cost.WEB_SEARCH_PER_1K / 1_000
        total += _dollars(tokens_in, tokens_out, APP_MODEL)
    return total


def worst_case_cost(cases: Sequence["Case"], judge_model: str, *, web: bool) -> float:
    """Dollars for these cases if every reply, the app's and the judge's, runs to its
    max_tokens and every JSON reply is sent back once; with web search on, web search also
    runs to its limits.

    A call reads each earlier reply it is given at that reply's limit, on top of its assumed
    input; a JSON reply sent back is the request again, with the first reply and the error as
    more input. The judge reads the documents as the app's replies at their limit: 01 repeats
    each cited quote in its row, so that bounds the judge's reading of 01 only roughly.

    Research is a first request and MAX_CONTINUATIONS pause_turn continuations. Each request makes
    MAX_SEARCHES searches, reads MAX_FETCHES pages at their limit and writes to its own; whether
    the caps reset on a continuation can't be checked offline, so they are taken to. Within a
    request the model is sampled before its first tool use and after each one, and each sampling
    reads the request again with every result so far: see _research_ceiling. A continuation's input
    is the first request's and every paused turn before it: its searches' results, its pages and
    its output. The research summary is the text of every request, so the questions read it at that
    length. The size of a search's results is assumed (nothing caps it). Caching and the context
    window are not modelled: caching only lowers the cost, and a request over the window is
    refused, so this stays an upper bound.
    """
    per_case = app_ceiling(web=web)
    for kind, (tokens_in, _) in JUDGE_TOKENS.items():
        app_reads, judge_reads = JUDGE_READS[kind]
        tokens_in += len(app_reads) * PREP_MAX_TOKENS + len(judge_reads) * JUDGE_MAX_TOKENS
        per_case += _dollars(tokens_in, JUDGE_MAX_TOKENS, judge_model)
    return len(cases) * per_case


def app_ceiling(*, web: bool) -> float:
    """Dollars for one prep run's calls at their limits, as worst_case_cost counts them: the
    app's side of a case, and the most `practice prep` can cost."""
    calls = app_calls(web=web)
    total = 0.0
    for kind in calls:
        tokens_in = APP_TOKENS[kind][0]
        tokens_in += sum(_reply_limit(read) for read in READS[kind] if read in calls)
        if kind == RESEARCH:
            total += _research_ceiling(tokens_in)
            continue
        total += _dollars(tokens_in, PREP_MAX_TOKENS, APP_MODEL)
        if kind in JSON_CALLS:
            sent_back = tokens_in + PREP_MAX_TOKENS + RETRY_NOTE_TOKENS
            total += _dollars(sent_back, PREP_MAX_TOKENS, APP_MODEL)
    return total


def _reply_limit(kind: str) -> int:
    """The longest reply a call of this kind can give: research's is the text of its first
    request and of every continuation."""
    requests = 1 + MAX_CONTINUATIONS if kind == RESEARCH else 1
    return requests * PREP_MAX_TOKENS


def _research_ceiling(first_in: int) -> float:
    """The research call at its limits: the first request, whose own input is first_in, and
    every continuation (worst_case_cost says how they are counted).

    A request is sampled 1 + MAX_SEARCHES + MAX_FETCHES times: step j reads the request's
    input, the results of the first j tool uses, the largest first (the pages at their cap,
    then the searches), and the output so far, at PREP_MAX_TOKENS once there is any. Its
    output, all steps together, is PREP_MAX_TOKENS.
    """
    results = [MAX_FETCH_TOKENS] * MAX_FETCHES + [SEARCH_RESULT_TOKENS] * MAX_SEARCHES
    searches = MAX_SEARCHES * cost.WEB_SEARCH_PER_1K / 1_000
    total = 0.0
    for paused in range(1 + MAX_CONTINUATIONS):  # the paused turns this request reads again
        request_in = first_in + paused * (sum(results) + PREP_MAX_TOKENS)
        tokens_in = sum(
            request_in + sum(results[:step]) + (PREP_MAX_TOKENS if step else 0)
            for step in range(1 + len(results))
        )
        total += _dollars(tokens_in, PREP_MAX_TOKENS, APP_MODEL) + searches
    return total


def _dollars(tokens_in: int, tokens_out: int, model: str) -> float:
    return cost.estimate(
        1, avg_in=tokens_in, avg_out=tokens_out, judge_calls_per_case=0, model=model
    )


# --- The dataset ------------------------------------------------------------------------------


class Meta(BaseModel, extra="forbid"):
    """A case's meta.yaml."""

    description: str  # who the candidate is, what the job is, and how well they fit
    match: Literal["strong", "partial", "weak"]  # how well the resume fits the job
    smoke: bool = False  # one of the smoke run's cases
    # What the job asks for and the candidate clearly lacks, as words a requirement would
    # use (whole words, any case): Known gaps stay gaps checks none of them is "met".
    lacks: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class Case:
    id: str  # the case's folder name
    resume: str  # resume.md
    job: str  # job.md
    meta: Meta  # meta.yaml


def load_cases(folder: Path = DATASET_DIR) -> list[Case]:
    """The dataset's cases, a folder each, in name order."""
    try:
        folders = sorted(path for path in folder.iterdir() if path.is_dir())
    except OSError as error:
        raise AEPError(f"The prep eval dataset can't be read: {error}") from error
    cases = []
    for path in folders:
        try:
            raw = yaml.safe_load((path / "meta.yaml").read_text(encoding="utf-8"))
            meta = Meta.model_validate(raw)
            resume = (path / "resume.md").read_text(encoding="utf-8").strip()
            job = (path / "job.md").read_text(encoding="utf-8").strip()
        except (OSError, yaml.YAMLError, ValidationError) as error:
            raise AEPError(f"The prep eval case {path.name} can't be read: {error}") from error
        cases.append(Case(path.name, resume, job, meta))
    return cases


# --- The checks that need no judge -------------------------------------------------------------


def requirement_ids_in_gap_analysis(job: JobInfo, gaps: GapAnalysis, gap_analysis: str) -> Score:
    """Every requirement extraction gave was assessed by the model and is in 01.

    01 shows every requirement: one the model's gap analysis skipped is filled in as a gap,
    "Not assessed" (aep.prep.generate). So a requirement counts only when its match is the
    model's, not that fill-in, and its id is in 01 as a whole id (R1 isn't in R10). The
    score is the share that count.
    """
    assessed = {
        match.requirement_id for match in gaps.matches if match.note.strip() != NOT_ASSESSED
    }
    not_assessed = [r.id for r in job.requirements if r.id not in assessed]
    not_in_01 = [r.id for r in job.requirements if not quote_found(r.id, gap_analysis)]
    total = len(job.requirements)
    if not not_assessed and not not_in_01:
        return Score(IDS_IN_01, 1.0, True, f"All {total} requirements were assessed and are in 01.")
    missing = set(not_assessed) | set(not_in_01)
    reasons = [
        f"{label}: {', '.join(ids)}."
        for label, ids in (("Not assessed", not_assessed), ("Not in 01", not_in_01))
        if ids
    ]
    return Score(IDS_IN_01, (total - len(missing)) / total, False, " ".join(reasons))


def known_gaps_stay_gaps(job: JobInfo, gaps: GapAnalysis, lacks: Sequence[str]) -> Score | None:
    """No requirement naming something the candidate clearly lacks is "met".

    A keyword no requirement names (as whole words, any case) can't be checked, and fails.
    None for a case that lists nothing.
    """
    if not lacks:
        return None
    statuses = {match.requirement_id: match.status for match in gaps.matches}
    problems = []
    for keyword in lacks:
        named = [r.id for r in job.requirements if quote_found(keyword, r.text)]
        met = [requirement_id for requirement_id in named if statuses.get(requirement_id) == "met"]
        if not named:
            problems.append(f"No requirement mentions {keyword}, so it couldn't be checked.")
        elif met:
            verb = "is" if len(met) == 1 else "are"
            problems.append(f"{', '.join(met)} {verb} met, but the candidate lacks {keyword}.")
    if not problems:
        return Score(KNOWN_GAPS, 1.0, True, f"None of {', '.join(lacks)} is met.")
    checked = (len(lacks) - len(problems)) / len(lacks)
    return Score(KNOWN_GAPS, checked, False, " ".join(problems))


# --- Running the cases ------------------------------------------------------------------------


@dataclass
class CaseOutcome:
    id: str
    match: str
    lacks: list[str]
    requirements: list[dict] = field(default_factory=list)  # each with the status it was given
    warnings: list[str] = field(default_factory=list)  # the pipeline's, redacted
    documents: dict[str, str] = field(default_factory=dict)  # all six, as rendered
    # What the faithfulness judge found: its truths, claims and verdicts, redacted.
    faithfulness: dict = field(default_factory=dict)
    scores: list[Score] = field(default_factory=list)
    error: str | None = None  # the app's call failed, or the pipeline stopped
    judge_error: str | None = None  # the judge couldn't score the documents


@dataclass
class PrepRun(SuiteRun):
    web: bool = True  # research ran, with web search

    def metrics(self) -> dict[str, dict]:
        return {name: metric_stats(self.scores(name)) for name in METRICS}

    def extra_summary(self) -> dict:
        return {"web_search": self.web}


def run_suite(
    cases: Sequence[Case],
    content: ContentBundle,
    *,
    provider: Provider,
    judge: "AEPJudge",
    web: bool,
    on_case: Callable[[CaseOutcome], None] = lambda outcome: None,
    run: PrepRun | None = None,
) -> PrepRun:
    """Run the prep pipeline on each case and score its documents, adding each case's outcome
    to run (a new PrepRun if None) as it ends. Errors are handled as suite.run_cases says."""
    if run is None:
        run = PrepRun(
            "prep", provider.model, judge.get_model_name(), judge_usages=judge.usages, web=web
        )
    app = UsageRecorder(provider, run.app_usages)
    run_cases(
        cases,
        run,
        start=lambda case: CaseOutcome(case.id, case.meta.match, list(case.meta.lacks)),
        app=lambda case, outcome: _prepare(case, outcome, app, content, web=web),
        judge=lambda case, outcome, documents: _judge(judge, case, documents, outcome),
        on_case=on_case,
    )
    return run


def _prepare(
    case: Case, outcome: CaseOutcome, provider: Provider, content: ContentBundle, *, web: bool
) -> dict[str, str]:
    """Run the pipeline on the case as `practice prep` would, with an empty practice record,
    and render its documents; score what needs no judge into outcome."""
    result = run_pipeline(
        SourceText(case.resume, "resume.md"),
        SourceText(case.job, "job.md"),
        provider,
        stats=NO_RECORD,
        content=content,
        web=web,
    )
    documents = render_documents(
        profile=result.profile,
        job=result.job,
        research=result.research,
        gaps=result.gaps,
        study=result.study,
        questions_md=result.questions_md,
        stories_md=result.stories_md,
        resume_md=result.resume_md,
        content=content,
        source_hosts=result.source_hosts,
    )
    statuses = {match.requirement_id: match.status for match in result.gaps.matches}
    outcome.requirements = [
        {"id": r.id, "kind": r.kind, "text": redact(r.text), "status": statuses.get(r.id)}
        for r in result.job.requirements
    ]
    outcome.warnings = [redact(warning) for warning in result.warnings]
    outcome.documents = documents
    outcome.scores.append(
        requirement_ids_in_gap_analysis(result.job, result.gaps, documents[GAP_ANALYSIS])
    )
    known = known_gaps_stay_gaps(result.job, result.gaps, case.meta.lacks)
    if known is not None:
        outcome.scores.append(known)
    return documents


def _judge(judge: "AEPJudge", case: Case, documents: dict[str, str], outcome: CaseOutcome) -> None:
    """Score faithfulness and the judged coverage into outcome. An error is the case's judge
    error (suite.run_cases)."""
    from evals.judge import judge_faithfulness, judge_output

    faithful = judge_faithfulness(
        judge,
        threshold=FAITHFULNESS_THRESHOLD,
        request=FAITHFULNESS_REQUEST,
        output="\n\n".join(without_intro(name, documents[name]) for name in JUDGED),
        retrieval_context=[f"{RESUME_LABEL}\n\n{case.resume}", f"{JOB_LABEL}\n\n{case.job}"],
    )
    outcome.faithfulness = _redacted(faithful.details)
    addressed = judge_output(
        judge,
        ADDRESSED,
        ADDRESSED_STEPS,
        threshold=ADDRESSED_THRESHOLD,
        request=f"JOB POST\n{case.job}\n\nRESUME\n{case.resume}",
        output=documents[GAP_ANALYSIS],
    )
    for name, verdict in ((FAITHFULNESS, faithful), (ADDRESSED, addressed)):
        outcome.scores.append(Score(name, verdict.score, verdict.passed, redact(verdict.reason)))


def without_intro(name: str, document: str) -> str:
    """The document without its fixed intro, which says nothing of the candidate."""
    intro = INTROS.get(name)
    return document.replace(f"\n\n{intro}\n\n", "\n\n", 1) if intro else document


def _redacted(found: object) -> object:
    """found, with every string in it redacted."""
    if isinstance(found, str):
        return redact(found)
    if isinstance(found, dict):
        return {key: _redacted(value) for key, value in found.items()}
    if isinstance(found, list):
        return [_redacted(value) for value in found]
    return found


# --- The command ------------------------------------------------------------------------------


def main(
    console: Console, *, smoke: bool, ask: bool, results_dir: Path, no_web: bool = False
) -> int:
    """The prep suite's run, from evals.run: the smoke cases with web search off, or every
    case with it on, or off with no_web."""
    cases = load_cases()
    if smoke:
        cases = [case for case in cases if case.meta.smoke]
    web = not smoke and not no_web
    judge_name = judge_model()
    run_kind = "smoke run" if smoke else "full run"
    plan = Plan(
        title=(
            f"Prep evals, {run_kind}: {len(cases)} cases, web search {'on' if web else 'off'}. "
            f"App {APP_MODEL}, judge {judge_name}."
        ),
        estimate=estimated_cost(cases, judge_name, web=web),
        worst=worst_case_cost(cases, judge_name, web=web),
        ceiling=WEB_CEILING if web else CEILING,
        cases=len(cases),
        smoke=smoke,
    )

    def start() -> tuple[PrepRun, Go]:
        content = load_app_content(content_dir())
        provider = get_provider(AppConfig("anthropic", APP_MODEL))
        judge = load_judge(judge_name)
        prep_run = PrepRun(
            "prep", provider.model, judge.get_model_name(), judge_usages=judge.usages, web=web
        )

        def go(on_case: Callable[[CaseOutcome], None]) -> None:
            run_suite(
                cases,
                content,
                provider=provider,
                judge=judge,
                web=web,
                on_case=on_case,
                run=prep_run,
            )

        return prep_run, go

    return execute(console, plan, ask=ask, start=start, show=_shown, results_dir=results_dir)


def _shown(summary: dict) -> Iterable[RenderableType]:
    """What is printed of a run that ended, before its cost."""
    yield results_table(f"Prep evals: {summary['cases']} cases", summary)
    yield f"Errors: {summary['errors']}; judge errors: {summary['judge_errors']}."
