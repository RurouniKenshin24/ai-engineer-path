"""Every learner action. The CLI and the shell both call these.

No terminal code here: services return data, and show things (built by aep.render)
and ask questions only through ctx.ui. The shell's save watcher calls check() from a background
thread.
"""

import difflib
import os
import random
import textwrap
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import Enum, auto
from itertools import zip_longest
from pathlib import Path
from typing import Literal, get_args

from aep import course, render
from aep.ai.base import AIError, AIRequest, AIResponse, Attachment, Done, Provider
from aep.ai.capabilities import DEFAULT_MODELS, above_model_cap, model_cap_message
from aep.ai.factory import ask_complete, ask_provider, build_provider
from aep.ai.guards import guard_stream, starter_symbols
from aep.ai.keys import KEY_ENV_VARS, KeySource, find_key
from aep.ai.redact import redact
from aep.ai.tutor import (
    HINT_LEVELS,
    build_ask_request,
    build_design_review_request,
    build_hint_request,
    build_recall_more_request,
    empty_reply_error,
    ensure_consent,
    guarded_hint,
    next_hint_level,
)
from aep.ai.usage import UsageRecorder, run_cost
from aep.app import AppContext
from aep.checker import CheckResult, check_workspace
from aep.config import (
    PROVIDERS,
    RUNTIME_LABELS,
    AppConfig,
    env_settings,
    load_config,
    save_config,
)
from aep.content import (
    LEVELS,
    Course,
    DesignPrompt,
    Exercise,
    RecallQuestion,
    Resource,
    Topic,
)
from aep.errors import AEPError, Cancelled, LockedError, NotConfiguredError, NotFoundError
from aep.prep.ingest import (
    SourceText,
    check_source,
    load_job_post,
    load_resume,
    pasted_text,
    source_origin,
)
from aep.prep.pipeline import run_pipeline
from aep.prep.render import output_dir, write_documents
from aep.progress import CheckRecord, CourseTestKind, CourseTestRecord, HelpKind, Stats
from aep.recall import grade
from aep.selection import TRACK_ORDER, pick_next
from aep.srs import pick_questions
from aep.workspace import is_modified, prepare_workspace, solution_path

_SESSION_QUESTIONS = 5
_SESSION_COURSE_QUESTIONS = 2  # so a course test's misses can't take over the warm-up
_TEST_QUESTIONS: dict[CourseTestKind, int] = {"quick": 1, "full": 3}  # per topic
_TEST_USAGE = "Use `practice course --test [--quick] [--topics LIST] [--course C]`."
_WHICH_COURSE = "Which course?"
_MIXED_TEST = "Topics from different courses can't share a test."
_HINT_KINDS: dict[int, HelpKind] = {1: "hint1", 2: "hint2", 3: "hint3"}
_WALKTHROUGH_QUESTION = (
    'The walkthrough shows a full solution and marks this exercise "solved with help". Continue?'
)
_ASK_CODE_REMOVED = "(Code removed — answers about an open exercise never include its solution.)"
_CUT_OFF = "The reply was cut off at the length limit."
_NO_SOURCES = "No sources: the model answered without citing a web search."
_ASK_MORE = "Ask the AI about this?"
_MAX_DESIGN_CHARS = 20_000  # a design longer than this isn't sent for review
# Every character read takes at most 4 bytes of the file: a UTF-8 character up to 4, "\r\n" 2
# (read as "\n") and an undecodable sequence up to 3 (read as one "\ufffd"). So a file of more
# bytes than this has too many characters for certain, and isn't read to count them; a smaller
# one is read, and its characters counted.
_MAX_DESIGN_BYTES = 4 * _MAX_DESIGN_CHARS
_DESIGN_LABEL_WIDTH = 60  # a design prompt's text, shortened to this, names it in a list
_REVIEW_DESIGN = "Review my design (needs AI)"
# What prep asks for each input it wasn't given: a path (or URL), then, on Enter, a paste.
_PREP_INPUTS = {
    "resume": ("Resume: a file path, or press Enter to paste it", "Paste your resume"),
    "job": ("Job post: a file path or URL, or press Enter to paste it", "Paste the job post"),
}


@dataclass(frozen=True)
class CheckOutcome:
    exercise: Exercise
    result: CheckResult
    record: CheckRecord
    course_complete: bool = False  # this check solved the last unsolved drill exercise
    more_in_course: bool = False  # ...and a course topic's exercise is still unsolved


@dataclass(frozen=True)
class RecallAnswer:
    question_id: str
    correct: bool
    response: str  # for multiple choice, the chosen text


@dataclass(frozen=True)
class CourseStats:
    topics_finished: int
    topics: int
    pages_read: int
    pages: int
    statuses: dict[str, course.TopicStatus]  # by topic id, in course order
    last_test: CourseTestRecord | None


@dataclass(frozen=True)
class CourseTestResult:
    test_id: int  # as Progress.record_course_test stored it
    scores: dict[str, tuple[int, int]]  # (correct, asked) by topic id
    weakest: list[str]  # up to three topic ids with a wrong answer, weakest first
    # The exercise opened from a lesson's last page after the results, for the shell to watch.
    opened: Exercise | None = None


class _Course(Enum):
    """Where the course goes after a choice, besides a page (its index) or an exercise."""

    MENU = auto()  # back to the course menu
    STAY = auto()  # the same question again: nothing moved on


# What a course choice leads to. None: the learner is done with the course for now.
type _CourseStep = int | Exercise | _Course | None


@dataclass(frozen=True)
class _Help:
    """The help event an answer counts as. It is recorded once the answer's first text shows."""

    exercise_id: str | None
    kind: HelpKind
    detail: Callable[[str], str]  # the event's detail, from the text shown so far


def current_exercise_id(ctx: AppContext) -> str | None:
    """The open exercise's id. None when none is open, or the content no longer has it, as
    when its course is hidden."""
    current = ctx.progress.current_exercise()
    return current if current in ctx.content.exercises else None


def resolve_exercise(ctx: AppContext, exercise_id: str | None) -> Exercise:
    """The exercise with this id, or the current one when the id is None."""
    if exercise_id is None:
        exercise_id = current_exercise_id(ctx)
        if exercise_id is None:
            raise NotFoundError("No exercise is open.", hint="Run `practice next`.")
    exercise = ctx.content.exercises.get(exercise_id)
    if exercise is None:
        raise NotFoundError(f"There is no exercise called {exercise_id!r}.")
    return exercise


def open_exercise(
    ctx: AppContext,
    *,
    track: str | None = None,
    level: str | None = None,
    exercise_id: str | None = None,
) -> Exercise | None:
    """Make an exercise current and prepare its workspace; None when nothing is left.

    Moving away from an unsolved current exercise asks first; a no keeps it.
    """
    _check_choice("track", track, ctx.content.exercise_tracks())
    if exercise_id is not None:
        exercise = resolve_exercise(ctx, exercise_id)
    else:
        _check_choice("level", level, LEVELS)
        exercise = pick_next(
            ctx.content,
            ctx.progress.solved(),
            ctx.progress.started_ids(),
            track=track,
            level=level,
        )
        if exercise is None:
            return None

    current_id = ctx.progress.current_exercise()
    if (
        current_id is not None
        and current_id != exercise.id
        and current_id in ctx.content.exercises
        and not ctx.progress.is_solved(current_id)
        and not ctx.ui.confirm(f"Leave {current_id} unsolved and move on?")
    ):
        exercise = ctx.content.exercises[current_id]

    prepare_workspace(exercise, ctx.workspace_root)
    ctx.progress.start_exercise(exercise.id, exercise.meta.track, exercise.meta.level)
    ctx.progress.set_current_exercise(exercise.id)
    return exercise


def show_exercise(ctx: AppContext, exercise: Exercise) -> None:
    """Show the exercise's card: its title, the file to edit, whether AI has helped with it
    (a hint or an ask) and the hint state."""
    ctx.ui.show(
        render.exercise_card(
            exercise,
            solution_path(ctx.workspace_root, exercise.id),
            hint_state(ctx, exercise.id),
            helped=bool(ctx.progress.help_events(exercise.id)),
        )
    )


