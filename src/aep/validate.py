"""Check that the content folder is sound: run by `practice dev validate` and CI."""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from rich.cells import cell_len

from aep.ai.redact import redact
from aep.checker import CheckResult, run_tests
from aep.content import (
    ContentBundle,
    ContentError,
    Course,
    Exercise,
    Topic,
    TopicGroup,
    load_content,
)
from aep.course import course_topics
from aep.selection import TRACK_ORDER

LEETCODE_PREFIX = "https://leetcode.com/problems/"
MAX_WHY_CHARS = 200
MIN_TOPIC_QUESTIONS = 6
CHECKLIST_ITEMS = (5, 8)  # of a problem's design prompt: (min, max)
# The widest line a code block shows whole in the reader on an 80-column terminal: the block
# is padded one cell on each side.
MAX_FENCED_WIDTH = 78
# A code fence: what comes before it on the line (indentation, quote or list markers), three or
# more backticks or tildes, then the info string. A backtick fence's info string holds no
# backtick: a line such as ```x``` is inline code.
_FENCE = re.compile(
    r"(?P<before>(?:[ \t>]|(?:[-*+]|\d{1,9}[.)])[ \t])*)"
    r"(?P<marker>`{3,}(?=[^`]*$)|~{3,})(?P<info>.*)"
)


@dataclass(frozen=True)
class Report:
    problems: list[str]  # each starts with the item id or file
    counts: dict[tuple[str, str, str], int]  # (kind "exercise"|"recall", track, level) -> count


def validate_content(root: Path, *, run: bool = True) -> Report:
    """Return every problem found. With run, the exercises' code is executed too.

    Content that does not load is reported on its own: the other checks need it to load.
    """
    if not root.is_dir():
        return Report([f"content folder not found: {root}"], {})
    problems = (
        _folders_without_meta(root) + _folders_without_course(root) + _folders_without_topic(root)
    )
    try:
        bundle = load_content(root)
    except ContentError as error:
        return Report(problems + error.problems, {})

    for exercise in bundle.exercises.values():
        problems += _check_exercise(exercise, run=run)
    problems += _check_courses(bundle)
    problems += _unknown_resources(bundle)
    return Report(problems, _count(bundle))


def _folders_without_meta(root: Path) -> list[str]:
    """The loader finds exercises by meta.yaml, so a folder without one would go unnoticed."""
    return [
        f"{folder.relative_to(root).as_posix()}: missing meta.yaml"
        for folder in _folders(root, "exercises/*/*")
        if not (folder / "meta.yaml").is_file()
    ]


def _folders_without_course(root: Path) -> list[str]:
    """The loader finds courses by course.yaml, in the same way."""
    return [
        f"{folder.relative_to(root).as_posix()}: missing course.yaml"
        for folder in _folders(root, "courses/*")
        if not (folder / "course.yaml").is_file()
    ]


def _folders_without_topic(root: Path) -> list[str]:
    """And a course's topics by topic.yaml."""
    return [
        f"{folder.relative_to(root).as_posix()}: missing topic.yaml"
        for folder in _folders(root, "courses/*/*")
        if not (folder / "topic.yaml").is_file()
    ]


def _folders(root: Path, pattern: str) -> list[Path]:
    """The folders matching pattern, leaving out hidden ones and ones such as __pycache__."""
    return [
        folder
        for folder in sorted(root.glob(pattern))
        if folder.is_dir()
        and not any(part.startswith((".", "__")) for part in folder.relative_to(root).parts)
    ]


def _check_courses(bundle: ContentBundle) -> list[str]:
    problems = _shared_between_courses(bundle)
    for course in bundle.courses.values():
        topics = course_topics(bundle, course.id)
        problems += _check_orders(course, topics)
        problems += _check_groups(course, topics)
        for topic in topics.values():
            problems += _check_topic(topic, course, topics, bundle)
    problems += _duplicate_topic_slugs(bundle)
    problems += _duplicate_design_prompts(bundle)
    problems += _check_question_topics(bundle)
    return problems


