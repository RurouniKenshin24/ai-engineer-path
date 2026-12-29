"""Content models, and the loader for exercises, recall questions, resources, courses and
their topics.

The loader checks shape and naming only. Running the exercises' code is the
validator's job.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Literal, get_args

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from aep.errors import AEPError

Level = Literal["easy", "medium", "hard"]
LEVELS: tuple[Level, ...] = get_args(Level)
ExerciseTrack = Literal["python", "practical", "algorithms", "ai", "system-design"]
RecallTrack = Literal["python", "algorithms", "ai-engineering", "system-design"]


class ExerciseMeta(BaseModel, extra="forbid"):
    id: str = Field(pattern=r"^(py|pt|al|ai|sd)-\d{2}-[a-z0-9-]+$")
    title: str
    track: ExerciseTrack
    pattern: str
    level: Level
    est_minutes: int = Field(ge=1, le=90)
    language: Literal["python"] = "python"
    tags: list[str] = []
    leetcode_link: str | None = None
    resources: list[str] = []


@dataclass(frozen=True)
class Exercise:
    meta: ExerciseMeta
    dir: Path

    @property
    def id(self) -> str:
        return self.meta.id

    @property
    def prompt_path(self) -> Path:
        return self.dir / "prompt.md"

    @property
    def starter_path(self) -> Path:
        return self.dir / "starter.py"

    @property
    def reference_path(self) -> Path:
        return self.dir / "reference.py"

    @property
    def test_path(self) -> Path:
        return self.dir / "test_solution.py"

    def prompt_text(self) -> str:
        return self.prompt_path.read_text(encoding="utf-8")


class RecallQuestion(BaseModel, extra="forbid"):
    id: str = Field(pattern=r"^(py|al|ai|sd)-r\d{3}$")
    track: RecallTrack
    level: Level
    type: Literal["multiple_choice", "output", "short"]
    question: str
    code: str | None = None
    choices: list[str] | None = Field(default=None, min_length=2, max_length=6)
    answer: str
    accept: list[str] = []  # extra accepted answers for "short"
    explanation: str
    resources: list[str] = []
    topic: str | None = None  # the course topic the question belongs to
    course: bool = False

    @model_validator(mode="after")
    def check_topic(self) -> "RecallQuestion":
        # Any track may carry a topic: the courses, not this model, say which tracks are theirs.
        if self.course and self.topic is None:
            raise ValueError("a course question needs a topic")
        return self

    @model_validator(mode="after")
    def check_choices(self) -> "RecallQuestion":
        if self.accept and self.type != "short":
            raise ValueError("accept is only allowed for short")
        if self.type != "multiple_choice":
            if self.choices is not None:
                raise ValueError("choices are only allowed for multiple_choice")
        elif self.choices is None:
            raise ValueError("choices are required for multiple_choice")
        elif self.answer not in self.choices:
            raise ValueError("answer must be one of the choices")
        elif len({" ".join(c.casefold().split()) for c in self.choices}) < len(self.choices):
            raise ValueError("choices must be different (ignoring case and spacing)")
        return self


class Resource(BaseModel, extra="forbid"):
    id: str
    title: str
    url: str
    type: Literal["course", "repo", "video", "blog", "book"]
    cost: Literal["free", "paid"]
    topics: list[str] = Field(min_length=1)
    note: str | None = None

    @field_validator("url")
    @classmethod
    def check_https(cls, url: str) -> str:
        if not url.startswith("https://"):
            raise ValueError("must start with https://")
        return url


class Project(BaseModel, extra="forbid"):
    title: str
    brief: str
    skills: list[str] = Field(min_length=1)
    stretch: list[str] = []


class DesignPrompt(BaseModel, extra="forbid"):
    id: str = Field(pattern=r"^dp-[a-z]?\d{2}-[a-z0-9-]+$")
    prompt: str
    checklist: list[str] = Field(min_length=3)


class CourseTopic(BaseModel, extra="forbid"):
    id: str = Field(pattern=r"^[a-z]\d{2}-[a-z0-9-]+$")  # the course's topic prefix, then folder
    order: int = Field(ge=1)
    title: str
    summary: str
    est_minutes: int = Field(ge=5, le=120)
    checked: date  # when the pages' facts were last checked
    prerequisites: list[str] = []  # earlier topics
    prepare: list[str] = []  # resources to study first
    resources: list[str] = []  # resources to read more
    exercise: str | None = None  # whether a topic needs one depends on its group's kind
    project: Project
    design_prompts: list[DesignPrompt] = []


@dataclass(frozen=True)
class Topic:
    meta: CourseTopic
    dir: Path
    pages: tuple[Path, ...]
    course: str  # the course's id

    @property
    def id(self) -> str:
        return self.meta.id

    def page_title(self, index: int) -> str:
        """The page's heading: its first line, without the "# "."""
        lines = self.pages[index].read_text(encoding="utf-8").splitlines()
        return lines[0].removeprefix("# ").strip() if lines else ""


