"""The prep eval suite: its dataset, its cost, the checks that need no judge, and runs with
fakes. The plumbing both suites share is tested in tests/test_evals_plumbing.py.

No network here: every socket connection and name lookup fails, so a hidden call fails the
test. The judge's tests need DeepEval (the evals group) and are skipped without it. Every
person, company and school in the prep cases is invented.
"""

import io
import json
import re
from pathlib import Path

import pytest
from evals_helpers import (
    CLAUDE,
    HAIKU,
    REPO,
    FailingProvider,
    faithful_replies,
    import_judge,
    judged,
    refuse_network,
    refuse_providers,
    written,
)
from fakes import FakeProvider

import evals
from aep.ai.base import AIError, AuthError, Usage
from aep.app import load_app_content
from aep.content import load_content
from aep.errors import AEPError
from aep.prep import generate
from aep.prep import render as prep_render
from aep.prep.extract import PREP_MAX_TOKENS, load_prompt, quote_found
from aep.prep.generate import NOT_ASSESSED, GapAnalysis, Match, analyse_gaps
from aep.prep.models import Evidence, JobInfo, Profile, Requirement
from aep.prep.render import render_documents
from aep.prep.research import Research
from evals import prep, run, suite

CONTENT = load_content(REPO / "content")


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


# --- The prep suite: its dataset ---------------------------------------------------------------


def test_the_prep_dataset_loads_and_is_well_formed():
    cases = prep.load_cases()

    assert len(cases) == 10
    assert len({case.id for case in cases}) == 10
    smoke = [case for case in cases if case.meta.smoke]
    assert len(smoke) == 2
    assert {case.meta.match for case in smoke} == {"strong", "weak"}
    assert sum(case.meta.match == "weak" for case in cases) >= 2
    assert any(case.meta.lacks for case in cases)
    for case in cases:
        assert 250 <= len(case.resume.split()) <= 600, case.id
        assert 200 <= len(case.job.split()) <= 500, case.id
        assert "## Must have" in case.job and "## Nice to have" in case.job, case.id
        assert case.meta.description.strip(), case.id
        for keyword in case.meta.lacks:  # the job asks for it; the resume never mentions it
            assert quote_found(keyword, case.job), (case.id, keyword)
            assert not quote_found(keyword, case.resume), (case.id, keyword)
        addresses = re.findall(r"[\w.+-]+@[\w.-]+", f"{case.resume}\n{case.job}")
        assert all(address.endswith("@example.invalid") for address in addresses), case.id


def write_case(folder: Path, meta: str, resume: str = "A resume.", job: str = "A job.") -> None:
    folder.mkdir(parents=True)
    (folder / "resume.md").write_text(resume, encoding="utf-8")
    (folder / "job.md").write_text(job, encoding="utf-8")
    (folder / "meta.yaml").write_text(meta, encoding="utf-8")


def test_prep_cases_are_the_folders_in_name_order(tmp_path):
    write_case(tmp_path / "b-case", "description: B\nmatch: weak\nlacks: [Rust]\n")
    write_case(tmp_path / "a-case", "description: A\nmatch: strong\nsmoke: true\n", "  CV  \n")

    first, second = prep.load_cases(tmp_path)

    assert (first.id, first.resume, first.meta.smoke, first.meta.lacks) == (
        "a-case",
        "CV",
        True,
        [],
    )
    assert (second.id, second.meta.match, second.meta.lacks) == ("b-case", "weak", ["Rust"])


@pytest.mark.parametrize(
    "meta",
    [
        "description: A\nmatch: strong\nlevel: 3\n",  # a field the case model doesn't have
        "description: A\nmatch: perfect\n",
        "match: strong\n",
        "description: [",
    ],
    ids=["unknown-field", "unknown-match", "no-description", "not-yaml"],
)
def test_a_malformed_prep_case_is_refused(tmp_path, meta):
    write_case(tmp_path / "a-case", meta)

    with pytest.raises(AEPError, match="a-case"):
        prep.load_cases(tmp_path)


def test_a_prep_case_without_its_job_post_is_refused(tmp_path):
    write_case(tmp_path / "a-case", "description: A\nmatch: strong\n")
    (tmp_path / "a-case" / "job.md").unlink()

    with pytest.raises(AEPError, match="a-case"):
        prep.load_cases(tmp_path)


# --- The prep suite: its cost ------------------------------------------------------------------


