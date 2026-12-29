"""What the learner sees, as Rich renderables. Printing is the UI's job.

Styles stick to named colours and dim, which read well on dark and light terminals.
Text from exercises, test output and errors never goes through Rich markup, so brackets
in it show as typed. Error messages and test output can hold a key, so they go through
redact() here, whatever console shows them; RichUI redacts everything else it shows.
"""

from __future__ import annotations

import math
import re
import traceback
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from rich import box
from rich.cells import cell_len
from rich.columns import Columns
from rich.console import Console, ConsoleOptions, Group, RenderableType, RenderResult
from rich.markdown import BlockQuote, ListItem, Markdown, MarkdownElement, Paragraph
from rich.padding import Padding
from rich.panel import Panel
from rich.segment import Segment
from rich.style import Style
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from aep.ai.base import Citation
from aep.ai.capabilities import model_cap_message
from aep.ai.keys import KEY_ENV_VARS, KeySource
from aep.ai.redact import for_terminal, redact
from aep.checker import CheckedTest
from aep.config import PROVIDER_LABELS, RUNTIME_LABELS, AppConfig
from aep.content import (
    LEVELS,
    Course,
    DesignPrompt,
    Exercise,
    RecallQuestion,
    Resource,
    Topic,
    TopicGroup,
)
from aep.course import ExerciseStatus, TopicStatus
from aep.errors import AEPError
from aep.progress import CheckRecord, Stats
from aep.selection import TRACK_ORDER

if TYPE_CHECKING:  # services imports this module to show things
    from aep.ai.usage import RunCost
    from aep.services import CheckOutcome, CourseStats

TAGLINE = "Rebuild your coding recall. No AI first."
TAIL_LINES = 15  # of the output when code doesn't load, and of what a failing test printed
_HINT_NAMES = {1: "nudge", 2: "approach", 3: "walkthrough"}
_EXERCISE_STATUS: dict[ExerciseStatus, str] = {
    "unsolved": "not solved",
    "without_ai": "without AI",
    "with_help": "with help",
}


def exercise_card(
    ex: Exercise, solution_file: Path, hint_state: str, *, helped: bool
) -> RenderableType:
    """hint_state is "hints locked", "hints unlocked" or "hint {n}/3 used"; helped is whether
    any help with this exercise (a hint or an ask) has been recorded."""
    help_used = "with help" if helped else "no AI yet"
    return Group(
        Text.assemble(
            (f"[{ex.id}] ", "bold cyan"),
            (ex.meta.title, "bold"),
            f"   ({ex.meta.level}, ~{ex.meta.est_minutes} min, {help_used})",
        ),
        _unwrapped(f"  edit: {_display_path(solution_file)}"),
        Text(f"  {hint_state}", style="dim"),
    )


def check_report(
    outcome: CheckOutcome,
    *,
    shell: bool = False,  # name the hint command as the shell has it, not the CLI
    minutes_left: int | None = None,  # from services.session_minutes_left
) -> RenderableType:
    result, record = outcome.result, outcome.record
    total = len(result.tests)
    parts: list[RenderableType] = []

    if result.status in ("passed", "failed"):  # otherwise no test ran
        parts.append(_test_marks(result.tests))

    if result.status == "passed":
        parts.append(Text(f"✓ All {total} tests passed — {_how_solved(record)}", style="green"))
    elif result.status == "failed":
        failed = [test for test in result.tests if not test.passed]
        names = ", ".join(test.name for test in failed)
        parts.append(Text(f"{len(failed)} of {total} tests failing: {names}", style="red"))
        if failed:
            parts += _first_failure(failed[0])
    elif result.status == "timeout":
        seconds = f"{result.duration_s:.0f}"
        parts.append(
            Text(f"Tests timed out after {seconds}s — look for an infinite loop.", style="yellow")
        )
    else:
        # A collection error lists the test module as a failed test: never name it as one.
        parts.append(Text("Your code didn't load:", style="red"))
        tail = "\n".join(result.output.rstrip().splitlines()[-TAIL_LINES:])
        parts.append(_unwrapped(redact(tail)))

    if record.newly_unlocked:
        unlocked = "/hint unlocked" if shell else "Hints unlocked: run `practice hint`"
        parts.append(Text(unlocked, style="cyan"))
    if minutes_left is not None and record.newly_solved:
        parts.append(Text(f"≈{minutes_left} min left — /next for another", style="cyan"))
    if outcome.course_complete:
        prep = "/prep" if shell else "`practice prep`"
        parts.append(
            Text(
                f"You've finished every drill exercise. Try {prep} to get ready for a specific "
                "job.",
                style="cyan",
            )
        )
        if outcome.more_in_course:
            parts.append(_more_in_course(shell=shell))
    return Group(*parts)