def check(ctx: AppContext, exercise_id: str | None = None) -> CheckOutcome:
    """Run the tests on the learner's solution and record the result."""
    exercise = resolve_exercise(ctx, exercise_id)
    modified = is_modified(exercise, ctx.workspace_root)
    result = check_workspace(exercise, ctx.workspace_root)
    record = ctx.progress.record_check(exercise.id, result, modified=modified)
    drills = {e.id for e in ctx.content.exercises.values() if e.meta.track in TRACK_ORDER}
    course_complete = (
        record.newly_solved and exercise.id in drills and ctx.progress.solved().keys() >= drills
    )
    more = course_complete and course_exercise_left(ctx)
    return CheckOutcome(exercise, result, record, course_complete, more)


def course_exercise_left(ctx: AppContext) -> bool:
    """Whether a course topic's exercise is still unsolved."""
    solved = ctx.progress.solved()
    return any(
        topic.meta.exercise in ctx.content.exercises and topic.meta.exercise not in solved
        for topic in ctx.content.topics.values()
    )


def hint_state(ctx: AppContext, exercise_id: str) -> str:
    """One of "hints locked", "hints unlocked" or "hint {n}/3 used"."""
    used = ctx.progress.max_hint_level(exercise_id)
    if used:
        return f"hint {used}/{HINT_LEVELS} used"
    return "hints unlocked" if ctx.progress.hints_unlocked(exercise_id) else "hints locked"


def hint(ctx: AppContext, exercise_id: str | None = None) -> str:
    """Show the next hint for the exercise and return its text: a nudge, then the approach,
    then a walkthrough.

    Returns "" when nothing is shown: the walkthrough or consent was declined, the code passes
    now, or Ctrl+C came while waiting for hint 1 or 2. A walkthrough cancelled part-way returns
    what had arrived.
    """
    exercise = resolve_exercise(ctx, exercise_id)
    level = next_hint_level(ctx.progress, exercise.id)
    # Before any question or check, so a missing setup is the first and only thing said.
    provider = build_provider(ctx)
    if level == HINT_LEVELS and not ctx.ui.confirm(_WALKTHROUGH_QUESTION, default=False):
        return ""
    if not ensure_consent(ctx, "tutor", ctx.config.provider):
        ctx.ui.show(render.nothing_sent())
        return ""

    with ctx.ui.busy("Running tests…"):
        outcome = check(ctx, exercise.id)  # the failures as they are now
    if outcome.result.all_passed:
        ctx.ui.show(
            render.check_report(outcome, minutes_left=session_minutes_left(ctx), shell=ctx.shell)
        )
        return ""
    solution = solution_path(ctx.workspace_root, exercise.id)
    code = solution.read_text(encoding="utf-8", errors="replace")
    earlier = [
        detail
        for kind, detail in ctx.progress.help_events(exercise.id)
        if kind in ("hint1", "hint2")
    ]
    request = build_hint_request(
        exercise, level, code, outcome.result, earlier, workspace=ctx.workspace_root
    )
    if level == HINT_LEVELS:
        return _walkthrough(ctx, provider, exercise, request)
    try:
        return _short_hint(ctx, provider, exercise, level, request)
    except Cancelled:  # the UI has said "(cancelled)"; nothing was shown, so nothing counts
        return ""


def ask(
    ctx: AppContext, question: str, *, attachments: Sequence[Path] = (), web: bool = False
) -> AIResponse:
    """Answer a question, streamed as Markdown, then show its sources and any notes.

    With an exercise open and unsolved, the learner is asked whether the question is about it.
    If it is, the request also holds the exercise's prompt, their code and the failing tests
    from a fresh check; the answer counts as help with the exercise ("ask"), and code in it
    that would solve the exercise is held back. Images and PDFs are attached as they are, or
    as the provider can take them. After a course page has been read, the request also names
    its topic and page.

    Returns the answer as shown: empty when nothing was asked, the part that had arrived when
    cancelled.
    """
    # Before any question, so a missing setup is the first and only thing said.
    provider = build_provider(ctx)
    question = question.strip()
    if not question:
        raise AEPError("The question is empty.")
    files = tuple(Attachment.from_path(Path(path)) for path in attachments)
    exercise = _open_unsolved_exercise(ctx)
    if exercise is not None and not ctx.ui.confirm(
        f"Is this about the open exercise {exercise.id}?"
    ):
        exercise = None
    if not ensure_consent(ctx, "tutor", ctx.config.provider):
        ctx.ui.show(render.nothing_sent())
        return AIResponse("")
    page = _course_page(ctx)
    if exercise is None:
        request = build_ask_request(question, attachments=files, web=web, course_page=page)
        return _stream_answer(ctx, provider, request)

    with ctx.ui.busy("Running tests…"):
        outcome = check(ctx, exercise.id)  # the failures as they are now
    if outcome.result.all_passed:  # solved now, without AI: the question comes after
        ctx.ui.show(
            render.check_report(outcome, minutes_left=session_minutes_left(ctx), shell=ctx.shell)
        )
    code = solution_path(ctx.workspace_root, exercise.id).read_text(
        encoding="utf-8", errors="replace"
    )
    request = build_ask_request(
        question,
        exercise=exercise,
        code=code,
        result=outcome.result,
        attachments=files,
        web=web,
        workspace=ctx.workspace_root,
        course_page=page,
    )
    asked = redact(question)
    help_with_it = _Help(exercise.id, "ask", lambda shown: f"{asked}\n\n{shown}")
    symbols = starter_symbols(exercise.starter_path.read_text(encoding="utf-8"))
    guard = (symbols, _ASK_CODE_REMOVED)
    return _stream_answer(ctx, provider, request, counts_as=help_with_it, guard=guard)


def recall_more(ctx: AppContext, question_id: str, learner_answer: str) -> AIResponse:
    """The model expands on a recall question's explanation, streamed as Markdown.

    It counts as help with no exercise ("recall_ai", with the question's id as its detail).
    Returns the answer as shown: empty when nothing was asked, the part that had arrived when
    cancelled.
    """
    provider = build_provider(ctx)
    question = ctx.content.recall.get(question_id)
    if question is None:
        raise NotFoundError(f"There is no recall question called {question_id!r}.")
    if not ensure_consent(ctx, "tutor", ctx.config.provider):
        ctx.ui.show(render.nothing_sent())
        return AIResponse("")
    correct = grade(question, learner_answer)
    request = build_recall_more_request(question, learner_answer, correct)
    more = _Help(None, "recall_ai", lambda shown: question_id)
    return _stream_answer(ctx, provider, request, counts_as=more)