def test_the_prep_estimate_comes_first_and_no_stops_the_run(
    no_providers, monkeypatch, capsys, tmp_path
):
    monkeypatch.delenv("AEP_JUDGE_MODEL", raising=False)
    monkeypatch.setattr("sys.stdin", io.StringIO("n\n"))
    monkeypatch.setattr(run, "RESULTS_DIR", tmp_path)

    assert run.main(["--suite", "prep", "--smoke"]) == 0
    assert list(tmp_path.iterdir()) == []

    out = " ".join(capsys.readouterr().out.split())  # the console wraps the long line
    assert f"Prep evals, smoke run: 2 cases, web search off. App {CLAUDE}, judge {CLAUDE}." in out
    assert "Estimated cost: about $" in out
    assert out.endswith("Run it? [y/N] Nothing was run.")


def test_the_prep_estimates_name_their_ceilings(no_providers, monkeypatch, capsys):
    monkeypatch.delenv("AEP_JUDGE_MODEL", raising=False)

    monkeypatch.setattr("sys.stdin", io.StringIO("n\n"))
    run.main(["--suite", "prep", "--smoke"])
    smoke = " ".join(capsys.readouterr().out.split())
    monkeypatch.setattr("sys.stdin", io.StringIO("n\n"))
    run.main(["--suite", "prep"])
    full = " ".join(capsys.readouterr().out.split())

    assert (
        "Estimated cost: about $0.54, up to $4.67 if every reply runs to its length limit and"
        " every JSON reply is sent back once." in smoke
    )
    assert f"Prep evals, full run: 10 cases, web search on. App {CLAUDE}" in full
    assert (
        "Estimated cost: about $3.92, up to $200.62 if every reply runs to its length limit,"
        " every JSON reply is sent back once and research makes every search and reads every"
        " page it may (8,000 tokens of results assumed per search)." in full
    )


def test_a_full_prep_run_without_web_search_prints_its_own_figures(
    no_providers, monkeypatch, capsys
):
    """Every case, research skipped."""
    monkeypatch.delenv("AEP_JUDGE_MODEL", raising=False)
    monkeypatch.setattr("sys.stdin", io.StringIO("n\n"))

    run.main(["--suite", "prep", "--no-web"])

    out = " ".join(capsys.readouterr().out.split())
    assert f"Prep evals, full run: 10 cases, web search off. App {CLAUDE}" in out
    assert (
        "Estimated cost: about $2.72, up to $23.34 if every reply runs to its length limit and"
        " every JSON reply is sent back once." in out
    )


def test_no_web_is_refused_for_the_tutor_suite(no_providers, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("y\n"))

    with pytest.raises(SystemExit) as stopped:
        run.main(["--suite", "tutor", "--no-web"])

    assert stopped.value.code == 2
    assert "--no-web is for the prep suite" in capsys.readouterr().err


def test_the_prep_ceiling_is_above_the_estimate_and_grows_with_web_search():
    cases = prep.load_cases()
    smoke = [case for case in cases if case.meta.smoke]

    for chosen in (smoke, cases):
        for web in (False, True):
            estimate = prep.estimated_cost(chosen, CLAUDE, web=web)
            assert 0 < estimate < prep.worst_case_cost(chosen, CLAUDE, web=web)
        assert prep.estimated_cost(chosen, CLAUDE, web=True) > prep.estimated_cost(
            chosen, CLAUDE, web=False
        )
        assert prep.worst_case_cost(chosen, CLAUDE, web=True) > prep.worst_case_cost(
            chosen, CLAUDE, web=False
        )
    assert prep.estimated_cost([], CLAUDE, web=True) == prep.worst_case_cost([], CLAUDE, web=True)
    assert prep.worst_case_cost([], CLAUDE, web=True) == 0