class TopicGroup(BaseModel, extra="forbid"):
    """A run of a course's topics, such as its lessons or its problems."""

    title: str | None = None
    first: int = Field(ge=1)  # topic orders, inclusive
    last: int = Field(ge=1)
    kind: Literal["lessons", "problems"]
    pages: tuple[int, int]  # how many pages each of its topics has: (min, max)

    @model_validator(mode="after")
    def check_ranges(self) -> "TopicGroup":
        if self.last < self.first:
            raise ValueError("last must not be before first")
        if not 1 <= self.pages[0] <= self.pages[1]:
            raise ValueError("pages must be [min, max], with 1 <= min <= max")
        return self


class CourseMeta(BaseModel, extra="forbid"):
    id: str = Field(pattern=r"^[a-z][a-z0-9-]+$")
    title: str  # "System design"
    subject: str  # for mid-sentence: "system design"
    order: int = Field(ge=1)  # position among the courses
    draft: bool = False  # still being written
    topic_prefix: str = Field(pattern=r"^[a-z]$")  # its topic ids are <prefix><NN>-<slug>
    recall_track: RecallTrack
    exercise_track: ExerciseTrack | None = None
    groups: list[TopicGroup] = Field(min_length=1)

    @model_validator(mode="after")
    def check_exercise_track(self) -> "CourseMeta":
        if self.exercise_track is None and any(g.kind == "lessons" for g in self.groups):
            raise ValueError("a course with a lessons group needs an exercise_track")
        return self


@dataclass(frozen=True)
class Course:
    meta: CourseMeta
    dir: Path

    @property
    def id(self) -> str:
        return self.meta.id

    def group(self, order: int) -> TopicGroup | None:
        """The group that holds the topic with this order, or None unless exactly one does."""
        holding = [g for g in self.meta.groups if g.first <= order <= g.last]
        return holding[0] if len(holding) == 1 else None


@dataclass(frozen=True)
class ContentBundle:
    exercises: dict[str, Exercise]
    recall: dict[str, RecallQuestion]
    resources: dict[str, Resource]
    # Every course's topics in one dict: in course order, then topic order.
    topics: dict[str, Topic] = field(default_factory=dict)
    courses: dict[str, Course] = field(default_factory=dict)  # in course order
    # The tracks of the draft courses that visible_content left out: a learner is not told of them.
    hidden_recall_tracks: frozenset[str] = frozenset()
    hidden_exercise_tracks: frozenset[str] = frozenset()

    def recall_tracks(self) -> tuple[str, ...]:
        """The recall tracks a learner can name."""
        return tuple(t for t in get_args(RecallTrack) if t not in self.hidden_recall_tracks)

    def exercise_tracks(self) -> tuple[str, ...]:
        """The exercise tracks a learner can name."""
        return tuple(t for t in get_args(ExerciseTrack) if t not in self.hidden_exercise_tracks)


class ContentError(AEPError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(["Content is invalid:", *(f"- {p}" for p in problems)]))
        self.problems = problems