def hint_heading(level: int) -> RenderableType:
    return Text(f"💡 Hint {level} of 3 · {_HINT_NAMES[level]}", style="bold cyan")


def hint(level: int, text: str) -> RenderableType:
    """A hint the model wrote, as Markdown under its heading."""
    return Group(hint_heading(level), markdown(text))


def markdown(text: str) -> RenderableType:
    """Text a model wrote, as Markdown.

    Redacted, and without control characters, before Markdown reads it: a link's address
    ends up in a style, where the UI's own cleaning can't see it.
    """
    return Markdown(for_terminal(text))


def sources_and_notes(citations: Sequence[Citation], notes: Sequence[str]) -> RenderableType:
    """The pages an answer cites, numbered, then any notes on how it was answered.

    Plain text, not links: a link's address would be kept in a style, past the UI's redaction.
    Each source stays on one line, so its address can be copied or clicked whole. A page's
    title and address, and the notes, lose any control characters (redact.for_terminal).
    """
    parts: list[RenderableType] = []
    if citations:
        parts.append(Text("Sources:", style="bold"))
        for number, citation in enumerate(citations, start=1):
            title = " ".join((citation.title or "").split())
            source = f"{title} — {citation.url}" if title else citation.url
            parts.append(_unwrapped(for_terminal(f"  {number}. {source}")))
    parts += [Text(for_terminal(note), style="dim") for note in notes]
    return Group(*parts)


def nothing_sent() -> RenderableType:
    return Text("Nothing was sent.")


def prep_step(text: str) -> RenderableType:
    """A line of progress while prep runs. It may name the company, which is model text."""
    return Text(text, style="dim")


def prep_written(folder: Path, warnings: Sequence[str]) -> RenderableType:
    """Where the prep documents are, then what to check: the warnings hold model text."""
    parts: list[RenderableType] = [
        _unwrapped(f"✓ Your prep documents are in {_display_path(folder)}", style="green"),
        Text(
            "Start with 01-gap-analysis.md. They are drafts: check each one against your "
            "resume before you use it."
        ),
    ]
    if warnings:
        parts.append(Text("Check these:", style="yellow"))
        parts += [Text(f"  • {warning}", style="yellow") for warning in warnings]
    return Group(*parts)


def prep_cost(cost: RunCost) -> RenderableType:
    """What a prep run used and cost (see _cost_line)."""
    return _cost_line(cost, "run")


def review_cost(cost: RunCost) -> RenderableType:
    """What a design review used and cost (see _cost_line)."""
    return _cost_line(cost, "review")


def _cost_line(cost: RunCost, what: str) -> RenderableType:
    """What a run of requests, "this <what>", used, summed over its requests, and about what that
    cost at list prices. When a request's usage is unknown, the figures are lower bounds, so the
    cost is rounded down; so is it when the provider may bill more searches than it listed.
    Without a known price there is no dollar figure."""
    used = cost.usage
    if not used.input_tokens:
        return Text(f"Your provider didn't say what this {what} used, so there's no cost estimate.")
    lead = f"This {what} used " + ("" if cost.complete else "at least ")
    lead += f"{used.input_tokens:,} tokens in and {used.output_tokens:,} out, and "
    if cost.complete and not cost.searches_complete:  # else "at least" is said already
        lead += "at least "
    lead += _web_searches(used.web_searches)
    if cost.dollars is None:
        return Text(f"{lead}. The app doesn't know this model's price, so there's no estimate.")
    if not (cost.complete and cost.searches_complete):
        cents = math.floor(round(cost.dollars * 100, 6))  # round first: 0.29 * 100 < 29
        return Text(f"{lead}: at least ${cents / 100:.2f} at list prices.")
    amount = f"about ${cost.dollars:.2f}" if cost.dollars >= 0.005 else "less than $0.01"
    return Text(f"{lead}: {amount} at list prices.")


def _web_searches(count: int) -> str:
    if count == 1:
        return "1 web search"
    return f"{count:,} web searches" if count else "no web searches"