def _shared_between_courses(bundle: ContentBundle) -> list[str]:
    """Each course has its own place in the order, topic prefix, recall track and exercise
    track."""
    problems = []
    first: dict[tuple[str, object], str] = {}  # each (field, value), to the course it is first in
    for course in bundle.courses.values():
        meta = course.meta
        for name, value, shown in (
            ("order", meta.order, str(meta.order)),
            ("topic_prefix", meta.topic_prefix, repr(meta.topic_prefix)),
            ("recall_track", meta.recall_track, repr(meta.recall_track)),
            ("exercise_track", meta.exercise_track, repr(meta.exercise_track)),
        ):
            if value is None:
                continue
            owner = first.setdefault((name, value), course.id)
            if owner != course.id:
                problems.append(
                    f"{course.id}: {name} {shown} is already {owner}'s; each course needs its own"
                )
        if meta.exercise_track in TRACK_ORDER:
            problems.append(
                f"{course.id}: exercise_track {meta.exercise_track!r} is a drill track;"
                " a course needs one of its own"
            )
    return problems


def _check_question_topics(bundle: ContentBundle) -> list[str]:
    """A course's quiz questions are its recall track's: each names one of its topics, and a
    question on any other track names none."""
    problems = []
    courses: dict[str, set[str]] = {}  # each course recall track, to the ids of its courses
    for course in bundle.courses.values():
        courses.setdefault(course.meta.recall_track, set()).add(course.id)
    for question in bundle.recall.values():
        track, wanted = question.track, question.topic
        if wanted is None:
            if track in courses:
                problems.append(
                    f"{question.id}: no topic; every {track} question belongs to a course topic"
                )
        elif track not in courses:
            problems.append(
                f"{question.id}: topic {wanted!r}, but no course takes {track} questions"
            )
        elif wanted not in bundle.topics:
            problems.append(f"{question.id}: unknown topic {wanted!r}")
        elif bundle.topics[wanted].course not in courses[track]:
            names = ", ".join(sorted(courses[track]))
            problems.append(
                f"{question.id}: topic {wanted!r} is not a topic of {names},"
                f" the course for {track} questions"
            )
    return problems


def _check_orders(course: Course, topics: dict[str, Topic]) -> list[str]:
    """Each course numbers its topics 1 to N."""
    orders = [topic.meta.order for topic in topics.values()]
    if orders == list(range(1, len(orders) + 1)):
        return []
    found = ", ".join(map(str, orders))
    return [f"{course.id}: topic orders must be 1 to {len(orders)} with no gaps: {found}"]


def _check_groups(course: Course, topics: dict[str, Topic]) -> list[str]:
    """The groups run on from topic 1 with no gap or overlap, and hold every topic.

    Only a draft course, still being written, may have groups that run past its last topic.
    """
    problems = []
    expected = 1  # the topic the next group should start at
    for number, group in enumerate(course.meta.groups, start=1):
        if group.first != expected:
            how = "leaving a gap" if group.first > expected else "overlapping an earlier group"
            problems.append(
                f"{course.id}: group {number} starts at topic {group.first}, {how};"
                f" it should start at {expected}"
            )
        expected = max(expected, group.last + 1)
    end = max(group.last for group in course.meta.groups)
    last = max((topic.meta.order for topic in topics.values()), default=0)
    if end > last and not course.meta.draft:
        but = f"the last topic is {last}" if last else "it has no topics"
        problems.append(f"{course.id}: the groups run to topic {end}, but {but}")
    problems += [
        f"{topic.id}: in no group; the groups of {course.id} end at topic {end}"
        for topic in topics.values()
        if topic.meta.order > end
    ]
    return problems