def review_design(ctx: AppContext, prompt_id: str) -> AIResponse | None:
    """The model reviews the learner's design for a design prompt against its checklist,
    streamed as Markdown, then a line says what the review used and cost.

    The design is in the file _design_path gives. A missing file is created
    as a template (the prompt, and a heading for each checklist item), and its path is shown.
    A file that is blank, still the template or over _MAX_DESIGN_CHARS long is said to be so.
    None of these sends anything, or needs AI set up. Otherwise, once the learner agrees as the
    tutor asks, one request holds the prompt, its checklist and the design, redacted. It counts
    as help with no exercise ("design_review", with the prompt's id as its detail): neither the
    design nor the review is kept. A file or folder that can't be read or created is an
    AEPError that says why. A reply that is billed but empty shows its cost before its error.

    Returns the review as shown, the part that had arrived when cancelled; None when nothing
    was sent.
    """
    prompt = _design_prompt(ctx, prompt_id)
    path = _design_path(ctx, prompt.id)
    if _start_design(path, prompt):
        ctx.ui.show(render.design_file(path, created=True))
        return None
    try:
        text = _design_text(path)
    except OSError as error:
        raise AEPError(f"Couldn't read the file ({error.strerror}): {path}") from None
    if text is None:
        ctx.ui.show(render.design_too_long(path, _MAX_DESIGN_CHARS))
        return None
    if not _is_written(text, prompt):
        ctx.ui.show(render.design_not_written(path))
        return None
    if len(text) > _MAX_DESIGN_CHARS:
        ctx.ui.show(render.design_too_long(path, _MAX_DESIGN_CHARS, chars=len(text)))
        return None
    provider = build_provider(ctx)
    if not ensure_consent(ctx, "tutor", ctx.config.provider):
        ctx.ui.show(render.nothing_sent())
        return None
    request = build_design_review_request(prompt, redact(text))
    recorder = UsageRecorder(provider)
    review = _Help(None, "design_review", lambda shown: prompt.id)
    try:
        response = _stream_answer(ctx, recorder, request, counts_as=review)
    except AIError:
        # A reply that came back billed but empty (a reasoning model can spend its tokens
        # thinking) still cost something: say what, before the error.
        cost = run_cost(ctx.config.provider, provider.model, recorder)
        if cost.usage.input_tokens:
            ctx.ui.show(render.review_cost(cost))
        raise
    ctx.ui.show(render.review_cost(run_cost(ctx.config.provider, provider.model, recorder)))
    return response


def set_model(ctx: AppContext, provider: str | None = None, model: str | None = None) -> AppConfig:
    """Without a provider: show the provider and model in use, and where each provider's key
    is (never the key). With one: switch to it, save the config, and return it.

    Switching needs the provider's key already stored, as `practice setup` does. The model
    defaults to the provider's default. The LiteLLM proxy has no default model, and keeps the
    address it was set up with.
    """
    if provider is None:
        if ctx.config is None:
            raise NotConfiguredError("AI isn't set up yet.", hint="Run `practice setup`.")
        sources = {name: _key_source(name) for name in PROVIDERS}
        ctx.ui.show(render.model_status(ctx.config, sources))
        return ctx.config
    if provider not in PROVIDERS:
        raise AEPError(
            f"Unknown provider {provider!r}.", hint=f"Choose one of: {', '.join(PROVIDERS)}."
        )
    label = RUNTIME_LABELS[provider]
    if _key_source(provider) is None:
        raise NotConfiguredError(
            f"No {label} key found.",
            hint=f"Run `practice setup`, or set {KEY_ENV_VARS[provider]}.",
        )
    base_url = None
    if provider == "litellm":
        current = ctx.config
        if current is not None and current.provider == "litellm":
            base_url = current.base_url
        if not base_url:
            raise NotConfiguredError(
                "No base URL is set for the litellm provider.",
                hint="Run `practice setup` to set the proxy's address.",
            )
    model = model or DEFAULT_MODELS[provider]
    if not model:
        raise AEPError("Name a model too: the LiteLLM proxy has no default.")
    if above_model_cap(model):
        raise AEPError(model_cap_message(model), hint="Name another model.")
    cfg = AppConfig(provider, model, base_url)
    save_config(cfg)
    ctx.config = load_config()  # what is in use: the environment's settings stay on top
    ctx.ui.show(render.model_switched(label, model))
    overrides = env_settings(provider)
    if overrides:
        ctx.ui.show(render.env_overrides(overrides))
    return cfg


def run_prep(ctx: AppContext, *, resume: str | None = None, job: str | None = None) -> Path | None:
    """Career prep: six documents for one job, from the learner's resume and its post.

    Each input is a path (the job post's may be an https:// URL), or is asked for: a path, or
    Enter to paste it. A path must exist and be of a type that is read, and a URL must be one
    that is fetched, before consent is asked, every run, naming both inputs and the provider.
    Only then is anything read, fetched or sent, the job post first. The documents go into a
    new folder under prep/, whose path is shown with any warnings.

    Returns the folder, or None when nothing was written: consent declined, or Ctrl+C. An error
    part way writes nothing either. A model that searches the web on every request is refused
    first: prep's other requests hold the resume. After the folder, one line says what the run's
    requests used and about what that cost.
    """
    # Before any question, so a missing setup is the first and only thing said.
    provider = build_provider(ctx)
    if searches_every_request(provider.model):
        raise AEPError(
            "This model searches the web on every request, so prep can't keep your resume out "
            "of web search.",
            hint="Choose another model with `practice setup` (or /model in the shell).",
        )
    resume_input = _prep_input(ctx, resume, "resume")
    job_input = _prep_input(ctx, job, "job")
    if not ensure_consent(
        ctx,
        "prep",
        ctx.config.provider,
        resume=_origin(resume_input),
        job=_origin(job_input),
        web_search=provider.capabilities().web_search is not False,
    ):
        ctx.ui.show(render.nothing_sent())
        return None

    def step(text: str) -> None:
        ctx.ui.show(render.prep_step(text))

    recorder = UsageRecorder(provider)  # every request of the run, a transcription's too
    try:
        with _ctrl_c_cancels(ctx):
            # The job post first: a page that can't be used fails here, before the resume
            # (perhaps an image, transcribed by the provider) has cost a call.
            step("Reading the job post…")
            job_text = _loaded(job_input, load_job_post, recorder)
            step("Reading your resume…")
            resume_text = _loaded(resume_input, load_resume, recorder)
            result = run_pipeline(
                resume_text,
                job_text,
                recorder,
                stats=get_stats(ctx),
                content=ctx.content,
                on_step=step,
            )
            folder = output_dir(result.job, date.today())
            write_documents(
                folder,
                profile=result.profile,
                job=result.job,
                research=result.research,
                gaps=result.gaps,
                study=result.study,
                questions_md=result.questions_md,
                stories_md=result.stories_md,
                resume_md=result.resume_md,
                content=ctx.content,
                source_hosts=result.source_hosts,
            )
    except Cancelled:  # the UI has said "(cancelled)"; nothing was written
        return None
    ctx.ui.show(render.prep_written(folder, result.warnings))
    ctx.ui.show(render.prep_cost(run_cost(ctx.config.provider, provider.model, recorder)))
    return folder


def searches_every_request(model: str) -> bool:
    """Whether the model id names one that searches the web whatever the request asks:
    OpenRouter's ":online" variants, Perplexity's models and OpenAI's "-search-" ones."""
    model = model.strip().lower()
    return model.endswith(":online") or model.startswith("perplexity/") or "-search-" in model


def get_stats(ctx: AppContext) -> Stats:
    """The learner's totals over the content there is.

    Ids removed or renamed in the content leave the totals too. Their rows stay, so restoring
    an id restores its count. The streak counts every day of activity.
    """
    return ctx.progress.stats(exercise_ids=ctx.content.exercises, question_ids=ctx.content.recall)


def course_stats(ctx: AppContext, course_id: str) -> CourseStats:
    """The learner's progress through the course, and their latest test of it."""
    topics = course.course_topics(ctx.content, course_id)
    every = _topic_statuses(ctx)
    statuses = {topic_id: every[topic_id] for topic_id in topics}
    tests = ctx.progress.course_tests(limit=1, course=course_id, topic_ids=topics)
    return CourseStats(
        topics_finished=sum(status.finished for status in statuses.values()),
        topics=len(statuses),
        pages_read=sum(status.pages_read for status in statuses.values()),
        pages=sum(status.pages for status in statuses.values()),
        statuses=statuses,
        last_test=tests[0] if tests else None,
    )


def show_stats(ctx: AppContext) -> None:
    """The learner's progress; then a section for each course they have progress in (a page
    read, a question answered or a test), in course order; with none anywhere, the first
    course's."""
    ctx.ui.show(render.stats_table(get_stats(ctx)))
    courses = course.courses_with_topics(ctx.content)
    sections = [(each, course_stats(ctx, each.id)) for each in courses]
    started = [(each, stats) for each, stats in sections if _has_progress(stats)]
    for each, stats in started or sections[:1]:
        topics = course.course_topics(ctx.content, each.id)
        ctx.ui.show(render.course_stats(stats, topics, each))