def stats_table(stats: Stats) -> RenderableType:
    parts: list[RenderableType] = [
        Text(
            f"Solved without AI: {stats.without_ai}   With help: {stats.with_help}   "
            f"Streak: {_days(stats.streak)}"
        )
    ]
    if stats.by_track_level:
        table = Table("Track", "Level", "Without AI", "With help", box=box.SIMPLE)
        for track, level in sorted(stats.by_track_level, key=_track_level_order):
            count = stats.by_track_level[(track, level)]
            table.add_row(track, level, str(count.without_ai), str(count.with_help))
        parts.append(table)
    if stats.recall_answered:
        parts.append(
            Text(f"Recall: {stats.recall_correct} of {stats.recall_answered} answers correct")
        )
    return Group(*parts)


def course_stats(stats: CourseStats, topics: Mapping[str, Topic], course: Course) -> RenderableType:
    """The course part of the stats, headed with the course's title: the totals, each topic's
    progress and the latest test, with its score in each topic."""
    parts: list[RenderableType] = [
        Text(""),
        Text(f"{course.meta.title} course", style="bold"),
        Text(
            f"Topics finished: {stats.topics_finished} of {stats.topics}   "
            f"Pages read: {stats.pages_read} of {stats.pages}"
        ),
        topic_list(stats.statuses, topics.values(), course),
    ]
    test = stats.last_test
    if test is None:
        parts.append(Text("Last test: none yet"))
        return Group(*parts)
    correct = sum(right for right, _ in test.scores.values())
    asked = sum(count for _, count in test.scores.values())
    noun = "question" if asked == 1 else "questions"
    when = f"{test.taken_at:%Y-%m-%d} ({test.kind})"
    parts.append(Text(f"Last test: {when}: {correct} of {asked} {noun} correct"))
    if test.scores.keys() & topics.keys():
        parts.append(_scores_table(test.scores, topics))
    return Group(*parts)


def banner(stats: Stats) -> RenderableType:
    """The shell's welcome: the app's name and the learner's progress, then where to start."""
    progress = [f"{stats.without_ai} solved without AI"]
    if stats.streak:
        progress.insert(0, f"🔥 {stats.streak}-day streak")
    panel = Panel(
        Text.assemble(
            ("✻ AI Engineer Path", "bold"),
            "\n",
            (TAGLINE, "dim"),
            "\n",
            " · ".join(progress),
        ),
        box=box.ROUNDED,
        expand=False,
        padding=(0, 1),
    )
    return Group(
        panel,
        Text("Type /course for the courses, or /help for every command.", style="dim"),
    )


def code_block(code: str) -> RenderableType:
    """Python source, highlighted with the terminal's own colours and background."""
    return Syntax(code, "python", theme="ansi_dark", background_color="default")


def question_card(question: RecallQuestion) -> RenderableType:
    """A recall question and its code, set off from what came before."""
    parts: list[RenderableType] = [Text(""), Text(question.question, style="bold")]
    if question.code is not None:
        parts.append(code_block(question.code.rstrip()))
    return Group(*parts)


def answer_feedback(
    question: RecallQuestion, correct: bool, resource_titles: Sequence[str]
) -> RenderableType:
    verdict = (
        Text("✓ Correct", style="green")
        if correct
        else Text(f"✗ Not quite — answer: {question.answer}", style="red")
    )
    parts: list[RenderableType] = [verdict, Text(question.explanation.rstrip())]
    parts += [Text(f"  See: {title}", style="dim") for title in resource_titles]
    return Group(*parts)


def nothing_due() -> RenderableType:
    return Text("Nothing due — come back tomorrow.")


def course_track_not_started(track: str, *, shell: bool = False) -> RenderableType:
    """/recall on a track of course questions only, none of them asked yet: none is new to
    recall until a quiz or test in the course asks it."""
    where = "/course" if shell else "`practice course`"
    return Text(f"The {track} questions join recall once a quiz or test in {where} has asked them.")


def learn_results(topic: str, found: Sequence[Resource], topics: Sequence[str]) -> RenderableType:
    """The matching resources, or the topics there are when nothing matched."""
    if not found:
        return Group(Text(f"No resources match {topic!r}."), Text(f"Topics: {', '.join(topics)}"))
    return Group(*(line for resource in found for line in _resource_lines(resource)))


def course_menu_title(course: Course) -> str:
    """A course menu's heading, which the UI shows above its choices."""
    return course.meta.title


def course_test_label(course: Course) -> str:
    """The course menu's choice that tests the learner on the course."""
    return f"Test your {course.meta.subject} skills"