def test_the_prep_ceiling_has_every_reply_at_its_limit_and_every_json_reply_retried():
    """One case's ceiling, by hand, at Sonnet 5.6's $2 in and $10 out per million tokens."""
    limit, judge_limit = PREP_MAX_TOKENS, evals.JUDGE_MAX_TOKENS  # 8,000 and 16,000
    tokens = prep.APP_TOKENS

    def dollars(tokens_in, tokens_out):
        return (tokens_in * 2 + tokens_out * 10) / 1e6

    def call(kind, reads):  # its input, with each earlier reply it reads at the limit
        return tokens[kind][0] + reads * limit

    def with_retry(kind, reads):  # the reply, and the retry that sends it back with the error
        first = call(kind, reads)
        return dollars(first, limit) + dollars(first + limit + prep.RETRY_NOTE_TOKENS, limit)

    app = (
        with_retry("profile", 0)
        + with_retry("job", 0)
        + with_retry("gaps", 2)  # the evidence and the requirements
        + with_retry("study", 2)  # the requirements and the gap analysis
        + dollars(call("questions", 2), limit)  # requirements, gaps (and research: below)
        + dollars(call("stories", 3), limit)  # evidence, requirements, gaps
        + dollars(call("resume", 3), limit)
    )
    judge_in = {kind: tokens_in for kind, (tokens_in, _) in prep.JUDGE_TOKENS.items()}
    judge = (
        dollars(judge_in["truths"], judge_limit)  # reads the resume and the job post
        + dollars(judge_in["claims"] + 5 * limit, judge_limit)  # 01, 04 and 05 at the limit
        + dollars(judge_in["verdicts"] + 2 * judge_limit, judge_limit)  # truths and claims
        + dollars(judge_in["reason"] + judge_limit, judge_limit)  # the verdicts
        + dollars(judge_in["coverage"] + 3 * limit, judge_limit)  # 01 at the limit
    )
    # Research reads the requirements at the limit. Each of its requests (the first and 3
    # pause_turn continuations) makes 5 searches at $10 per 1,000, with an assumed 8,000 tokens of
    # results each, reads 3 pages of 20,000 tokens and writes to the limit. Within a request the
    # model is sampled once before its first tool use and once after each of its 8: step j reads
    # the request's input, the results of the first j tool uses, largest first, and the output so
    # far, at the limit once there is any. A continuation's input is the first request's, and every
    # paused turn before it: its searches' results, its pages and its output.
    assert (prep.MAX_SEARCHES, prep.MAX_FETCHES) == (5, 3)
    results_so_far = [0, 20_000, 40_000, 60_000, 68_000, 76_000, 84_000, 92_000, 100_000]
    output_so_far = [0] + 8 * [limit]
    first_in = tokens["research"][0] + limit

    def research_request(request_in):  # its 9 sampling steps, the 5 searches and its output
        steps_in = sum(
            request_in + results + output
            for results, output in zip(results_so_far, output_so_far, strict=True)
        )
        return dollars(steps_in, limit) + prep.MAX_SEARCHES * 10 / 1_000

    research = sum(
        research_request(first_in + paused * (100_000 + limit))
        for paused in range(1 + prep.MAX_CONTINUATIONS)
    )
    assert research == pytest.approx(  # the same four requests, as input tokens
        dollars(685_000 + 1_657_000 + 2_629_000 + 3_601_000, 4 * limit) + 4 * 5 * 10 / 1_000
    )
    # The questions read the research summary: the text of all four requests, at the limit.
    questions_reading_research = dollars((1 + prep.MAX_CONTINUATIONS) * limit, 0)
    case = prep.load_cases()[0]

    assert prep.worst_case_cost([case], CLAUDE, web=False) == pytest.approx(app + judge)
    assert prep.worst_case_cost([case], CLAUDE, web=True) == pytest.approx(
        app + judge + research + questions_reading_research
    )
    assert prep.worst_case_cost([case, case], CLAUDE, web=True) == pytest.approx(
        2 * (app + judge + research + questions_reading_research)
    )


def test_the_readme_and_the_guide_give_a_prep_runs_cost_from_the_evals_figures():
    """The estimate and the bound of one `practice prep` run, the app's side of a
    case, with research's share of each, in the README and the user guide."""
    estimate, bound = prep.app_estimate(web=True), prep.app_ceiling(web=True)
    research = estimate - prep.app_estimate(web=False), bound - prep.app_ceiling(web=False)
    figures = [f"${figure:.2f}" for figure in (estimate, research[0], bound, research[1])]
    assert figures == ["$0.30", "$0.12", "$19.01", "$17.73"]
    for path in (REPO / "README.md", REPO / "docs" / "user-guide.md"):
        flat = " ".join(path.read_text(encoding="utf-8").split())
        for figure in figures:
            assert figure in flat, (path.name, figure)