def _check_topic(
    topic: Topic, course: Course, topics: dict[str, Topic], bundle: ContentBundle
) -> list[str]:
    """Check one of the course's topics; `topics` are all of the course's."""
    problems = []
    meta, folder = topic.meta, topic.dir.name
    if folder.partition("-")[0] != f"{meta.order:02}":
        problems.append(f"{topic.id}: order: {meta.order} does not match folder {folder!r}")

    group = course.group(meta.order)  # None if the groups are wrong, which is reported
    if group is not None:
        problems += _check_group_rules(topic, group, course, bundle)
    # The loader takes only NN-*.md as pages, so anything else would be silently left out.
    known = {"topic.yaml", *(page.name for page in topic.pages)}
    problems += [
        f"{topic.id}: not a page name: {entry.name}; pages are NN-page-slug.md"
        for entry in sorted(topic.dir.iterdir())
        if entry.name not in known and not entry.name.startswith((".", "__"))
    ]
    diagram = False  # whether any page has a ```text block
    for page in topic.pages:
        try:
            text = page.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            problems.append(f"{topic.id}: {page.name} is not valid UTF-8")
            continue
        lines = text.splitlines()
        blocks = _code_blocks(lines)
        diagram = diagram or any(
            block.info.split()[:1] == ["text"] and any(line.strip() for _, line in block.lines)
            for block in blocks
        )
        if not _has_one_heading_first(lines, blocks):
            problems.append(
                f"{topic.id}: {page.name}: needs exactly one '# ' heading, on the first line"
            )
        # The reader sets a nested block in further, so it holds less than the width below.
        problems += [
            f"{topic.id}: {page.name}: line {block.start}: start code blocks at the left margin,"
            " not inside a list or quote"
            for block in blocks
            if block.nested
        ]
        problems += [
            f"{topic.id}: {page.name}: line {number} is {width} cells wide;"
            f" a line in a code block fits {MAX_FENCED_WIDTH}"
            for block in blocks
            for number, line in block.lines
            # The reader shows a tab as spaces up to the next multiple of four.
            if (width := cell_len(line.expandtabs(4))) > MAX_FENCED_WIDTH
        ]
    if group is not None and group.kind == "problems" and not diagram:
        problems.append(f"{topic.id}: a problems topic needs at least one ```text diagram")

    for earlier in meta.prerequisites:
        other = topics.get(earlier)
        if other is None or other.meta.order >= meta.order:
            problems.append(
                f"{topic.id}: prerequisite {earlier!r} is not an earlier topic of {course.id}"
            )

    questions = [q for q in bundle.recall.values() if q.topic == topic.id]
    if len(questions) < MIN_TOPIC_QUESTIONS:
        problems.append(
            f"{topic.id}: needs at least {MIN_TOPIC_QUESTIONS} questions, found {len(questions)}"
        )
    elif len({q.level for q in questions}) < 2:
        problems.append(f"{topic.id}: its questions need at least two levels")
    return problems


def _check_group_rules(
    topic: Topic, group: TopicGroup, course: Course, bundle: ContentBundle
) -> list[str]:
    """The rules the topic's group sets: how many pages, and whether it has an exercise."""
    problems = []
    low, high = group.pages
    if not low <= len(topic.pages) <= high:
        problems.append(f"{topic.id}: needs {low} to {high} pages, found {len(topic.pages)}")
    exercise_id, track = topic.meta.exercise, course.meta.exercise_track
    if group.kind == "problems":
        if exercise_id is not None:
            problems.append(f"{topic.id}: a problems topic has no exercise; found {exercise_id!r}")
        problems += _check_problem_prompt(topic)
    elif exercise_id is None:
        problems.append(f"{topic.id}: needs an exercise in the {track} track")
    else:
        exercise = bundle.exercises.get(exercise_id)
        if exercise is None or exercise.meta.track != track:
            problems.append(
                f"{topic.id}: exercise {exercise_id!r} is not an exercise in the {track} track"
            )
    return problems


def _check_problem_prompt(topic: Topic) -> list[str]:
    """A problem has one design prompt, named for its topic, with a full checklist."""
    problems = []
    prompts = topic.meta.design_prompts
    if len(prompts) != 1:
        problems.append(
            f"{topic.id}: a problems topic has exactly one design prompt, found {len(prompts)}"
        )
    prefix = f"dp-{topic.id.partition('-')[0]}-"
    low, high = CHECKLIST_ITEMS
    for prompt in prompts:
        if not prompt.id.startswith(prefix):
            problems.append(
                f"{topic.id}: design prompt id {prompt.id!r} does not start with {prefix!r}"
            )
        if not low <= len(prompt.checklist) <= high:
            problems.append(
                f"{topic.id}: {prompt.id}: needs {low} to {high} checklist items,"
                f" found {len(prompt.checklist)}"
            )
    return problems


def _duplicate_topic_slugs(bundle: ContentBundle) -> list[str]:
    """A topic opens by its slug, the id after its first hyphen, so no two share one."""
    problems = []
    first: dict[str, str] = {}  # each slug, to the topic it is first in
    for topic_id in bundle.topics:
        slug = topic_id.partition("-")[2]
        owner = first.setdefault(slug, topic_id)
        if owner != topic_id:
            problems.append(f"{topic_id}: duplicate topic slug {slug!r} (also in {owner})")
    return problems


def _duplicate_design_prompts(bundle: ContentBundle) -> list[str]:
    """A design prompt's id names the learner's design file, so it is unique across courses."""
    problems = []
    first: dict[str, str] = {}  # each design prompt id, to the topic it is first in
    for topic in bundle.topics.values():
        for prompt in topic.meta.design_prompts:
            if prompt.id not in first:
                first[prompt.id] = topic.id
                continue
            also = "" if first[prompt.id] == topic.id else f" (also in {first[prompt.id]})"
            problems.append(f"{topic.id}: duplicate design prompt id {prompt.id!r}{also}")
    return problems