def _has_progress(stats: CourseStats) -> bool:
    answered = any(status.quiz_asked for status in stats.statuses.values())
    return bool(stats.pages_read or answered or stats.last_test)


def reference_solution(ctx: AppContext, exercise_id: str | None = None) -> str:
    """The reference code, once the exercise is solved or the walkthrough hint was used."""
    exercise = resolve_exercise(ctx, exercise_id)
    solved = ctx.progress.is_solved(exercise.id)
    if not solved and ctx.progress.max_hint_level(exercise.id) < HINT_LEVELS:
        raise LockedError("The reference opens after you solve it or use the walkthrough hint.")
    return exercise.reference_path.read_text(encoding="utf-8")


def recall_round(
    ctx: AppContext,
    *,
    track: str | None = None,
    count: int = 10,
    today: date | None = None,
    course_cap: int | None = None,
) -> list[RecallAnswer]:
    """Ask up to `count` questions that are due or new, grading and recording each.

    Without a track, the questions never seen take turns between the tracks. A course question
    is never new here: it comes back only once it has been asked elsewhere and so has a card.
    With `course_cap`, at most that many course questions are asked.
    """
    _check_choice("track", track, ctx.content.recall_tracks())
    questions = ctx.content.recall
    cards = ctx.progress.recall_cards()
    pool = [q for q in questions.values() if track is None or q.track == track]
    # Only unseen questions are interleaved: a seen one would take another track's turn.
    seen = [q.id for q in pool if q.id in cards]
    unseen = _take_turns(q for q in pool if q.id not in cards and not q.course)
    # Every candidate in order, so that others fill the places the course cap leaves.
    ordered = pick_questions(seen + unseen, cards, today or date.today(), len(pool))
    if course_cap is not None:
        over_cap = [qid for qid in ordered if questions[qid].course][max(course_cap, 0) :]
        ordered = [qid for qid in ordered if qid not in over_cap]
    picked = ordered[: max(count, 0)]
    if not picked:
        course_only = bool(pool) and all(q.course for q in pool)
        if track is not None and course_only and not any(q.id in cards for q in pool):
            # None of them is new here, so "tomorrow" would be no different.
            ctx.ui.show(render.course_track_not_started(track, shell=ctx.shell))
        else:
            ctx.ui.show(render.nothing_due())
        return []

    return [_ask_and_record(ctx, questions[qid], offer_more=True) for qid in picked]


def course_menu(ctx: AppContext, course_id: str | None = None) -> Exercise | None:
    """A course's menu: carry on from its first unread page, choose one of its topics, take a
    test of it, see its project ideas, or leave.

    The course is the one named (by id or title), else the only one; with more than one, the
    learner chooses it first, or goes back. Returns the exercise opened from a topic's last
    page, else None.
    """
    if not _has_topics(ctx):
        return None
    chosen = _choose_course(ctx, course_id)
    if chosen is None:
        return None
    while True:
        step = _course_choice(ctx, render.course_menu_title(chosen), _menu_choices(ctx, chosen))
        if not isinstance(step, _Course):  # MENU and STAY both ask again
            return step if isinstance(step, Exercise) else None


def read_topic(
    ctx: AppContext, topic_ref: str, *, start: int | None = None, course_id: str | None = None
) -> Exercise | None:
    """Read a topic, found by its number, id or name, a page at a time: from page `start` (from 0),
    or else its first unread page (its first when every page is read). See _find_topic for
    `course_id`.

    Each page shown is marked read and kept in ctx.course_position. Going back to the course
    menu opens the topic's course's. Returns the exercise opened from the last page, else None.
    """
    if not _has_topics(ctx):
        return None
    topic = _find_topic(ctx, topic_ref, course_id)
    if course_id is None:
        _say_if_a_course_is_named(ctx, topic, topic_ref)
    if start is None:
        start = course.first_unread(topic, ctx.progress.pages_read()) or 0
    step = _read(ctx, topic, min(max(start, 0), len(topic.pages) - 1))
    return _follow(ctx, step, topic.course)


def show_projects(
    ctx: AppContext, topic_ref: str | None = None, *, course_id: str | None = None
) -> None:
    """The project idea of the topic named (see _find_topic for `course_id`); else every topic's
    in the course named, or in every course, under each course's title when there are several."""
    if not _has_topics(ctx):
        return
    if topic_ref is not None:
        ctx.ui.show(render.projects([_find_topic(ctx, topic_ref, course_id)]))
        return
    courses = _courses_shown(ctx, course_id)
    for shown in courses:
        heading = shown.meta.title if len(courses) > 1 else None
        ctx.ui.show(render.projects(_course_topics(ctx, shown), heading=heading))


def show_topics(ctx: AppContext, course_id: str | None = None) -> None:
    """The topics of the course named, or of every course, each course under its title, with
    the learner's progress in each topic; then how to read one. Asks nothing."""
    if _has_topics(ctx):
        sections = [(shown, _course_topics(ctx, shown)) for shown in _courses_shown(ctx, course_id)]
        several = len(course.courses_with_topics(ctx.content)) > 1
        ctx.ui.show(render.printed_topics(_topic_statuses(ctx), sections, several_courses=several))


def show_topic_pages(ctx: AppContext, topic_ref: str, *, course_id: str | None = None) -> None:
    """Every page of a topic, one after another, as the reader shows them. Asks nothing and
    marks nothing read. See _find_topic for `course_id`."""
    if not _has_topics(ctx):
        return
    topic = _find_topic(ctx, topic_ref, course_id)
    if course_id is None:
        _say_if_a_course_is_named(ctx, topic, topic_ref)
    for index in range(len(topic.pages)):
        _show_page(ctx, topic, index)


def run_topic_quiz(
    ctx: AppContext, topic_ref: str, *, course_id: str | None = None
) -> list[RecallAnswer]:
    """Ask every question of a topic, found by its number, id or name (see _find_topic for
    `course_id`), whether due or not; record each answer on its recall card, then show how many
    were right."""
    if not _has_topics(ctx):
        return []
    return _quiz(ctx, _find_topic(ctx, topic_ref, course_id))


def run_course_test(
    ctx: AppContext,
    *,
    kind: CourseTestKind,
    topic_refs: Sequence[str] | None = None,
    course_id: str | None = None,
    rng: random.Random | None = None,
) -> CourseTestResult | None:
    """A test of one course: of the topics named (by number, id or name), or of every topic of
    the course. One question a topic when quick, three when full, spread across its levels and
    asked whether due or not.

    The course is the one named (by id or title), else the topics' course, else the only one;
    with more than one, the learner chooses it, or goes back. Topics of two courses, or of
    another course than the one named, raise AEPError: a test covers one course.

    Each answer goes on its recall card; the test's scores are stored, with its course, and
    shown, with its weakest topics. The learner then starts one of their lessons or goes back to
    the course menu, and the course carries on from there. Returns None when nothing was asked.
    """
    _check_choice("kind", kind, get_args(CourseTestKind))
    if not _has_topics(ctx):
        return None
    if topic_refs is not None:
        topics = _topics_named(ctx, topic_refs, course_id)
        tested = ctx.content.courses[topics[0].course]
    else:
        chosen = _choose_course(ctx, course_id)
        if chosen is None:
            return None
        tested, topics = chosen, _course_topics(ctx, chosen)
    outcome = _test(ctx, kind, tested, topics, rng or random.Random())
    if outcome is None:
        return None
    result, step = outcome
    return replace(result, opened=_follow(ctx, step, tested.id))