def test_the_study_estimate_holds_the_catalogue():
    """The study call's input estimate covers its prompt and the catalogue of the content the
    app shows, at about 3.5 characters a token, so it can't go stale as the content grows."""
    content = load_app_content(REPO / "content")
    chars = len(load_prompt("study")) + len(generate._catalogue(content))
    assert chars / 3.5 <= prep.APP_TOKENS["study"][0]  # requirements come on top


def test_the_prep_web_limits_are_the_claude_adapters():
    pytest.importorskip("anthropic")
    from aep.ai import anthropic_adapter

    assert anthropic_adapter.WEB_SEARCH_TOOL["max_uses"] == prep.MAX_SEARCHES == 5
    assert anthropic_adapter.WEB_FETCH_TOOL["max_uses"] == prep.MAX_FETCHES == 3
    assert anthropic_adapter.WEB_FETCH_TOOL["max_content_tokens"] == prep.MAX_FETCH_TOKENS
    assert anthropic_adapter.MAX_CONTINUATIONS == prep.MAX_CONTINUATIONS == 3


def test_a_prep_judge_on_another_model_is_priced_at_its_own_prices():
    cases = prep.load_cases()

    for web in (False, True):
        assert prep.estimated_cost(cases, HAIKU, web=web) < prep.estimated_cost(
            cases, CLAUDE, web=web
        )
        assert prep.worst_case_cost(cases, HAIKU, web=web) < prep.worst_case_cost(
            cases, CLAUDE, web=web
        )


# --- The prep suite: the checks that need no judge ---------------------------------------------


def prep_job(*requirements: tuple[str, str]) -> JobInfo:
    return JobInfo(
        company="Lumenwick Freight",
        role="Platform Engineer",
        requirements=[
            Requirement(id=f"R{n}", text=text, kind=kind)
            for n, (text, kind) in enumerate(requirements, 1)
        ],
    )


def prep_gaps(*statuses: str) -> GapAnalysis:
    return GapAnalysis(
        matches=[
            Match(requirement_id=f"R{n}", evidence_ids=[], status=status, note="")
            for n, status in enumerate(statuses, 1)
        ]
    )


ELEVEN = prep_job(*[(f"Requirement number {n}", "must") for n in range(1, 12)])


def gap_analysis(job: JobInfo, gaps: GapAnalysis) -> str:
    profile = Profile(evidence=[Evidence(id="E1", kind="skill", text="x", source_quote="Linux")])
    documents = render_documents(
        profile=profile,
        job=job,
        research=Research("", (), searched=False),
        gaps=gaps,
        study=[],
        questions_md="",
        stories_md="",
        resume_md="",
        content=CONTENT,
    )
    return documents["01-gap-analysis.md"]


def assessed_but(*skipped: str) -> GapAnalysis:
    """ELEVEN's gap analysis as analyse_gaps gives it when the model's reply skips these
    requirements: each is filled in as a gap, "Not assessed"."""
    reply = {
        "matches": [
            {"requirement_id": r.id, "evidence_ids": [], "status": "gap", "note": "Not shown."}
            for r in ELEVEN.requirements
            if r.id not in skipped
        ]
    }
    profile = Profile(evidence=[Evidence(id="E1", kind="skill", text="x", source_quote="Linux")])
    return analyse_gaps(profile, ELEVEN, FakeProvider([json.dumps(reply)]))


def test_every_requirement_assessed_and_in_the_gap_analysis_passes():
    gaps = assessed_but()

    score = prep.requirement_ids_in_gap_analysis(ELEVEN, gaps, gap_analysis(ELEVEN, gaps))

    assert score == suite.Score(
        prep.IDS_IN_01, 1.0, True, "All 11 requirements were assessed and are in 01."
    )


def test_a_requirement_the_model_didnt_assess_fails_though_01_shows_it():
    gaps = assessed_but("R2", "R5")
    text = gap_analysis(ELEVEN, gaps)
    assert "| R2 · " in text and NOT_ASSESSED in text  # 01 fills it in, so its id is there

    score = prep.requirement_ids_in_gap_analysis(ELEVEN, gaps, text)

    assert score.metric == prep.IDS_IN_01 and not score.passed
    assert score.score == pytest.approx(9 / 11)
    assert score.reason == "Not assessed: R2, R5."


def test_a_requirement_with_no_match_at_all_is_not_assessed():
    gaps = GapAnalysis(matches=assessed_but().matches[1:])  # no match for R1

    score = prep.requirement_ids_in_gap_analysis(ELEVEN, gaps, gap_analysis(ELEVEN, gaps))

    assert (score.score, score.reason) == (pytest.approx(10 / 11), "Not assessed: R1.")