class _Block(NamedTuple):
    """A fenced code block of a page. Its lines are numbered from 1."""

    start: int  # the line of the opening fence
    nested: bool  # indented, or inside a list or quote
    info: str
    lines: list[tuple[int, str]]  # without the fences


def _code_blocks(lines: list[str]) -> list[_Block]:
    """Each fenced code block. A block with no closing fence runs to the end."""
    blocks: list[_Block] = []
    fence = ""  # the marker of the code block we are inside, if any
    for number, line in enumerate(lines, start=1):
        found = _FENCE.match(line)
        if fence:
            # Only the same character, at least as many and with nothing after, closes it. A
            # block at the margin is closed by a fence indented three spaces at most.
            if (
                found
                and found["marker"].startswith(fence)
                and not found["info"].strip()
                and (blocks[-1].nested or found["before"] in ("", " ", "  ", "   "))
            ):
                fence = ""
            else:
                blocks[-1].lines.append((number, line))
        elif found:
            fence = found["marker"]
            blocks.append(_Block(number, bool(found["before"]), found["info"].strip(), []))
    return blocks


def _has_one_heading_first(lines: list[str], blocks: Iterable[_Block]) -> bool:
    """Whether the first line is "# <title>" and no later line outside a code block is one."""
    if not lines or not lines[0].startswith("# ") or not lines[0][2:].strip():
        return False
    code = {number for block in blocks for number, _ in block.lines}
    return not any(
        line.startswith("# ") and number not in code
        for number, line in enumerate(lines[1:], start=2)
    )


def _check_exercise(ex: Exercise, *, run: bool) -> list[str]:
    problems = []
    files = (ex.prompt_path, ex.starter_path, ex.reference_path, ex.test_path)
    missing = {path for path in files if not path.is_file()}
    problems += [f"{ex.id}: missing {path.name}" for path in files if path in missing]

    if ex.prompt_path not in missing:
        try:
            if "## Examples" not in ex.prompt_text():
                problems.append(f"{ex.id}: prompt.md has no '## Examples' section")
        except UnicodeDecodeError:
            problems.append(f"{ex.id}: prompt.md is not valid UTF-8")
    link = ex.meta.leetcode_link
    if link is not None and not link.startswith(LEETCODE_PREFIX):
        problems.append(f"{ex.id}: leetcode_link must start with {LEETCODE_PREFIX}")

    if run and ex.test_path not in missing:
        if ex.reference_path not in missing:
            result = run_tests(ex.test_path, ex.reference_path)
            if not result.all_passed:
                names = ", ".join(result.failed_names) or result.status
                why = _why(result)
                detail = f" ({why})" if why else ""
                problems.append(f"{ex.id}: reference solution fails: {names}{detail}")
        if ex.starter_path not in missing and run_tests(ex.test_path, ex.starter_path).all_passed:
            problems.append(f"{ex.id}: starter passes all tests")
    return problems


def _why(result: CheckResult) -> str:
    """One line on why a run failed: the first failure message, or else from the output.

    A file that does not import only has the message "collection failure", so the output's
    last "E " line, which names the exception, is used instead; without one, its last
    non-blank line. Empty if the run printed nothing.
    """
    message = next((test.message for test in result.tests if not test.passed), "")
    if message in ("", "collection failure"):
        lines = [line for line in result.output.splitlines() if line.strip()]
        errors = [line.removeprefix("E ") for line in lines if line.startswith("E ")]
        message = (errors or lines or [""])[-1]
    why = redact(" ".join(message.split()))  # before the cut, which could split a key
    return why if len(why) <= MAX_WHY_CHARS else why[: MAX_WHY_CHARS - 1] + "…"


def _unknown_resources(bundle: ContentBundle) -> list[str]:
    cited = [(ex.id, ex.meta.resources) for ex in bundle.exercises.values()]
    cited += [(question.id, question.resources) for question in bundle.recall.values()]
    cited += [(t.id, t.meta.prepare + t.meta.resources) for t in bundle.topics.values()]
    return [
        f"{item_id}: unknown resource {rid!r}"
        for item_id, rids in cited
        for rid in rids
        if rid not in bundle.resources
    ]


def _count(bundle: ContentBundle) -> dict[tuple[str, str, str], int]:
    keys = [("exercise", ex.meta.track, ex.meta.level) for ex in bundle.exercises.values()]
    keys += [("recall", question.track, question.level) for question in bundle.recall.values()]
    return dict(Counter(keys))