def check_course_options(
    *, topic: str | None, projects: bool, test: bool, quick: bool, topics: str | None
) -> None:
    """Refuse course options that don't go together, before anything is shown or asked. It needs
    no content, so the CLI checks them before it loads anything; check_course_name then checks
    --course."""
    if not test:
        for option, given in (("quick", quick), ("topics", topics is not None)):
            if given:
                raise AEPError(f"--{option} goes with --test.", hint=_TEST_USAGE)
    elif topic is not None or projects:
        raise AEPError("--test takes no TOPIC and no --projects.", hint=_TEST_USAGE)
    elif topics is not None and not split_topics(topics):  # given, but empty
        raise AEPError("No topic was named.", hint=_TEST_USAGE)


def check_course_name(ctx: AppContext, course: str | None) -> None:
    """Refuse a --course that names no course with topics (NotFoundError: see _course_named),
    before anything is shown or asked. None names none, which is fine."""
    if course is not None:
        _course_named(ctx, course)


def split_topics(text: str) -> list[str]:
    """The topics in a list such as "1, 3,t05-x": numbers, ids or names, separated by commas."""
    return [ref.strip() for ref in text.split(",") if ref.strip()]


def run_session(ctx: AppContext, *, minutes: int = 30) -> Exercise | None:
    """A timed sitting: a short recall warm-up, then the next exercise."""
    ctx.session_started = datetime.now().astimezone()
    ctx.session_minutes = minutes
    recall_round(ctx, count=_SESSION_QUESTIONS, course_cap=_SESSION_COURSE_QUESTIONS)
    exercise = open_exercise(ctx)
    if exercise is None:
        more = course_exercise_left(ctx)
        ctx.ui.show(render.nothing_left(filtered=False, more_in_course=more, shell=ctx.shell))
    else:
        show_exercise(ctx, exercise)
    return exercise


