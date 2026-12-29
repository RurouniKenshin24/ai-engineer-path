"""Course logic: finding topics, progress, and choosing and scoring questions.

Pure: the caller passes in the content and what Progress recorded. A page is known by its
file name (such as "01-what-is-a-token.md"): that is what Progress.mark_page_read is
given and what Progress.pages_read returns.
"""

import difflib
import random
import re
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Literal

from aep.content import LEVELS, ContentBundle, Course, RecallQuestion, Topic
from aep.errors import NotFoundError
from aep.srs import Card

ExerciseStatus = Literal["unsolved", "without_ai", "with_help"]

# A course's topic prefix, then a topic's number: "s3", "s03".
_PREFIXED_NUMBER = re.compile(r"([a-z])([0-9]+)")


@dataclass(frozen=True)
class TopicStatus:
    topic_id: str
    pages_read: int
    pages: int
    quiz_asked: int  # the topic's questions answered at least once
    quiz_correct: int  # of those, the ones whose last answer was right
    exercise: ExerciseStatus | None  # None: the topic has no exercise
    questions: int  # all the topic's questions

    @property
    def finished(self) -> bool:
        """Every page read and every question asked at least once."""
        return self.pages_read == self.pages and self.quiz_asked == self.questions


def course_topics(bundle: ContentBundle, course_id: str) -> dict[str, Topic]:
    """The course's topics, in order; empty for a course that doesn't exist."""
    found = [topic for topic in bundle.topics.values() if topic.course == course_id]
    return {topic.id: topic for topic in sorted(found, key=lambda t: t.meta.order)}


def courses_with_topics(bundle: ContentBundle) -> list[Course]:
    """The courses that have any topics, in course order: the ones a learner can open."""
    with_topics = {topic.course for topic in bundle.topics.values()}
    return [course for course in bundle.courses.values() if course.id in with_topics]


def find_topic(topics: Mapping[str, Topic], ref: str, *, number_course: str) -> Topic:
    """The topic for a reference, in any case: a number ("3", "03"), which is number_course's
    topic; a number after a course's topic prefix ("s3", "s03"), the topic whose id starts
    with them; or, in any course, an id or the id without its number.

    Raises NotFoundError, naming close matches.
    """
    wanted = ref.strip().casefold()
    number = int(wanted) if wanted.isascii() and wanted.isdigit() else None
    prefixed = _PREFIXED_NUMBER.fullmatch(wanted)
    id_start = f"{prefixed[1]}{int(prefixed[2]):02}-" if prefixed else None
    names: dict[str, str] = {}  # id and slug, each to the id
    for topic in topics.values():
        slug = topic.id.partition("-")[2]
        if (
            wanted in (topic.id, slug)
            or (number == topic.meta.order and topic.course == number_course)
            or (id_start is not None and topic.id.startswith(id_start))
        ):
            return topic
        names[topic.id] = names[slug] = topic.id
    close = dict.fromkeys(names[name] for name in difflib.get_close_matches(wanted, names))
    hint = f"Did you mean {' or '.join(close)}?" if close else None
    raise NotFoundError(f"There is no course topic called {ref!r}.", hint=hint)


def continue_target(
    topics: Mapping[str, Topic], pages_read: Mapping[str, AbstractSet[str]]
) -> tuple[Topic, int] | None:
    """The first unread page, as (topic, page index from 0), in course order.

    Only pages count, not quizzes. None when every page is read.
    """
    for topic in sorted(topics.values(), key=lambda t: t.meta.order):
        index = first_unread(topic, pages_read)
        if index is not None:
            return topic, index
    return None


def first_unread(topic: Topic, pages_read: Mapping[str, AbstractSet[str]]) -> int | None:
    """The index (from 0) of the topic's first unread page; None when every page is read."""
    read = pages_read.get(topic.id, set())
    return next((i for i, page in enumerate(topic.pages) if page.name not in read), None)


def topic_status(
    topic: Topic,
    pages_read: Mapping[str, AbstractSet[str]],
    cards: Mapping[str, Card],
    solved: Mapping[str, bool],
    questions: Mapping[str, RecallQuestion],
) -> TopicStatus:
    """Where the learner is in a topic. `solved` is Progress.solved()."""
    read = pages_read.get(topic.id, set())
    asked = quiz_questions(questions, topic.id)
    answered = [cards[q.id] for q in asked if q.id in cards]
    exercise: ExerciseStatus | None = None
    if topic.meta.exercise is not None:
        without_ai = solved.get(topic.meta.exercise)
        if without_ai is None:
            exercise = "unsolved"
        else:
            exercise = "without_ai" if without_ai else "with_help"
    return TopicStatus(
        topic_id=topic.id,
        pages_read=sum(page.name in read for page in topic.pages),
        pages=len(topic.pages),
        quiz_asked=len(answered),
        quiz_correct=sum(_last_answer_correct(card) for card in answered),
        exercise=exercise,
        questions=len(asked),
    )


def quiz_questions(questions: Mapping[str, RecallQuestion], topic_id: str) -> list[RecallQuestion]:
    """Every question of the topic, easy to hard, then by id."""
    return sorted(
        (q for q in questions.values() if q.topic == topic_id),
        key=lambda q: (LEVELS.index(q.level), q.id),
    )


def sample_test(
    questions: Mapping[str, RecallQuestion],
    topic_ids: Sequence[str],
    per_topic: int,
    rng: random.Random,
) -> list[RecallQuestion]:
    """Up to `per_topic` questions of each topic, spread across the levels it has.

    Topics come in the order given, and each topic's questions easy to hard.
    """
    picked: list[RecallQuestion] = []
    for topic_id in topic_ids:
        pool = quiz_questions(questions, topic_id)
        by_level = [[q for q in pool if q.level == level] for level in LEVELS]
        for group in by_level:
            rng.shuffle(group)
        # A random level order, so fewer than three questions aren't always the easy ones.
        rng.shuffle(by_level)
        # One from each level in turn, until there are enough or none are left.
        chosen: list[RecallQuestion] = []
        while len(chosen) < per_topic and any(by_level):
            for group in by_level:
                if group and len(chosen) < per_topic:
                    chosen.append(group.pop())
        picked += sorted(chosen, key=lambda q: (LEVELS.index(q.level), q.id))
    return picked


def score_test(answers: Sequence[tuple[RecallQuestion, bool]]) -> dict[str, tuple[int, int]]:
    """(correct, asked) for each topic, from each question and whether it was answered right."""
    scores: dict[str, tuple[int, int]] = {}
    for question, correct in answers:
        if question.topic is None:
            continue
        right, asked = scores.get(question.topic, (0, 0))
        scores[question.topic] = (right + correct, asked + 1)
    return scores


def weakest(scores: Mapping[str, tuple[int, int]], n: int = 3) -> list[str]:
    """Up to `n` topic ids with the lowest share correct, ties in course order."""
    # Ids start with the topic's number (t01-, t02-), so they sort in course order.
    asked = [topic_id for topic_id, (_, total) in scores.items() if total]
    return sorted(asked, key=lambda t: (scores[t][0] / scores[t][1], t))[: max(n, 0)]


def _last_answer_correct(card: Card) -> bool:
    # A card keeps no last answer, but srs.review implies it: a miss drops it to box 1, due
    # that day, so a right answer after a miss always moves it up. A card still in box 1 was
    # therefore last answered right only if every answer to it was right.
    return card.box > 1 or card.seen == card.correct