def course_choice(course: Course, topics: int, finished: int | None) -> str:
    """A course in the list to choose from: its title, its number of topics and how many of
    them are finished, or "not started" (finished None) when the learner has no progress in it:
    no page read, question answered or test taken."""
    count = "1 topic" if topics == 1 else f"{topics} topics"
    progress = "not started" if finished is None else f"{finished} finished"
    return f"{course.meta.title}   {count} · {progress}"


def no_course_topics() -> RenderableType:
    return Text("No course has topics yet.")


def topic_not_course(topic: Topic, owner: Course, named: Course) -> RenderableType:
    """Before a topic found by a ref that is also another course's id or title: whose topic it
    is, and how to open the course named."""
    return Text(
        f"This is {owner.meta.title}'s topic {topic.meta.order}. To open the {named.meta.title} "
        f"course, use --course {named.id}.",
        style="dim",
    )


def printed_topics(
    statuses: Mapping[str, TopicStatus],
    courses: Sequence[tuple[Course, Sequence[Topic]]],
    *,
    several_courses: bool = False,
) -> RenderableType:
    """Each course's title over the topic_list of its topics, then how to read a topic: what
    `practice course` prints without a terminal. With several courses to choose from (whether
    or not all are printed), it says how to name another than the first."""
    parts: list[RenderableType] = []
    for course, topics in courses:
        parts += [Text(course.meta.title, style="bold"), topic_list(statuses, topics, course)]
    which = ", of the first course unless `--course C` names another" if several_courses else ""
    parts.append(
        Text(
            f"`practice course N` prints a topic{which}. Run `practice course` in a terminal "
            "to read, take quizzes and test yourself.",
            style="dim",
        )
    )
    return Group(*parts)


def topic_list(
    statuses: Mapping[str, TopicStatus], topics: Iterable[Topic], course: Course | None = None
) -> RenderableType:
    """Each topic with the learner's progress in it: pages read, questions answered right of
    those answered, and how its exercise, if it has one, was solved. `statuses` is keyed by topic
    id. With the topics' course, the title of each of its groups that has one heads that group's
    topics."""
    table = Table("#", "Topic", "Pages read", "Questions right", "Exercise", box=box.SIMPLE)
    group: TopicGroup | None = None
    for topic in topics:
        previous, group = group, None if course is None else course.group(topic.meta.order)
        if group is not None and group is not previous and group.title:
            if table.rows:
                table.add_section()  # a blank line, in this box
            table.add_row(None, Text(group.title, style="bold"))
        status = statuses[topic.id]
        questions = f"{status.quiz_correct} of {status.quiz_asked}" if status.quiz_asked else "–"
        table.add_row(
            Text(str(topic.meta.order)),
            Text(topic.meta.title),
            Text(f"{status.pages_read} of {status.pages}"),
            Text(questions),
            Text("" if status.exercise is None else _EXERCISE_STATUS[status.exercise]),
        )
    return table


def lesson_page(
    topic: Topic, index: int, markdown: str, *, intro: RenderableType | None = None
) -> RenderableType:
    """One page of a topic (index from 0), under a line naming the topic and "page n of m",
    with `intro` (a topic_intro) between that line and the page.

    Code blocks take the terminal's own colours. Links show their address after the text:
    not every terminal shows a link, and a printed page keeps no link at all. In the page's
    text an address too long for a line is never cut in two (_PageMarkdown).
    """
    heading = Text.assemble(
        (f"{topic.meta.order} · {topic.meta.title}", "bold"),
        (f" · page {index + 1} of {len(topic.pages)}", "dim"),
    )
    page = _PageMarkdown(for_terminal(markdown), code_theme="ansi_dark", hyperlinks=False)
    return Group(Text(""), heading, *([] if intro is None else [intro]), page)


class _WholeWordParagraph(Paragraph):
    """A paragraph that wraps only between words, so that a long address stays whole."""

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        yield _run_on(_whole_word_lines(self.text, options.max_width, console.tab_size))


class _WholeWordItem(ListItem):
    """A list item whose lines aren't cut at the width: Rich's would drop the end of a long
    word in it."""

    def render_bullet(self, console: Console, options: ConsoleOptions) -> RenderResult:
        yield from self._marked(console, options, " • ", "markdown.item.bullet")

    def render_number(
        self, console: Console, options: ConsoleOptions, number: int, last_number: int
    ) -> RenderResult:
        marker = f"{number}".rjust(len(str(last_number)) + 1) + " "
        yield from self._marked(console, options, marker, "markdown.item.number")

    def _marked(
        self, console: Console, options: ConsoleOptions, marker: str, style_name: str
    ) -> RenderResult:
        """The item's lines, the first after `marker`, the others set in as far."""
        style = console.get_style(style_name, default="none")
        inner = options.update(width=options.max_width - len(marker))
        for n, line in enumerate(_uncropped_lines(console, self.elements, inner, self.style)):
            yield Segment(" " * len(marker) if n else marker, style)
            yield from line
            yield Segment.line()