def session_minutes_left(ctx: AppContext, now: datetime | None = None) -> int | None:
    """Whole minutes left in the session, if the next exercise still fits in them.

    None without a session, with nothing left to solve, or when time is too short.
    """
    if ctx.session_started is None or ctx.session_minutes is None:
        return None
    upcoming = pick_next(ctx.content, ctx.progress.solved(), ctx.progress.started_ids())
    if upcoming is None:
        return None
    elapsed = (now or datetime.now().astimezone()) - ctx.session_started
    left = int((ctx.session_minutes * 60 - elapsed.total_seconds()) // 60)
    return left if left >= upcoming.meta.est_minutes else None


def _has_topics(ctx: AppContext) -> bool:
    """Whether there are course topics. Without any, it says so."""
    if ctx.content.topics:
        return True
    ctx.ui.show(render.no_course_topics())
    return False


def _courses_shown(ctx: AppContext, course_id: str | None) -> list[Course]:
    """The course named (by id or title), else every course with topics."""
    if course_id is not None:
        return [_course_named(ctx, course_id)]
    return course.courses_with_topics(ctx.content)


def _course_called(ctx: AppContext, name: str) -> Course | None:
    """The course with topics whose id or title this is, in any case, else None."""
    wanted = name.strip().casefold()
    for candidate in course.courses_with_topics(ctx.content):
        if wanted in (candidate.id.casefold(), candidate.meta.title.casefold()):
            return candidate
    return None


def _course_named(ctx: AppContext, name: str) -> Course:
    """The course with topics whose id or title this is, in any case. Raises NotFoundError:
    saying a course has no topics yet, when it is one of those; else naming the closest course,
    or else the courses there are."""
    found = _course_called(ctx, name)
    if found is not None:
        return found
    wanted = name.strip().casefold()
    courses = course.courses_with_topics(ctx.content)
    names: dict[str, str] = {}  # id and title, each to the id
    for candidate in courses:
        names[candidate.id.casefold()] = names[candidate.meta.title.casefold()] = candidate.id
    for empty in ctx.content.courses.values():  # a match here has no topics, or it matched above
        if wanted in (empty.id.casefold(), empty.meta.title.casefold()):
            raise NotFoundError(f"{empty.meta.title} has no topics yet.")
    close = difflib.get_close_matches(wanted, names, n=1)
    if close:
        hint = f"Did you mean {names[close[0]]}?"
    else:
        hint = f"Choose one of: {', '.join(c.id for c in courses)}." if courses else None
    raise NotFoundError(f"There is no course called {name!r}.", hint=hint)


def _choose_course(ctx: AppContext, course_id: str | None) -> Course | None:
    """The course named (by id or title), else the only course with topics; with more than
    one, the one the learner chooses, or None when they go back."""
    if course_id is not None:
        return _course_named(ctx, course_id)
    courses = course.courses_with_topics(ctx.content)
    if len(courses) == 1:
        return courses[0]
    labels = []
    for candidate in courses:  # started as /stats has it: a page, an answer or a test
        stats = course_stats(ctx, candidate.id)
        finished = stats.topics_finished if _has_progress(stats) else None
        labels.append(render.course_choice(candidate, stats.topics, finished))
    choice = ctx.ui.choose(_WHICH_COURSE, [*labels, "Back"])
    return courses[choice] if choice < len(courses) else None


def _course_topics(ctx: AppContext, chosen: Course) -> list[Topic]:
    """The course's topics, in order."""
    return list(course.course_topics(ctx.content, chosen.id).values())


def _find_topic(ctx: AppContext, ref: str, course_id: str | None) -> Topic:
    """The topic for a number, id or name (see course.find_topic). A bare number is the topic of
    the course named (by id or title), else of the first course. With a course named, a topic
    of another course raises AEPError. With none, a ref that names no topic but a course's id
    or title raises NotFoundError pointing to --course."""
    chosen = None if course_id is None else _course_named(ctx, course_id)
    if chosen is None:
        chosen_id = next((c.id for c in course.courses_with_topics(ctx.content)), "")
    else:
        chosen_id = chosen.id
    try:
        topic = course.find_topic(ctx.content.topics, ref, number_course=chosen_id)
    except NotFoundError:
        named = None if chosen is not None else _course_called(ctx, ref)
        if named is None:
            raise
        raise NotFoundError(
            f"There is no course topic called {ref!r}.",
            hint=f"To open the {named.meta.title} course, use --course {named.id}.",
        ) from None
    if chosen is not None and topic.course != chosen.id:
        other = ctx.content.courses[topic.course]
        raise AEPError(f"{topic.id} is in {other.meta.title}, not {chosen.meta.title}.")
    return topic


def _say_if_a_course_is_named(ctx: AppContext, topic: Topic, ref: str) -> None:
    """When the ref that found the topic is also another course's id or title (System design's
    id is AI engineering's topic 15's slug), say whose topic it is and how to open that course."""
    named = _course_called(ctx, ref)
    if named is not None and named.id != topic.course:
        owner = ctx.content.courses[topic.course]
        ctx.ui.show(render.topic_not_course(topic, owner, named))


def _menu_choices(ctx: AppContext, chosen: Course) -> dict[str, Callable[[], _CourseStep]]:
    """The course's menu's choices, each with what it does, in the order shown."""
    topics = course.course_topics(ctx.content, chosen.id)
    pages_read = ctx.progress.pages_read()
    target = course.continue_target(topics, pages_read)
    if target is None:  # every page read: from the start again
        topic, index = next(iter(topics.values())), 0
        carry_on = f"Review: {topic.meta.order} · {topic.meta.title}"
    else:
        topic, index = target
        started = any(
            page.name in pages_read.get(t.id, ()) for t in topics.values() for page in t.pages
        )
        carry_on = (
            f"Continue: {topic.meta.order} · {topic.meta.title} "
            f"(page {index + 1} of {len(topic.pages)})"
            if started
            else f"Start: {topic.meta.order} · {topic.meta.title}"
        )
    return {
        carry_on: lambda: _read(ctx, topic, index),
        "Learn a topic": lambda: _learn_a_topic(ctx, chosen),
        render.course_test_label(chosen): lambda: _test_your_skills(ctx, chosen),
        "Project ideas": lambda: _show_projects(ctx, topics.values()),
        "Leave the course": lambda: None,
    }


def _page_choices(
    ctx: AppContext, topic: Topic, index: int
) -> dict[str, Callable[[], _CourseStep]]:
    """What the reader offers after page `index`, each with what it does, in the order shown.
    The last page leads on to the topic's quiz, exercise (if it has one) and project. A topic
    with design prompts offers to write a design on its first page, before the pages that
    answer it, and again on its last, where one can also be reviewed."""
    choices: dict[str, Callable[[], _CourseStep]] = {}
    last = index == len(topic.pages) - 1
    if last:
        choices["Take the quiz"] = lambda: _take_quiz(ctx, topic)
        if topic.meta.exercise is not None:
            choices["Open the exercise"] = lambda: _open_topic_exercise(ctx, topic)
        choices["See the project idea"] = lambda: _show_projects(ctx, [topic])
    else:
        choices["Next page"] = lambda: index + 1
    prompts = topic.meta.design_prompts
    if prompts and (index == 0 or last):
        choices["Write a design"] = lambda: _write_a_design(ctx, prompts)
    if prompts and last:
        choices[_REVIEW_DESIGN] = lambda: _review_a_design(ctx, prompts)
    if index > 0:
        choices["Previous page"] = lambda: index - 1
    choices["Back to the course menu"] = lambda: _Course.MENU
    return choices


def _course_choice(
    ctx: AppContext, question: str, choices: dict[str, Callable[[], _CourseStep]]
) -> _CourseStep:
    """Ask which of the choices to take, and take it."""
    labels = list(choices)
    return choices[labels[ctx.ui.choose(question, labels)]]()


def _read(ctx: AppContext, topic: Topic, index: int) -> _CourseStep:
    """Show the topic's pages from `index` until the learner leaves the reader: back to the
    menu (_Course.MENU), or into the exercise (it is returned)."""
    if not topic.pages:
        raise NotFoundError(f"{topic.id} has no pages yet.")
    while True:
        _show_page(ctx, topic, index)
        ctx.progress.mark_page_read(topic.id, topic.pages[index].name)
        ctx.course_position = (topic.id, index)
        step: _CourseStep = _Course.STAY
        while step is _Course.STAY:
            step = _course_choice(ctx, "What next?", _page_choices(ctx, topic, index))
        if not isinstance(step, int):
            return step
        index = step


def _show_page(ctx: AppContext, topic: Topic, index: int) -> None:
    """Show a page of the topic. The first also says what the topic covers, the topics to read
    before it and the resources to prepare with; after the last come resources to read more.

    An id the content doesn't have is skipped (the validator reports it), so content that
    hasn't been validated still shows.
    """
    intro = None
    if index == 0:
        wanted = set(topic.meta.prerequisites)
        before = [t for t in ctx.content.topics.values() if t.id in wanted]  # course order
        intro = render.topic_intro(topic, before, _resources(ctx, topic.meta.prepare))
    markdown = topic.pages[index].read_text(encoding="utf-8")
    ctx.ui.show(render.lesson_page(topic, index, markdown, intro=intro))
    more = _resources(ctx, topic.meta.resources)
    if index == len(topic.pages) - 1 and more:
        ctx.ui.show(render.read_more(more))


def _resources(ctx: AppContext, resource_ids: Iterable[str]) -> list[Resource]:
    """The resources with these ids, in the same order, skipping any the content lacks."""
    found = (ctx.content.resources.get(resource_id) for resource_id in resource_ids)
    return [resource for resource in found if resource is not None]


def _follow(ctx: AppContext, step: _CourseStep, course_id: str) -> Exercise | None:
    """Carry on from where a flow in a course ended: the course's menu when it led there.
    Returns the exercise opened, if any."""
    if step is _Course.MENU:
        return course_menu(ctx, course_id)
    return step if isinstance(step, Exercise) else None


def _learn_a_topic(ctx: AppContext, chosen: Course) -> _CourseStep:
    """The course's topics with the learner's progress; the one chosen opens at its first
    unread page."""
    topics = _course_topics(ctx, chosen)
    ctx.ui.show(render.topic_list(_topic_statuses(ctx), topics, chosen))
    options = [t.meta.title for t in topics]
    choice = ctx.ui.choose("Which topic?", [*options, "Back to the course menu"])
    if choice == len(topics):
        return _Course.MENU
    topic = topics[choice]
    # None: every page is read, so from its first.
    return _read(ctx, topic, course.first_unread(topic, ctx.progress.pages_read()) or 0)


def _take_quiz(ctx: AppContext, topic: Topic) -> _CourseStep:
    _quiz(ctx, topic)
    return _Course.STAY  # the last page's choices again


def _quiz(ctx: AppContext, topic: Topic) -> list[RecallAnswer]:
    """Every question of the topic, easy to hard, then the score."""
    questions = course.quiz_questions(ctx.content.recall, topic.id)
    if not questions:
        ctx.ui.show(render.no_course_questions())
        return []
    answers = [_ask_and_record(ctx, question, offer_more=False) for question in questions]
    ctx.ui.show(render.quiz_result(sum(a.correct for a in answers), len(answers)))
    return answers


def _test_your_skills(ctx: AppContext, chosen: Course) -> _CourseStep:
    """The menu's test: every topic of the course or those picked, quick or full. Each question
    can go back to the course menu."""
    back = "Back to the course menu"
    topics = _course_topics(ctx, chosen)
    which = ["All topics", "Pick topics", back]
    picked = which[ctx.ui.choose("Test which topics?", which)]
    if picked == back:
        return _Course.MENU
    if picked == "Pick topics":
        topics = _pick_topics(ctx, chosen)
        if not topics:
            return _Course.MENU
    kinds: dict[str, CourseTestKind] = {"Quick": "quick", "Full": "full"}
    labels = [*kinds, back]
    question = "Quick (1 question per topic) or full (3 per topic)?"
    label = labels[ctx.ui.choose(question, labels)]
    if label == back:
        return _Course.MENU
    tested = _test(ctx, kinds[label], chosen, topics, random.Random())
    return _Course.MENU if tested is None else tested[1]


def _pick_topics(ctx: AppContext, chosen: Course) -> list[Topic]:
    """The course's topics the learner names, asked until each is found in the course; none
    when they name none."""
    ctx.ui.show(render.topic_list(_topic_statuses(ctx), _course_topics(ctx, chosen), chosen))
    while True:
        refs = split_topics(
            ctx.ui.ask_text(
                "Topics to test: numbers, ids or names, separated by commas (Enter: back)"
            )
        )
        if not refs:
            return []
        try:
            return _topics_named(ctx, refs, chosen.id)
        except AEPError as error:  # not found, or of another course
            ctx.ui.show(render.error(error))


def _topics_named(ctx: AppContext, refs: Sequence[str], course_id: str | None) -> list[Topic]:
    """Each topic named once, in course order, all of one course (see _find_topic for
    `course_id`). Raises NotFoundError for one that isn't there, and AEPError for topics of two
    courses."""
    if not refs:
        raise AEPError(
            "No topic was named.", hint="Give topic numbers, ids or names, separated by commas."
        )
    named = {topic.id: topic for topic in (_find_topic(ctx, ref, course_id) for ref in refs)}
    if len({topic.course for topic in named.values()}) > 1:
        raise AEPError(_MIXED_TEST)
    return [topic for topic in ctx.content.topics.values() if topic.id in named]


def _test(
    ctx: AppContext,
    kind: CourseTestKind,
    tested: Course,
    topics: Sequence[Topic],
    rng: random.Random,
) -> tuple[CourseTestResult, _CourseStep] | None:
    """Ask the test's questions on the course's topics given, store the results as a test of the
    course and show them, then offer the weakest topics' lessons and the course menu. Returns the
    result and where the learner chose to go, or None when there was nothing to ask."""
    picked = course.sample_test(
        ctx.content.recall, [topic.id for topic in topics], _TEST_QUESTIONS[kind], rng
    )
    if not picked:
        ctx.ui.show(render.no_course_questions())
        return None
    ctx.ui.show(render.test_start(len(picked)))
    # No "ask the AI" in a test: it would help with the answers still to come.
    answers = [(q, _ask_and_record(ctx, q, offer_more=False).correct) for q in picked]
    scores = course.score_test(answers)
    test_id = ctx.progress.record_course_test(kind, scores, course=tested.id)
    # weakest() can name a topic with every answer right; it isn't weak.
    weak = [t for t in course.weakest(scores) if scores[t][0] < scores[t][1]]
    ctx.ui.show(render.test_results(scores, weak, ctx.content.topics))
    choices: dict[str, Callable[[], _CourseStep]] = {}
    for topic_id in weak:
        topic = ctx.content.topics[topic_id]
        label = f"Start: {topic.meta.order} · {topic.meta.title}"
        choices[label] = lambda topic=topic: _read(ctx, topic, 0)
    choices["Back to the course menu"] = lambda: _Course.MENU
    step = _course_choice(ctx, "What next?", choices)
    return CourseTestResult(test_id, scores, weak), step


def _open_topic_exercise(ctx: AppContext, topic: Topic) -> Exercise | None:
    """Open the topic's exercise as `practice next --id` does; nothing for a topic without
    one."""
    if topic.meta.exercise is None:  # open_exercise would take that as "the next drill"
        return None
    exercise = open_exercise(ctx, exercise_id=topic.meta.exercise)
    if exercise is not None:
        show_exercise(ctx, exercise)
    return exercise


def _show_projects(ctx: AppContext, topics: Iterable[Topic]) -> _CourseStep:
    ctx.ui.show(render.projects(topics))
    return _Course.STAY  # the same question again


def _write_a_design(ctx: AppContext, prompts: Sequence[DesignPrompt]) -> _CourseStep:
    """The design prompt chosen, with its checklist and where to write the design (a template,
    if there is no file yet). An error is shown, and the reader goes on."""
    prompt = _pick_design(ctx, "Which design?", prompts)
    if prompt is not None:
        ctx.ui.show(render.design_prompt(prompt))
        path = _design_path(ctx, prompt.id)
        try:
            ctx.ui.show(render.design_file(path, created=_start_design(path, prompt)))
        except AEPError as error:
            ctx.ui.show(render.error(error))
    return _Course.STAY  # the last page's choices again


def _review_a_design(ctx: AppContext, prompts: Sequence[DesignPrompt]) -> _CourseStep:
    """The review of the design chosen from those with writing in their files, read as the
    learner asks, so one written meanwhile is there. With none, that is said, and where the
    files go. An error is shown, and the reader goes on."""
    written = [prompt for prompt in prompts if _has_design(ctx, prompt)]
    if not written:
        # The folder new files go to, unless every design's file is in the old one.
        folders = [_design_path(ctx, prompt.id).parent for prompt in prompts]
        new = _designs_folder(ctx)
        ctx.ui.show(render.no_design_written(new if new in folders else folders[0]))
        return _Course.STAY
    prompt = _pick_design(ctx, "Review which design?", written)
    if prompt is not None:
        try:
            # Held, as /ask holds it in the shell, so a save's check report can't print into
            # the review.
            with ctx.check_lock:
                review_design(ctx, prompt.id)
        except AEPError as error:
            ctx.ui.show(render.error(error))
    return _Course.STAY


def _pick_design(
    ctx: AppContext, question: str, prompts: Sequence[DesignPrompt]
) -> DesignPrompt | None:
    """The design prompt the learner picks by its text, shortened; None for "Back"."""
    labels = [
        textwrap.shorten(prompt.prompt, _DESIGN_LABEL_WIDTH, placeholder="…") for prompt in prompts
    ]
    choice = ctx.ui.choose(question, [*labels, "Back"])
    return prompts[choice] if choice < len(prompts) else None


def _design_prompt(ctx: AppContext, prompt_id: str) -> DesignPrompt:
    """The course's design prompt with this id. Raises NotFoundError naming those there are,
    close matches first."""
    prompts = {p.id: p for topic in ctx.content.topics.values() for p in topic.meta.design_prompts}
    if prompt_id in prompts:
        return prompts[prompt_id]
    close = difflib.get_close_matches(prompt_id, prompts)
    named = [*close, *(other for other in prompts if other not in close)]
    hint = f"Choose one of: {', '.join(named)}." if named else None
    raise NotFoundError(f"There is no design prompt called {prompt_id!r}.", hint=hint)


def _designs_folder(ctx: AppContext) -> Path:
    return ctx.workspace_root / "designs"


def _design_path(ctx: AppContext, prompt_id: str) -> Path:
    """Where the learner writes their design for a design prompt: in workspace/designs, or in
    the older workspace/course/system-design when the file is only there, where it stays."""
    path = _designs_folder(ctx) / f"{prompt_id}.md"
    old = ctx.workspace_root / "course" / "system-design" / f"{prompt_id}.md"
    # lexists: never raises, and a broken link counts as a file that is there.
    return old if not os.path.lexists(path) and os.path.lexists(old) else path


def _design_template(prompt: DesignPrompt) -> str:
    """A new design file: a heading naming the design, the prompt, then a heading for each
    checklist item with a blank line under it, to write in."""
    lines = [f"# Design: {prompt.id}", "", prompt.prompt.strip(), ""]
    for item in prompt.checklist:
        lines += [f"## {item}", ""]
    return "\n".join(lines) + "\n"


def _start_design(path: Path, prompt: DesignPrompt) -> bool:
    """Create the design file from the template, and its folder, unless the file is there.
    Whether it was created. AEPError, saying why, when either can't be created."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise AEPError(f"Couldn't create the folder ({error.strerror}): {path.parent}") from None
    try:
        # Exclusive mode: the learner's design can never be overwritten.
        with path.open("x", encoding="utf-8") as file:
            file.write(_design_template(prompt))
    except FileExistsError:
        return False
    except OSError as error:
        raise AEPError(f"Couldn't create the file ({error.strerror}): {path}") from None
    return True


def _design_text(path: Path) -> str | None:
    """A design file's text; None, unread, when it is certainly over _MAX_DESIGN_CHARS (see
    _MAX_DESIGN_BYTES). Raises OSError."""
    if path.stat().st_size > _MAX_DESIGN_BYTES:
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def _is_written(text: str, prompt: DesignPrompt) -> bool:
    """Whether a design file's text has anything in it: not blank, nor the template with only
    its spacing changed."""
    words = "".join(text.split())
    return bool(words) and words != "".join(_design_template(prompt).split())


def _has_design(ctx: AppContext, prompt: DesignPrompt) -> bool:
    """Whether the learner has written in their design file for the prompt. A file far too long
    counts, and so does one that can't be read: the review then says what is wrong."""
    path = _design_path(ctx, prompt.id)
    try:
        if not path.is_file():
            return False
        text = _design_text(path)
    except OSError:
        return True
    return text is None or _is_written(text, prompt)