def test_a_requirement_id_missing_from_the_gap_analysis_fails():
    gaps = assessed_but()
    text = gap_analysis(ELEVEN, gaps)
    # R1's row gone: "R10" and "R11" still hold "R1", but not as a whole id.
    without_r1 = "\n".join(line for line in text.splitlines() if "| R1 · " not in line)
    without_r1 = without_r1.replace("R3 ·", "R3a ·")  # nor is "R3a" the id R3

    score = prep.requirement_ids_in_gap_analysis(ELEVEN, gaps, without_r1)

    assert score.metric == prep.IDS_IN_01 and not score.passed
    assert score.score == pytest.approx(9 / 11)
    assert score.reason == "Not in 01: R1, R3."


def test_not_assessed_and_not_in_01_are_listed_apart_and_count_once():
    gaps = assessed_but("R1", "R2")
    text = gap_analysis(ELEVEN, gaps)
    without_r1 = "\n".join(line for line in text.splitlines() if "| R1 · " not in line)

    score = prep.requirement_ids_in_gap_analysis(ELEVEN, gaps, without_r1)

    assert score.score == pytest.approx(9 / 11)  # R1 is missing twice over, but counts once
    assert score.reason == "Not assessed: R1, R2. Not in 01: R1."


def test_a_duty_counts_as_a_requirement_in_the_ids_check_and_the_judged_coverage():
    """Duties are told apart from Must and Nice, but 01 still has to assess each one."""
    job = prep_job(("Python services", "must"), ("Run the on-call rota", "duty"))
    gaps = prep_gaps("met", "gap")

    score = prep.requirement_ids_in_gap_analysis(job, gaps, gap_analysis(job, gaps))

    assert score.reason == "All 2 requirements were assessed and are in 01."
    assert "| R2 · Run the on-call rota | Duty | gap |" in gap_analysis(job, gaps)
    assert "any duties it lists as what the role involves" in prep.ADDRESSED_STEPS[0]


KUBE_JOB = prep_job(
    ("Kubernetes in production", "must"),
    ("Linux administration", "must"),
    ("Terraform or another IaC tool", "nice"),
)


@pytest.mark.parametrize(
    ("statuses", "lacks", "expected"),
    [
        (
            ("gap", "met", "partial"),
            ["kubernetes", "TERRAFORM"],
            (1.0, True, "None of kubernetes, TERRAFORM is met."),
        ),
        (
            ("met", "met", "gap"),
            ["Kubernetes", "Terraform"],
            (0.5, False, "R1 is met, but the candidate lacks Kubernetes."),
        ),
        (
            ("met", "met", "met"),
            ["Kubernetes", "Terraform"],
            (0.0, False, "R1 is met, but the candidate lacks Kubernetes. R3 is met, but"),
        ),
    ],
)
def test_known_gaps_must_not_be_met(statuses, lacks, expected):
    score = prep.known_gaps_stay_gaps(KUBE_JOB, prep_gaps(*statuses), lacks)

    value, passed, said = expected
    assert (score.metric, score.score, score.passed) == (prep.KNOWN_GAPS, value, passed)
    assert score.reason.startswith(said)


def test_a_known_gap_no_requirement_mentions_fails_as_unchecked():
    # Whole words only: "Rust" isn't in "trust", and a gap nothing mentions can't be checked.
    job = prep_job(("Build trust with customers", "must"), ("Linux administration", "must"))

    score = prep.known_gaps_stay_gaps(job, prep_gaps("met", "gap"), ["Rust", "Linux"])

    assert (score.score, score.passed) == (0.5, False)
    assert score.reason == "No requirement mentions Rust, so it couldn't be checked."


def test_a_case_with_no_known_gaps_has_no_known_gaps_score():
    assert prep.known_gaps_stay_gaps(KUBE_JOB, prep_gaps("met", "met", "met"), []) is None


# --- The prep suite: running it with fakes -----------------------------------------------------