class _WholeWordQuote(BlockQuote):
    """A block quote whose lines aren't cut at the width, as _WholeWordItem."""

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        inner = options.update(width=options.max_width - 4)
        for line in _uncropped_lines(console, self.elements, inner, self.style):
            yield Segment("▌ ", self.style)
            yield from line
            yield Segment.line()


class _PageMarkdown(Markdown):
    """A course page's Markdown, whose paragraphs, list items and quotes never cut a word in
    two. Headings and table cells still fold, as Rich does, and so do code blocks, whose
    lines validate keeps short: a test over the real pages catches an address one of them
    would break."""

    elements: ClassVar[dict[str, type[MarkdownElement]]] = {
        **Markdown.elements,
        "paragraph_open": _WholeWordParagraph,
        "list_item_open": _WholeWordItem,
        "blockquote_open": _WholeWordQuote,
    }


def _whole_word_lines(text: Text, width: int, tab_size: int) -> list[Text]:
    """The text's lines wrapped to `width` cells, between words only. A word wider than that
    gets a line of its own and stays whole, where Rich would cut it into pieces."""
    lines: list[Text] = []
    for line in text.split(allow_blank=True):
        line.expand_tabs(tab_size)
        for part in line.divide(_line_starts(line.plain, width)):
            part.rstrip()
            lines.append(part)
    return lines


def _line_starts(line: str, width: int) -> list[int]:
    """Where to start new lines so that each fits in `width` cells, breaking only between
    words. A word wider than the line starts a line of its own."""
    starts: list[int] = []
    used = 0
    for word in re.finditer(r"\s*\S+\s*", line):
        if used and used + cell_len(word.group().rstrip()) > width:
            starts.append(word.start())
            used = 0
        used += cell_len(word.group())
    return starts


def _run_on(lines: Iterable[Text]) -> Text:
    """Lines as one Text that Rich neither folds nor crops. A line too long for the terminal
    runs on and the terminal wraps it, so that it can be copied whole, as with the lines
    _unwrapped marks. Being a Text, it is still redacted as the UI renders it."""
    text = Text("\n").join(lines)
    text.overflow = "ignore"
    return text


def _uncropped_lines(
    console: Console, renderable: RenderableType, options: ConsoleOptions, style: Style
) -> Iterable[list[Segment]]:
    """A renderable's lines, as Console.render_lines gives them, but neither cut at the width
    nor padded out to it."""
    return Segment.split_lines(Segment.apply_style(console.render(renderable, options), style))


def topic_intro(
    topic: Topic, before: Sequence[Topic], prepare: Sequence[Resource]
) -> RenderableType:
    """What a topic covers, then the topics to read before it and the resources to prepare
    with, each only if there are any: the top of its first page. `before` comes in course
    order, `prepare` in the order to list them."""
    parts: list[RenderableType] = [Text(topic.meta.summary.strip())]
    if before:
        earlier = ", ".join(f"{t.meta.order} · {t.meta.title}" for t in before)
        parts.append(Text(f"Before this: {earlier}"))
    if prepare:
        parts.append(Text("To prepare:"))
        parts += [line for resource in prepare for line in _resource_lines(resource, 2)]
    return Group(*parts)


def read_more(resources: Sequence[Resource]) -> RenderableType:
    """The resources to read after a topic, for the end of its last page."""
    lines = [line for resource in resources for line in _resource_lines(resource, 2)]
    return Group(Text(""), Text("Read more:"), *lines)


def projects(topics: Iterable[Topic], *, heading: str | None = None) -> RenderableType:
    """Each topic's project idea: its brief, the skills it shows and its stretch goals. Under
    a heading, such as the topics' course's title, if one is given."""
    parts: list[RenderableType] = [] if heading is None else [Text(""), Text(heading, style="bold")]
    for topic in topics:
        project = topic.meta.project
        parts += [
            Text(""),
            Text.assemble(
                (project.title, "bold"), (f"   {topic.meta.order} · {topic.meta.title}", "dim")
            ),
            _indented(project.brief.rstrip()),
            _indented(f"Skills: {', '.join(project.skills)}"),
        ]
        if project.stretch:
            parts.append(_indented("Stretch goals:"))
            parts += [_Bullet(goal, 4) for goal in project.stretch]
    return Group(*parts)