def _course_page(ctx: AppContext) -> tuple[str, str] | None:
    """The titles of the course page last shown: its topic's and its own."""
    if ctx.course_position is None:
        return None
    topic_id, index = ctx.course_position
    topic = ctx.content.topics[topic_id]
    return topic.meta.title, topic.page_title(index)


def _topic_statuses(ctx: AppContext) -> dict[str, course.TopicStatus]:
    pages_read = ctx.progress.pages_read()
    cards = ctx.progress.recall_cards()
    solved = ctx.progress.solved()
    return {
        topic.id: course.topic_status(topic, pages_read, cards, solved, ctx.content.recall)
        for topic in ctx.content.topics.values()
    }


def _short_hint(
    ctx: AppContext, provider: Provider, exercise: Exercise, level: int, request: AIRequest
) -> str:
    """Hints 1 and 2: read whole before anything is shown, so solution code never is (see
    tutor.guarded_hint). A note follows a hint whose reply was cut off."""
    symbols = starter_symbols(exercise.starter_path.read_text(encoding="utf-8"))
    last: list[AIResponse] = []
    text = guarded_hint(request, symbols, lambda req: _reply(ctx, provider, req, last)).text
    ctx.ui.show(render.hint(level, text))
    ctx.progress.record_help(exercise.id, _HINT_KINDS[level], text)
    if last[-1].truncated:
        ctx.ui.show(render.sources_and_notes((), (_CUT_OFF,)))
    return text