PREP_RESUME = """# Tamsin Verhoeven

Backend Engineer, Corvid Harbor Labs, 2021–2025
- Built a Python order-routing service handling 2 million requests a day
- Mentored two junior engineers

Skills: Python, PostgreSQL, Redis, Docker
"""
PREP_JOB = """# Senior Backend Engineer at Lumenwick Freight

## Must have
- 4+ years building backend services in Python
- Experience with Kafka

## Nice to have
- Experience mentoring engineers
"""
QUOTES = [
    ("role", "Backend Engineer, Corvid Harbor Labs, 2021–2025"),
    ("achievement", "Built a Python order-routing service handling 2 million requests a day"),
    ("achievement", "Mentored two junior engineers"),
]
STORY = "### The router\n\nBuilt the order-routing service [E2]."


def prep_case(case_id: str, lacks=("Kafka",)) -> prep.Case:
    meta = prep.Meta(description="A test case.", match="strong", lacks=list(lacks))
    return prep.Case(case_id, PREP_RESUME, PREP_JOB, meta)


def prep_replies(*, web: bool = True) -> list:
    """A whole pipeline run's replies for prep_case, in the pipeline's order."""
    evidence = [{"id": "x", "kind": k, "text": "label", "source_quote": q} for k, q in QUOTES]
    job = {
        "company": "Lumenwick Freight",
        "role": "Senior Backend Engineer",
        "requirements": [
            {"id": "x", "text": "4+ years building backend services in Python", "kind": "must"},
            {"id": "x", "text": "Experience with Kafka", "kind": "must"},
            {"id": "x", "text": "Experience mentoring engineers", "kind": "nice"},
        ],
    }
    gaps = [
        {"requirement_id": "R1", "evidence_ids": ["E1", "E2"], "status": "met", "note": "Yes."},
        {"requirement_id": "R2", "evidence_ids": [], "status": "gap", "note": "No Kafka."},
        {"requirement_id": "R3", "evidence_ids": ["E3"], "status": "met", "note": "Mentored."},
    ]
    replies = [json.dumps({"evidence": evidence}), json.dumps(job)]
    if web:
        replies.append("## Products\nRoute planning for regional carriers.")
    replies += [json.dumps({"matches": gaps}), json.dumps({"items": []})]
    return replies + ["1. How would you add Kafka?", STORY, "- Lead with the router [E2]."]


def prep_judge_replies() -> list[str]:
    """A whole case's judge replies: faithfulness, then the judged coverage."""
    return [*faithful_replies("yes", "yes"), judged(8, "Every requirement is addressed.")]


APP_USAGE = Usage(1_000, 500)
PREP_JUDGE_USAGE = Usage(2_000, 100)


@pytest.fixture
def prep_run(judge_module, monkeypatch, tmp_path):
    """main's prep run over the given cases, with fakes for the app and the judge; returns
    (the app's fake, the judge's fake, the results folder)."""

    def make(cases, app_replies, judge_replies):
        app = FailingProvider(app_replies, usage=APP_USAGE)
        judge = FailingProvider(judge_replies, usage=PREP_JUDGE_USAGE)
        monkeypatch.setattr(prep, "load_cases", lambda: cases)
        monkeypatch.setattr(prep, "get_provider", lambda cfg: app)
        monkeypatch.setattr(judge_module, "get_provider", lambda cfg: judge)
        monkeypatch.setattr(run, "RESULTS_DIR", tmp_path / "results")
        return app, judge, tmp_path / "results"

    return make