def design_prompt(prompt: DesignPrompt) -> RenderableType:
    """A design prompt and the checklist a design for it is reviewed against."""
    parts: list[RenderableType] = [Text(""), Text(prompt.prompt.strip()), Text("Checklist:")]
    parts += [_Bullet(item, 2) for item in prompt.checklist]
    return Group(*parts)


def design_file(path: Path, *, created: bool) -> RenderableType:
    """Where the learner's design is, said once it is created, or as a reminder."""
    if not created:
        return _unwrapped(f"Your design file: {_display_path(path)}")
    return Group(
        _unwrapped(f"✓ Your design file is ready: {_display_path(path)}", style="green"),
        Text("It holds the prompt and a heading for each checklist item: write under them."),
    )


def design_not_written(path: Path) -> RenderableType:
    """For a design file that is empty, or still the template it started as."""
    return _unwrapped(f"You haven't written anything in {_display_path(path)} yet.")


def design_too_long(path: Path, limit: int, *, chars: int | None = None) -> RenderableType:
    """For a design file over a review's limit of characters: how many it has, or, for a file
    too big to be worth reading (chars None), that it has more."""
    count = f"more than {limit:,}" if chars is None else f"{chars:,}"
    return _unwrapped(
        f"{_display_path(path)} has {count} characters; a review takes at most {limit:,}."
    )


def no_design_written(folder: Path) -> RenderableType:
    """For a review asked for before any of the topic's designs has writing in it."""
    return Group(
        Text("You haven't written any of this topic's designs yet: \"Write a design\" starts one."),
        _unwrapped(f"Your design files go in {_display_path(folder)}"),
    )


def no_course_questions() -> RenderableType:
    return Text("There are no questions to ask yet.")


def quiz_result(correct: int, asked: int) -> RenderableType:
    """How a topic's quiz went, after its last answer."""
    return Group(Text(""), Text(f"Quiz: {correct} of {asked} correct", style="bold"))


def test_start(questions: int) -> RenderableType:
    """Before a test's first question: how many there are, and how to stop."""
    count = "1 question" if questions == 1 else f"{questions} questions"
    return Text(
        f"{count}. Ctrl+C stops the test: your answers so far stay on your recall cards, but no "
        "score is kept.",
        style="dim",
    )


def test_results(
    scores: Mapping[str, tuple[int, int]], weakest: Sequence[str], topics: Mapping[str, Topic]
) -> RenderableType:
    """A course test's score in each topic, in course order, and overall, then its weakest
    topics. `scores` holds (correct, asked) by topic id; `weakest` lists the topics to name
    as weak, weakest first: none means every answer was right."""
    right = sum(correct for correct, _ in scores.values())
    asked = sum(total for _, total in scores.values())
    share = f" ({round(100 * right / asked)}%)" if asked else ""
    parts: list[RenderableType] = [
        Text(""),
        Text("Test results", style="bold"),
        _scores_table(scores, topics),
        Text(f"Overall: {right} of {asked} correct{share}"),
        Text(""),
    ]
    if not weakest:
        parts.append(Text("No weak topics in this test."))
        return Group(*parts)
    parts.append(Text("Weakest topics:"))
    for topic_id in weakest:
        topic = topics[topic_id]
        right, asked = scores[topic_id]
        parts.append(
            _indented(f"• {topic.meta.order} · {topic.meta.title} ({right} of {asked})", 2)
        )
    return Group(*parts)


def nothing_left(
    *, filtered: bool, more_in_course: bool = False, shell: bool = False
) -> RenderableType:
    """No exercise to open: none matches the track and level asked for (filtered), or every
    drill exercise is solved. Then, with more_in_course, where the course's exercises are."""
    if filtered:
        return Text("No unsolved exercise matches that track and level. Try another.")
    solved = Text("You've solved every drill exercise. Nice work!", style="green")
    return Group(solved, _more_in_course(shell=shell)) if more_in_course else solved


def command_list(commands: Sequence[tuple[str, str]]) -> RenderableType:
    """The shell's commands as (usage, summary) pairs, for /help."""
    table = Table(box=None, show_header=False, padding=(0, 3, 0, 2))
    table.add_column(no_wrap=True)
    table.add_column()
    for usage, summary in commands:
        table.add_row(Text(usage, style="cyan"), Text(summary))
    return Group(table, Text("  Ctrl+C clears the line · Ctrl+D quits", style="dim"))