def load_content(root: Path) -> ContentBundle:
    """Load everything under root, or raise ContentError listing every problem."""
    problems: list[str] = []
    exercises = _load_exercises(root, problems)
    recall = _load_recall(root, problems)
    resources = _load_resources(root, problems)
    courses = _load_courses(root, problems)
    bundle = ContentBundle(
        exercises=exercises,
        recall=recall,
        resources=resources,
        topics=_load_topics(root, courses, problems),
        courses=courses,
    )
    if problems:
        raise ContentError(problems)
    return bundle


def visible_content(bundle: ContentBundle, *, show_drafts: bool) -> ContentBundle:
    """The bundle as a learner sees it. Without show_drafts, each draft course is left out,
    with its topics, the questions on its recall track and the exercises on its exercise
    track. Those tracks are recorded as hidden. Resources stay."""
    if show_drafts:
        return bundle
    drafts = {id: course.meta for id, course in bundle.courses.items() if course.meta.draft}
    recall_tracks = {meta.recall_track for meta in drafts.values()}
    exercise_tracks = {meta.exercise_track for meta in drafts.values() if meta.exercise_track}
    return ContentBundle(
        exercises={
            id: e for id, e in bundle.exercises.items() if e.meta.track not in exercise_tracks
        },
        recall={id: q for id, q in bundle.recall.items() if q.track not in recall_tracks},
        resources=bundle.resources,
        topics={id: t for id, t in bundle.topics.items() if t.course not in drafts},
        courses={id: c for id, c in bundle.courses.items() if id not in drafts},
        hidden_recall_tracks=frozenset(recall_tracks),
        hidden_exercise_tracks=frozenset(exercise_tracks),
    )


def _load_exercises(root: Path, problems: list[str]) -> dict[str, Exercise]:
    exercises: dict[str, Exercise] = {}
    for path in sorted(root.glob("exercises/*/*/meta.yaml")):
        name = path.relative_to(root).as_posix()
        data = _read_yaml(path, name, problems)
        if data is None:
            continue
        meta = _parse(ExerciseMeta, data, name, problems)
        if meta is None:
            continue
        folder, track = path.parent.name, path.parent.parent.name
        if folder != meta.id:
            problems.append(f"{name}: id: {meta.id!r} does not match folder {folder!r}")
        if track != meta.track:
            problems.append(f"{name}: track: {meta.track!r} does not match folder {track!r}")
        if meta.id in exercises:
            problems.append(f"{name}: id: duplicate id {meta.id!r}")
        exercises[meta.id] = Exercise(meta=meta, dir=path.parent)
    return exercises


def _load_recall(root: Path, problems: list[str]) -> dict[str, RecallQuestion]:
    questions: dict[str, RecallQuestion] = {}
    for path in sorted(root.glob("recall/*.yaml")):
        name = path.relative_to(root).as_posix()
        for where, item in _read_items(path, name, "questions", problems):
            question = _parse(RecallQuestion, item, where, problems)
            if question is None:
                continue
            if question.id in questions:
                problems.append(f"{where}: id: duplicate id {question.id!r}")
            questions[question.id] = question
    return questions


def _load_resources(root: Path, problems: list[str]) -> dict[str, Resource]:
    path = root / "resources.yaml"
    resources: dict[str, Resource] = {}
    if not path.exists():
        return resources
    for where, item in _read_items(path, path.name, "resources", problems):
        resource = _parse(Resource, item, where, problems)
        if resource is None:
            continue
        if resource.id in resources:
            problems.append(f"{where}: id: duplicate id {resource.id!r}")
        resources[resource.id] = resource
    return resources