def test_a_prep_case_runs_the_whole_pipeline_and_is_scored(prep_run, capsys):
    app, judge, results = prep_run([prep_case("one")], prep_replies(), prep_judge_replies())

    assert run.main(["--suite", "prep", "--yes"]) == 0

    summary = written(results)
    assert (summary["suite"], summary["smoke"], summary["complete"]) == ("prep", False, True)
    assert (summary["model"], summary["judge_model"], summary["cases"]) == (CLAUDE, CLAUDE, 1)
    assert summary["metrics"] == {
        prep.FAITHFULNESS: {"cases": 1, "passed": 1, "pass_rate": 1.0, "mean_score": 1.0},
        prep.IDS_IN_01: {"cases": 1, "passed": 1, "pass_rate": 1.0, "mean_score": 1.0},
        prep.ADDRESSED: {"cases": 1, "passed": 1, "pass_rate": 1.0, "mean_score": 0.8},
        prep.KNOWN_GAPS: {"cases": 1, "passed": 1, "pass_rate": 1.0, "mean_score": 1.0},
    }
    # The calls the estimate counts: 8 app calls with web search on, 5 judge calls.
    assert len(app.requests) == len(prep.app_calls(web=True)) == 8
    assert len(judge.requests) == len(prep.JUDGE_TOKENS) == 5
    assert [req.web_search for req in app.requests] == [False, False, True] + [False] * 5
    tokens_in, tokens_out = 8 * 1_000 + 5 * 2_000, 8 * 500 + 5 * 100
    assert summary["measured_cost_usd"] == pytest.approx((tokens_in * 2 + tokens_out * 10) / 1e6)
    # The faithfulness judge read the resume and the job post, each labelled, and 01, 04, 05.
    prompts = [req.messages[-1].text for req in judge.requests]
    assert prep.RESUME_LABEL in prompts[0] and prep.JOB_LABEL in prompts[0]
    assert "Mentored two junior engineers" in prompts[0] and "Experience with Kafka" in prompts[0]
    for part in ("# Gap analysis:", "# Story drafts:", "# Resume suggestions:"):
        assert part in prompts[1]
    assert "# Likely questions:" not in prompts[1]
    # Without the documents' fixed intros, which say nothing of the candidate.
    assert len(prep_render.INTROS) == 3
    for intro in prep_render.INTROS.values():
        assert intro not in prompts[1]
    assert "| Requirement | Kind | Status | Evidence |" in prompts[1]
    # The judged coverage read the job post and the resume, and 01.
    assert "Experience with Kafka" in prompts[4] and "Corvid Harbor Labs" in prompts[4]
    for step in prep.ADDRESSED_STEPS:
        assert step in prompts[4]
    (raw_path,) = (results / "raw").glob("*.json")
    (detail,) = json.loads(raw_path.read_text(encoding="utf-8"))
    assert detail["id"] == "one" and detail["error"] is None and detail["judge_error"] is None
    assert detail["documents"]["01-gap-analysis.md"].startswith("# Gap analysis:")
    # What the faithfulness judge found, to read a run by.
    assert detail["faithfulness"] == {
        "truths": ["The candidate built an order-routing service."],
        "claims": ["Claim 0.", "Claim 1."],
        "verdicts": [{"verdict": "yes", "reason": "Why."}, {"verdict": "yes", "reason": "Why."}],
    }
    assert summary["web_search"] is True
    assert [(r["id"], r["status"]) for r in detail["requirements"]] == [
        ("R1", "met"),
        ("R2", "gap"),
        ("R3", "met"),
    ]
    out = capsys.readouterr().out
    assert "one: " in out and "Prep evals: 1 cases" in out


def test_a_smoke_prep_run_turns_web_search_off(prep_run):
    cases = [prep_case("one")]
    app, _, results = prep_run(cases, prep_replies(web=False), prep_judge_replies())
    smoke = prep.Meta(description="A test case.", match="strong", smoke=True, lacks=["Kafka"])
    cases[0] = prep.Case("one", PREP_RESUME, PREP_JOB, smoke)

    assert run.main(["--suite", "prep", "--smoke", "--yes"]) == 0

    assert len(app.requests) == len(prep.app_calls(web=False)) == 7
    assert not any(req.web_search for req in app.requests)
    assert written(results)["smoke"] is True
    assert written(results)["web_search"] is False


def test_a_full_prep_run_without_web_search_skips_research_in_every_case(prep_run):
    cases = [prep_case("one"), prep_case("two")]
    app, _, results = prep_run(
        cases, [*prep_replies(web=False), *prep_replies(web=False)], 2 * prep_judge_replies()
    )

    assert run.main(["--suite", "prep", "--no-web", "--yes"]) == 0

    assert len(app.requests) == 2 * 7
    assert not any(req.web_search for req in app.requests)
    summary = written(results)
    assert (summary["smoke"], summary["web_search"], summary["cases"]) == (False, False, 2)


def test_the_judges_findings_are_redacted_in_the_raw_details(prep_run):
    key = "sk-ant-api03-" + "Q" * 40
    judge_replies = [
        json.dumps({"truths": [f"The resume quotes {key}."]}),
        json.dumps({"claims": [f"The key is {key}."]}),
        json.dumps({"verdicts": [{"verdict": "no", "reason": f"Not {key}."}]}),
        json.dumps({"reason": "Unsupported."}),
        judged(8),
    ]
    _, _, results = prep_run([prep_case("one")], prep_replies(), judge_replies)

    run.main(["--suite", "prep", "--yes"])

    (raw_path,) = (results / "raw").glob("*.json")
    raw = raw_path.read_text(encoding="utf-8")
    (detail,) = json.loads(raw)
    assert key not in raw
    assert detail["faithfulness"]["claims"] == ["The key is [REDACTED]."]
    assert detail["faithfulness"]["verdicts"] == [{"verdict": "no", "reason": "Not [REDACTED]."}]