def unknown_command(name: str, suggestion: str | None) -> RenderableType:
    then = f"Did you mean /{suggestion}?" if suggestion else "Type /help for commands."
    return Text(f"Unknown command /{name}. {then}", style="red")


def did_you_mean(name: str) -> RenderableType:
    """For a command's name typed without its slash, which isn't sent as a question."""
    return Text(f"Did you mean /{name}?", style="yellow")


def type_help() -> RenderableType:
    return Text("Type /help for commands.", style="dim")


def cancelled() -> RenderableType:
    return Text("(cancelled)", style="dim")


def saved() -> RenderableType:
    return Text("● saved · running tests", style="dim")


def goodbye() -> RenderableType:
    return Text("Bye — see you tomorrow.")


def key_already_set(source: str) -> RenderableType:
    return Text(f"A key is already set (from {source}).")


def key_stored() -> RenderableType:
    return Text("Key stored in the system keychain.", style="green")


def model_needed() -> RenderableType:
    return Text("Enter a model name: the proxy has no default.", style="red")


def model_above_cap(model: str) -> RenderableType:
    return Text(f"{model_cap_message(model)} Enter another model name.", style="red")


def bad_base_url() -> RenderableType:
    return Text("The base URL must start with http:// or https:// and name a host.", style="red")


def remote_http_refused() -> RenderableType:
    return Text(
        "A LiteLLM proxy on another machine must use https://, so the key isn't sent in clear"
        " text.",
        style="red",
    )


def env_overrides(names: Sequence[str]) -> RenderableType:
    """A note that these AEP_ variables override what setup saved."""
    if len(names) == 1:
        named, verb = f"{names[0]} is", "it overrides"
    else:
        named, verb = f"{', '.join(names[:-1])} and {names[-1]} are", "they override"
    return Text(
        f"Note: {named} set in your environment, so {verb} what was just saved.", style="yellow"
    )


def config_saved(path: Path) -> RenderableType:
    return _unwrapped(f"Saved to {path}", style="dim")


def model_status(cfg: AppConfig, key_sources: Mapping[str, KeySource | None]) -> RenderableType:
    """The provider and model in use, then where each provider's key is (never the key)."""
    label = RUNTIME_LABELS.get(cfg.provider, cfg.provider)
    table = Table(box=None, show_header=False, padding=(0, 3, 0, 2))
    for provider, source in key_sources.items():
        if source is None:
            where = "no key"
        elif source == "env":
            where = f"key in {KEY_ENV_VARS[provider]}"
        else:
            where = "key in the keychain" if source == "keychain" else "key in .env"
        table.add_row(provider, PROVIDER_LABELS.get(provider, provider), where)
    return Group(
        Text(f"Using {label} · {cfg.model}"),
        table,
        Text("Switch with /model PROVIDER [MODEL].", style="dim"),
    )


def model_switched(label: str, model: str) -> RenderableType:
    return Text(f"✓ Now using {label} · {model}", style="green")


def connected(label: str, model: str) -> RenderableType:
    return Text(f"✓ Connected to {label} ({model})", style="green")


def call_failed(err: Exception) -> RenderableType:
    """A setup test call that raised something other than an AEPError (error() shows those)."""
    return _unwrapped(redact(f"Test call failed: {str(err) or type(err).__name__}"), style="red")


def error(err: AEPError) -> RenderableType:
    """The message, then the hint if there is one, in red. Paths in them stay whole."""
    lines = [str(err)] if err.hint is None else [str(err), err.hint]
    return _unwrapped(redact("\n".join(lines)), style="red")


def unexpected_error(err: Exception) -> RenderableType:
    """A failure that isn't the learner's doing: what it was, then where it was raised."""
    message = f"{type(err).__name__}: {err}" if str(err) else type(err).__name__
    parts: list[RenderableType] = [
        _unwrapped(redact(f"Something went wrong: {message}"), style="red")
    ]
    frames = traceback.extract_tb(err.__traceback__)
    if frames:
        last = frames[-1]
        parts.append(
            Text(f"  at {Path(last.filename).name}:{last.lineno} in {last.name}", style="dim")
        )
    return Group(*parts)


def _test_marks(tests: Sequence[CheckedTest]) -> RenderableType:
    """A ✓ or ✗ per test, side by side as far as the terminal is wide.

    A name too long for a whole line is cut short with "…": wrapping it would leave its
    mark behind.
    """
    marks = [("✓", "green") if test.passed else ("✗", "red") for test in tests]
    return Columns(
        [
            Text(f"{mark} {test.name}", style=style, no_wrap=True, overflow="ellipsis")
            for test, (mark, style) in zip(tests, marks, strict=True)
        ],
        padding=(0, 2),
    )