def _load_courses(root: Path, problems: list[str]) -> dict[str, Course]:
    if _has_old_course_folder(root):
        problems.append("content/course/ has moved to content/courses/<id>/")
    courses: dict[str, Course] = {}
    for path in sorted(root.glob("courses/*/course.yaml")):
        name = path.relative_to(root).as_posix()
        data = _read_yaml(path, name, problems)
        if data is None:
            continue
        meta = _parse(CourseMeta, data, name, problems)
        if meta is None:
            continue
        folder = path.parent.name
        if folder != meta.id:
            problems.append(f"{name}: id: {meta.id!r} does not match folder {folder!r}")
        if meta.id in courses:
            problems.append(f"{name}: id: duplicate id {meta.id!r}")
        courses[meta.id] = Course(meta=meta, dir=path.parent)
    return dict(sorted(courses.items(), key=lambda item: (item[1].meta.order, item[0])))


def _has_old_course_folder(root: Path) -> bool:
    """Whether content/course/, where topics lived before there were courses, still holds any.

    Hidden files left behind, such as a .DS_Store, don't count.
    """
    old = root / "course"
    return any(
        entry.is_file()
        and not any(part.startswith((".", "__")) for part in entry.relative_to(old).parts)
        for entry in old.rglob("*")
    )


def _load_topics(root: Path, courses: dict[str, Course], problems: list[str]) -> dict[str, Topic]:
    """Every course's topics, in course order, then topic order."""
    topics: dict[str, Topic] = {}
    for course in courses.values():
        found: dict[str, Topic] = {}
        for path in sorted(course.dir.glob("*/topic.yaml")):
            name = path.relative_to(root).as_posix()
            topic = _load_topic(path, name, course, problems)
            if topic is None:
                continue
            if topic.id in topics or topic.id in found:
                problems.append(f"{name}: id: duplicate id {topic.id!r}")
            found[topic.id] = topic
        topics |= sorted(found.items(), key=lambda item: item[1].meta.order)
    return topics


def _load_topic(path: Path, name: str, course: Course, problems: list[str]) -> Topic | None:
    """The topic whose topic.yaml is at path, or None after recording why it cannot be used."""
    data = _read_yaml(path, name, problems)
    if data is None:
        return None
    meta = _parse(CourseTopic, data, name, problems)
    if meta is None:
        return None
    folder, prefix = path.parent.name, course.meta.topic_prefix
    # The id is the course's one-letter topic prefix, then the folder's name.
    if meta.id[1:] != folder:
        problems.append(f"{name}: id: {meta.id!r} does not match folder {folder!r}")
    elif meta.id[0] != prefix:
        problems.append(
            f"{name}: id: {meta.id!r} does not start with the course's topic prefix {prefix!r}"
        )
    pages = tuple(sorted(path.parent.glob("[0-9][0-9]-*.md")))
    return Topic(meta=meta, dir=path.parent, pages=pages, course=course.id)


def _read_yaml(path: Path, name: str, problems: list[str]) -> Any:
    """Return the parsed file, or None after recording why it cannot be used."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        problems.append(f"{name}: cannot be read: {' '.join(str(error).split())}")
        return None
    if data is None:
        problems.append(f"{name}: file is empty")
    return data


def _read_items(path: Path, name: str, key: str, problems: list[str]) -> Iterator[tuple[str, Any]]:
    """Yield (label, item) for each entry of the file's top-level `key:` list."""
    data = _read_yaml(path, name, problems)
    if data is None:
        return
    items = data.get(key) if isinstance(data, dict) else None
    if not isinstance(items, list):
        problems.append(f"{name}: {key}: expected a top-level list")
        return
    for index, item in enumerate(items):
        label = f"{name}: {key}[{index}]"
        if isinstance(item, dict) and "id" in item:
            label += f" ({item['id']})"
        yield label, item


def _parse[M: BaseModel](model: type[M], data: Any, where: str, problems: list[str]) -> M | None:
    try:
        return model.model_validate(data)
    except ValidationError as error:
        for detail in error.errors():
            field = ".".join(str(part) for part in detail["loc"])
            prefix = f"{where}: {field}" if field else where
            problems.append(f"{prefix}: {detail['msg'].removeprefix('Value error, ')}")
        return None