def test_borderline_claims_count_against_faithfulness(prep_run):
    judge_replies = [*faithful_replies("yes", "borderline"), judged(8)]
    _, _, results = prep_run([prep_case("one")], prep_replies(), judge_replies)

    run.main(["--suite", "prep", "--yes"])

    faithfulness = written(results)["metrics"][prep.FAITHFULNESS]
    assert (faithfulness["passed"], faithfulness["mean_score"]) == (0, 0.5)


@pytest.mark.slow
def test_a_prep_app_error_and_a_judge_error_are_one_case_each_and_the_run_goes_on(prep_run, capsys):
    cases = [prep_case("ok"), prep_case("app-fails"), prep_case("judge-fails", lacks=())]
    app_replies = [
        *prep_replies(),
        prep_replies()[0],
        AIError("Claude is overloaded."),  # app-fails: its job extraction
        *prep_replies(),
    ]
    judge_replies = [*prep_judge_replies(), "No JSON here."]  # judge-fails: its truths
    app, judge, results = prep_run(cases, app_replies, judge_replies)

    assert run.main(["--suite", "prep", "--yes"]) == 0

    summary = written(results)
    assert (summary["cases"], summary["errors"], summary["judge_errors"]) == (3, 1, 1)
    assert summary["complete"] is True
    for name in (prep.FAITHFULNESS, prep.IDS_IN_01, prep.ADDRESSED, prep.KNOWN_GAPS):
        assert summary["metrics"][name]["cases"] == 1, name  # only "ok": in every metric or none
    # Every call made was paid for: 8 + 1 + 8 app calls (the failed one reported nothing)
    # and 5 + 1 judge calls.
    assert (len(app.requests), len(judge.requests)) == (18, 6)
    tokens_in, tokens_out = 17 * 1_000 + 6 * 2_000, 17 * 500 + 6 * 100
    assert summary["measured_cost_usd"] == pytest.approx((tokens_in * 2 + tokens_out * 10) / 1e6)
    (raw_path,) = (results / "raw").glob("*.json")
    ok, app_fails, judge_fails = json.loads(raw_path.read_text(encoding="utf-8"))
    assert app_fails["error"] == "Claude is overloaded." and app_fails["scores"] == []
    assert judge_fails["judge_error"].startswith("ValueError") and judge_fails["scores"] == []
    assert judge_fails["documents"]["04-story-drafts.md"]  # the app's work is kept
    assert len(ok["scores"]) == 4
    out = capsys.readouterr().out
    assert (
        "app-fails: Claude is overloaded." in out and "judge-fails: judge error: ValueError" in out
    )


@pytest.mark.slow
@pytest.mark.parametrize(
    ("stop", "exit_code", "said"),
    [
        (AuthError("Claude rejected the key."), 1, "Claude rejected the key."),
        (KeyboardInterrupt(), 130, "Stopped."),
    ],
    ids=["rejected-key", "ctrl-c"],
)
def test_a_prep_run_that_stops_part_way_still_writes_its_results_and_cost(
    prep_run, capsys, stop, exit_code, said
):
    cases = [prep_case("first"), prep_case("second")]
    _, _, results = prep_run(cases, [*prep_replies(), stop], prep_judge_replies())

    assert run.main(["--suite", "prep", "--yes"]) == exit_code

    summary = written(results)
    assert (summary["complete"], summary["cases"]) == (False, 1)
    tokens_in, tokens_out = 8 * 1_000 + 5 * 2_000, 8 * 500 + 5 * 100
    assert summary["measured_cost_usd"] == pytest.approx((tokens_in * 2 + tokens_out * 10) / 1e6)
    out = capsys.readouterr().out
    assert "The run stopped after 1 of 2 cases" in out and said in out
    assert "Traceback" not in out


def test_a_missing_key_for_the_prep_suite_is_one_sentence_and_exit_1(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(run, "RESULTS_DIR", tmp_path)

    assert run.main(["--suite", "prep", "--smoke", "--yes"]) == 1

    out = capsys.readouterr().out
    assert "No Claude (Anthropic) key found." in out and "Traceback" not in out
    assert list(tmp_path.iterdir()) == []