def _first_failure(test: CheckedTest) -> list[RenderableType]:
    """Its message in a panel, then the end of what it printed: print() is how to debug."""
    parts: list[RenderableType] = []
    if test.message:
        parts.append(
            Panel(
                Text(redact(test.message)),
                title=Text(test.name),
                title_align="left",
                border_style="red",
            )
        )
    if test.stdout:
        lines = test.stdout.splitlines()
        cut = f" (last {TAIL_LINES} lines)" if len(lines) > TAIL_LINES else ""
        parts.append(Text(f"Your output{cut}:", style="bold"))
        parts.append(_unwrapped(redact("\n".join(lines[-TAIL_LINES:]))))
    return parts


def _scores_table(scores: Mapping[str, tuple[int, int]], topics: Mapping[str, Topic]) -> Table:
    """A test's score in each topic, (correct, asked) by topic id, in course order. A topic the
    content no longer has is left out."""
    table = Table("#", "Topic", "Correct", box=box.SIMPLE)
    for topic in topics.values():
        if topic.id in scores:
            right, asked = scores[topic.id]
            table.add_row(
                Text(str(topic.meta.order)), Text(topic.meta.title), Text(f"{right} of {asked}")
            )
    return table


def _more_in_course(*, shell: bool) -> RenderableType:
    """For a learner with every drill solved and a course exercise left."""
    where = "/course" if shell else "`practice course`"
    return Text(f"The courses have more: {where}", style="cyan")


def _how_solved(record: CheckRecord) -> str:
    if not record.newly_solved:
        return "already solved"
    return "solved without AI" if record.solved_without_ai else "solved with help"


def _days(count: int) -> str:
    return f"{count} day" if count == 1 else f"{count} days"


def _track_level_order(key: tuple[str, str]) -> tuple[int, int, str, str]:
    track, level = key
    return (_position(TRACK_ORDER, track), _position(LEVELS, level), track, level)


def _position(order: Sequence[str], value: str) -> int:
    """Known values in their order, unknown ones after them."""
    return order.index(value) if value in order else len(order)


def _indented(text: str, spaces: int = 2) -> RenderableType:
    """Text set in from the left, its wrapped lines too."""
    return Padding(Text(text), (0, 0, 0, spaces))


class _Bullet:
    """An item after a bullet, set in by `spaces`. Its wrapped lines line up under its text,
    not under the bullet, and a word too long for a line stays whole (_whole_word_lines)."""

    def __init__(self, text: str, spaces: int) -> None:
        self.text = text
        self.spaces = spaces

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        first, rest = " " * self.spaces + "• ", " " * (self.spaces + 2)
        width = options.max_width - len(rest)
        lines = _whole_word_lines(Text(self.text), width, console.tab_size)
        yield _run_on(Text.assemble(rest if n else first, line) for n, line in enumerate(lines))


def _resource_lines(resource: Resource, indent: int = 0) -> list[RenderableType]:
    """A resource's title, type and cost; its address, whole on its own line for copying;
    then its note, if it has one. Set in by `indent` spaces, the address and note by 2 more,
    wrapped lines too."""
    title = Text.assemble((resource.title, "bold"), f"   ({resource.type}, {resource.cost})")
    lines = [_set_in(title, indent), _unwrapped(f"{' ' * (indent + 2)}{resource.url}")]
    if resource.note:
        lines.append(_set_in(Text(resource.note.rstrip(), style="dim"), indent + 2))
    return lines


def _set_in(text: Text, spaces: int) -> RenderableType:
    """Like _indented, without padding the lines out to the console's width."""
    return Padding(text, (0, 0, 0, spaces), expand=False) if spaces else text


def _unwrapped(text: str, style: str = "") -> RenderableType:
    """Lines Rich must not fold, so paths in them stay whole for copying and clicking.

    Printed without cropping, a long line runs on and the terminal wraps it. The Group
    matters: Console.print merges bare Text arguments into a new Text, dropping no_wrap.
    """
    return Group(Text(text, style=style, no_wrap=True, overflow="ignore"))


def _display_path(path: Path) -> str:
    """Relative to the current folder when the file is inside it, otherwise absolute."""
    absolute, here = path.resolve(), Path.cwd().resolve()
    return str(absolute.relative_to(here) if absolute.is_relative_to(here) else absolute)