def _reply(
    ctx: AppContext, provider: Provider, request: AIRequest, replies: list[AIResponse]
) -> str:
    """The model's whole reply, redacted, also added to replies; an error if it has no text."""
    with _ctrl_c_cancels(ctx), ctx.ui.busy("Thinking…"):
        response = ask_complete(ctx, request, provider=provider)
    replies.append(response)
    text = redact(response.text).strip()
    if not text:
        raise empty_reply_error()
    return text


@contextmanager
def _ctrl_c_cancels(ctx: AppContext) -> Iterator[None]:
    """Ctrl+C inside becomes Cancelled, after "(cancelled)", as in UI.stream_markdown."""
    try:
        yield
    except KeyboardInterrupt:
        ctx.ui.show(render.cancelled())
        raise Cancelled("Cancelled.") from None


def _walkthrough(
    ctx: AppContext, provider: Provider, exercise: Exercise, request: AIRequest
) -> str:
    """Hint 3, streamed. It counts as help once any text has arrived, however it ends."""
    ctx.ui.show(render.hint_heading(HINT_LEVELS))
    walkthrough = _Help(exercise.id, "hint3", lambda shown: shown)
    return _stream_answer(ctx, provider, request, counts_as=walkthrough).text


def _stream_answer(
    ctx: AppContext,
    provider: Provider,
    request: AIRequest,
    *,
    counts_as: _Help | None = None,
    guard: tuple[Sequence[str], str] | None = None,
) -> AIResponse:
    """Stream the answer as Markdown, then show its sources and notes; return it as shown.
    A reply cut off at the length limit ends with a note that says so, and so does one that
    was asked to search the web and cites nothing (the model chose not to search, or cited
    none of it).

    The counts_as help event is recorded as soon as the first non-blank text arrives, before
    it shows, so it counts however the stream ends, even if the app is killed. When the stream
    ends, the event's detail is updated to everything shown. guard, (the starter's symbols, a note),
    holds code blocks back until they are complete and replaces any that would give the
    solution away (see guards.guard_stream).

    Ctrl+C returns what was shown, quietly: the UI has said "(cancelled)". A stream that ends
    with no text is an error, and records nothing.
    """
    finished: list[AIResponse] = []
    shown_parts: list[str] = []
    event_id: int | None = None

    def texts() -> Iterator[str]:
        with closing(ask_provider(ctx, request, provider=provider)) as events:
            for event in events:
                if isinstance(event, Done):
                    finished.append(event.response)
                elif event.text:
                    yield event.text

    def chunks() -> Iterator[str]:
        nonlocal event_id
        # Closing this (on Ctrl+C) closes the provider's stream too.
        with closing(texts()) as source:
            for chunk in source if guard is None else guard_stream(source, *guard):
                shown_parts.append(chunk)
                if counts_as is not None and event_id is None and "".join(shown_parts).strip():
                    detail = counts_as.detail(redact("".join(shown_parts)).strip())
                    event_id = ctx.progress.record_help(
                        counts_as.exercise_id, counts_as.kind, detail
                    )
                yield chunk

    streamed = None
    try:
        streamed = ctx.ui.stream_markdown(chunks())
    except Cancelled:
        pass  # the UI has said "(cancelled)"; what was shown still counts
    finally:
        # Here, so it happens whether the stream ended, was cancelled or broke.
        shown = redact(streamed if streamed is not None else "".join(shown_parts)).strip()
        if counts_as is not None and event_id is not None:
            ctx.progress.update_help_detail(event_id, counts_as.detail(shown))
    if streamed is None:  # cancelled
        return AIResponse(shown)
    if not shown:
        raise empty_reply_error()
    response = replace(finished[-1], text=shown) if finished else AIResponse(shown)
    # Where the provider can't search at all, its fallback note already says so.
    searchable = provider.capabilities().web_search is not False
    if request.web_search and searchable and not response.citations:
        response = replace(response, notes=(*response.notes, _NO_SOURCES))
    if response.truncated:
        response = replace(response, notes=(*response.notes, _CUT_OFF))
    if response.citations or response.notes:
        ctx.ui.show(render.sources_and_notes(response.citations, response.notes))
    return response


def _ask_for_more(ctx: AppContext, question_id: str, response: str) -> None:
    """After a recall answer, "Ask the AI about this?". An error is shown and the round goes on."""
    try:
        # Held, as /ask holds it in the shell, so a save's check report can't print into
        # the answer. Nothing else in a recall round takes it.
        with ctx.check_lock:
            recall_more(ctx, question_id, response)
    except AEPError as error:
        ctx.ui.show(render.error(error))


def _open_unsolved_exercise(ctx: AppContext) -> Exercise | None:
    current = ctx.progress.current_exercise()
    exercise = ctx.content.exercises.get(current) if current is not None else None
    if exercise is None or ctx.progress.is_solved(exercise.id):
        return None
    return exercise


def _prep_input(
    ctx: AppContext, given: str | None, kind: Literal["resume", "job"]
) -> str | SourceText:
    """A checked path or URL (ingest.check_source), or pasted text; asked for when not given."""
    if given is None or not given.strip():
        question, paste = _PREP_INPUTS[kind]
        given = ctx.ui.ask_text(question)
        if not given.strip():
            return pasted_text(ctx.ui.ask_multiline(paste))
    return check_source(given, job=kind == "job")


def _origin(source: str | SourceText) -> str:
    return source.origin if isinstance(source, SourceText) else source_origin(source)


def _loaded(
    source: str | SourceText,
    load: Callable[[str, Provider | None], SourceText],
    provider: Provider,
) -> SourceText:
    return source if isinstance(source, SourceText) else load(source, provider)


def _key_source(provider: str) -> KeySource | None:
    """Where the provider's key is, or None. The key itself stays here."""
    found = find_key(provider)
    return None if found is None else found[1]


def _take_turns(questions: Iterable[RecallQuestion]) -> list[str]:
    """Ids round-robin across tracks, each track keeping the order it was given in."""
    by_track: dict[str, list[str]] = {}
    for question in questions:
        by_track.setdefault(question.track, []).append(question.id)
    return [qid for turn in zip_longest(*by_track.values()) for qid in turn if qid is not None]


def _ask_and_record(ctx: AppContext, question: RecallQuestion, *, offer_more: bool) -> RecallAnswer:
    """Ask a recall question, grade the answer, record it on the question's card and show
    whether it was right, with the explanation. With offer_more, and AI set up, then offer
    "Ask the AI about this?"."""
    response = _ask(ctx, question)
    correct = grade(question, response)
    ctx.progress.record_recall(question.id, correct)
    titles = [ctx.content.resources[r].title for r in question.resources]
    ctx.ui.show(render.answer_feedback(question, correct, titles))
    if offer_more and ctx.config is not None and ctx.ui.confirm(_ASK_MORE, default=False):
        _ask_for_more(ctx, question.id, response)
    return RecallAnswer(question.id, correct, response)


def _ask(ctx: AppContext, question: RecallQuestion) -> str:
    """Put the question to the learner and return the answer as text."""
    ctx.ui.show(render.question_card(question))
    if question.type == "multiple_choice":
        assert question.choices is not None  # guaranteed by RecallQuestion
        return question.choices[ctx.ui.choose("Pick one", question.choices)]
    return ctx.ui.ask_text("Your answer")


def _check_choice(name: str, value: str | None, allowed: tuple[str, ...]) -> None:
    """Reject an unknown value, which would otherwise quietly match nothing."""
    if value is not None and value not in allowed:
        raise AEPError(f"Unknown {name} {value!r}.", hint=f"Choose one of: {', '.join(allowed)}.")
