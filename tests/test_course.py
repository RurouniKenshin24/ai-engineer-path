import random
from dataclasses import replace
from datetime import date, timedelta
from itertools import product
from pathlib import Path

import pytest

from aep.content import CourseTopic, Project, RecallQuestion, Topic, load_content
from aep.course import (
    TopicStatus,
    continue_target,
    find_topic,
    first_unread,
    quiz_questions,
    sample_test,
    score_test,
    topic_status,
    weakest,
)
from aep.errors import NotFoundError
from aep.srs import Card, review

TODAY = date(2026, 1, 10)
AI = "ai-engineering"
PAGES = ("01-first.md", "02-second.md")


def make_topic(order, slug, pages=PAGES):
    meta = CourseTopic(
        id=f"t{order:02}-{slug}",
        order=order,
        title=slug,
        summary="s",
        est_minutes=30,
        checked=TODAY,
        exercise=f"ai-{order:02}-x",
        project=Project(title="p", brief="b", skills=["k"]),
    )
    pages = tuple(Path(page) for page in pages)
    return Topic(meta=meta, dir=Path(), pages=pages, course="ai-engineering")


def make_question(number, level="easy", topic="t01-demo"):
    return RecallQuestion(
        id=f"ai-r{number:03}",
        track="ai-engineering",
        level=level,
        type="short",
        question="q",
        answer="a",
        explanation="e",
        topic=topic,
    )


def by_id(*questions):
    return {q.id: q for q in questions}


@pytest.fixture
def topics():
    made = [make_topic(3, "prompt-engineering"), make_topic(1, "tokens"), make_topic(2, "prompts")]
    return {topic.id: topic for topic in made}


@pytest.mark.parametrize(
    "ref",
    [
        "3",
        "03",
        " 3 ",
        "t03-prompt-engineering",
        "prompt-engineering",
        "T03-Prompt-Engineering",
        "PROMPT-ENGINEERING",
    ],
)
def test_find_topic_accepts_each_reference_form(topics, ref):
    assert find_topic(topics, ref, number_course=AI).id == "t03-prompt-engineering"


def test_find_topic_suggests_close_matches(topics):
    with pytest.raises(NotFoundError) as caught:
        find_topic(topics, "prompt-enginering", number_course=AI)
    assert "prompt-enginering" in str(caught.value)
    assert "t03-prompt-engineering" in caught.value.hint


@pytest.mark.parametrize("ref", ["9", "0", "", "²", "zzzzzzzz"])
def test_find_topic_unknown_with_nothing_close(topics, ref):
    with pytest.raises(NotFoundError) as caught:
        find_topic(topics, ref, number_course=AI)
    assert "Did you mean" not in (caught.value.hint or "")


def test_find_topic_takes_a_bare_number_in_the_number_course(two_courses):
    topics = load_content(two_courses).topics

    assert find_topic(topics, "1", number_course="alpha").id == "t01-alpha-basics"
    assert find_topic(topics, "01", number_course="beta").id == "s01-caching"
    assert find_topic(topics, "2", number_course="beta").id == "s02-link-shortener"
    # Beta has a topic 2; alpha doesn't, so its number 2 is unknown.
    with pytest.raises(NotFoundError, match="There is no course topic called '2'."):
        find_topic(topics, "2", number_course="alpha")


@pytest.mark.parametrize(
    ("ref", "number_course", "expected"),
    [
        ("s2", "alpha", "s02-link-shortener"),
        ("s02", "alpha", "s02-link-shortener"),
        (" S2 ", "alpha", "s02-link-shortener"),
        ("s1", "beta", "s01-caching"),
        ("t1", "beta", "t01-alpha-basics"),
        ("t01", "alpha", "t01-alpha-basics"),
        # Ids and slugs, in any course.
        ("s02-link-shortener", "alpha", "s02-link-shortener"),
        ("link-shortener", "alpha", "s02-link-shortener"),
        ("alpha-basics", "beta", "t01-alpha-basics"),
    ],
)
def test_find_topic_takes_a_prefixed_number_in_any_course(
    two_courses, ref, number_course, expected
):
    topics = load_content(two_courses).topics
    assert find_topic(topics, ref, number_course=number_course).id == expected


@pytest.mark.parametrize("ref", ["s3", "s0", "u1", "s99", "s1x"])
def test_find_topic_unknown_prefixed_number(two_courses, ref):
    with pytest.raises(NotFoundError, match="There is no course topic called"):
        find_topic(load_content(two_courses).topics, ref, number_course="alpha")


def test_continue_target_starts_at_the_lowest_ordered_topic(topics):
    topic, page = continue_target(topics, {})
    assert (topic.id, page) == ("t01-tokens", 0)


def test_continue_target_mid_topic(topics):
    read = {"t01-tokens": set(PAGES), "t02-prompts": {"01-first.md"}}
    topic, page = continue_target(topics, read)
    assert (topic.id, page) == ("t02-prompts", 1)


def test_continue_target_returns_to_a_skipped_page(topics):
    topic, page = continue_target(topics, {"t01-tokens": {"02-second.md"}})
    assert (topic.id, page) == ("t01-tokens", 0)


def test_continue_target_all_read(topics):
    assert continue_target(topics, {topic_id: set(PAGES) for topic_id in topics}) is None


def test_first_unread_page_of_a_topic():
    topic = make_topic(1, "tokens")
    assert first_unread(topic, {}) == 0
    assert first_unread(topic, {"t01-tokens": {"01-first.md"}}) == 1
    assert first_unread(topic, {"t01-tokens": {"02-second.md"}}) == 0  # a page skipped
    assert first_unread(topic, {"t02-prompts": set(PAGES)}) == 0  # another topic's pages
    assert first_unread(topic, {"t01-tokens": set(PAGES)}) is None


def test_topic_status_fresh():
    topic = make_topic(1, "demo")
    status = topic_status(topic, {}, {}, {}, by_id(make_question(1)))
    assert status == TopicStatus("t01-demo", 0, 2, 0, 0, "unsolved", questions=1)
    assert not status.finished


def test_topic_status_counts_only_this_topic():
    topic = make_topic(1, "demo")
    questions = by_id(make_question(1), make_question(2), make_question(3, topic="t02-other"))
    cards = {
        "ai-r001": review(None, True, TODAY),
        "ai-r002": review(None, False, TODAY),
        "ai-r003": review(None, True, TODAY),
    }
    # A page name the topic no longer has is not counted.
    read = {"t01-demo": {"01-first.md", "09-gone.md"}, "t02-other": set(PAGES)}
    status = topic_status(topic, read, cards, {}, questions)
    assert (status.pages_read, status.pages) == (1, 2)
    assert (status.quiz_asked, status.quiz_correct, status.questions) == (2, 1, 2)


def test_quiz_correct_follows_the_last_answer():
    """For every short history of answers, with 0, 1 or 3 days between them: a quiz or test
    can ask a question again the same day, before it is due."""
    topic = make_topic(1, "demo")
    questions = by_id(make_question(1))
    for length in range(1, 7):
        for history in product((True, False), repeat=length):
            for steps in product((0, 1, 3), repeat=length - 1):
                card: Card | None = None
                day = TODAY
                for step, correct in zip((0, *steps), history, strict=True):
                    day += timedelta(days=step)
                    card = review(card, correct, day)
                status = topic_status(topic, {}, {"ai-r001": card}, {}, questions)
                assert status.quiz_correct == int(history[-1]), (history, steps)


@pytest.mark.parametrize(
    ("solved", "expected"),
    [
        ({}, "unsolved"),
        ({"ai-02-x": True}, "unsolved"),
        ({"ai-01-x": True}, "without_ai"),
        ({"ai-01-x": False}, "with_help"),
    ],
)
def test_topic_status_exercise(solved, expected):
    assert topic_status(make_topic(1, "demo"), {}, {}, solved, {}).exercise == expected


def test_topic_status_without_an_exercise():
    topic = make_topic(1, "demo")
    meta = topic.meta.model_copy(update={"exercise": None})

    status = topic_status(replace(topic, meta=meta), {}, {}, {"ai-01-x": True}, {})

    assert status.exercise is None


@pytest.mark.parametrize(
    ("pages_read", "asked", "finished"),
    [(2, 2, True), (1, 2, False), (2, 1, False)],
)
def test_finished_needs_every_page_and_question(pages_read, asked, finished):
    status = TopicStatus("t01-demo", pages_read, 2, asked, 0, "unsolved", questions=2)
    assert status.finished is finished


def test_quiz_questions_easy_to_hard_then_id():
    questions = by_id(
        make_question(1, "hard"),
        make_question(5, "easy"),
        make_question(2, "medium"),
        make_question(3, "easy"),
        make_question(4, "easy", topic="t02-other"),
    )
    ids = [q.id for q in quiz_questions(questions, "t01-demo")]
    assert ids == ["ai-r003", "ai-r005", "ai-r002", "ai-r001"]


def many_questions(topic="t01-demo", start=0):
    levels = ("easy", "medium", "hard")
    return [make_question(start + i, levels[i % 3], topic) for i in range(12)]


def test_sample_test_takes_one_per_level_in_topic_order():
    questions = by_id(*many_questions("t01-demo"), *many_questions("t02-other", 100))
    picked = sample_test(questions, ["t02-other", "t01-demo"], 3, random.Random(1))
    assert [q.topic for q in picked] == ["t02-other"] * 3 + ["t01-demo"] * 3
    assert [q.level for q in picked] == ["easy", "medium", "hard"] * 2


def test_sample_test_is_deterministic_for_a_seed():
    listed = many_questions()
    first = sample_test(by_id(*listed), ["t01-demo"], 3, random.Random(7))
    again = sample_test(by_id(*reversed(listed)), ["t01-demo"], 3, random.Random(7))
    assert first == again
    others = {
        tuple(q.id for q in sample_test(by_id(*listed), ["t01-demo"], 3, random.Random(seed)))
        for seed in range(20)
    }
    assert len(others) > 1


def test_sample_test_varies_the_levels_when_there_are_fewer_than_three():
    questions = by_id(*many_questions())
    seen = set()
    for seed in range(40):
        picked = sample_test(questions, ["t01-demo"], 2, random.Random(seed))
        assert len({q.level for q in picked}) == 2
        seen.update(q.level for q in picked)
    assert seen == {"easy", "medium", "hard"}


def test_sample_test_fills_from_other_levels_and_never_repeats():
    questions = by_id(
        make_question(1, "easy"),
        make_question(2, "easy"),
        make_question(3, "easy"),
        make_question(4, "hard"),
    )
    three = sample_test(questions, ["t01-demo"], 3, random.Random(0))
    assert sorted(q.level for q in three) == ["easy", "easy", "hard"]
    every = sample_test(questions, ["t01-demo"], 10, random.Random(0))
    assert sorted(q.id for q in every) == sorted(questions)
    assert sample_test(questions, ["t01-demo"], 0, random.Random(0)) == []
    assert sample_test(questions, ["t09-none"], 3, random.Random(0)) == []


def test_score_test():
    a, b = make_question(1), make_question(2)
    c = make_question(3, topic="t02-other")
    answers = [(a, True), (c, False), (b, False)]
    assert score_test(answers) == {"t01-demo": (1, 2), "t02-other": (0, 1)}
    assert score_test([]) == {}


def test_weakest_lowest_share_first_with_ties_in_topic_order():
    scores = {
        "t04-d": (1, 2),
        "t03-c": (3, 3),
        "t02-b": (2, 4),
        "t01-a": (2, 3),
        "t05-e": (0, 1),
    }
    assert weakest(scores) == ["t05-e", "t02-b", "t04-d"]
    assert weakest(scores, n=5) == ["t05-e", "t02-b", "t04-d", "t01-a", "t03-c"]


def test_weakest_skips_a_topic_nothing_was_asked_about():
    assert weakest({"t01-a": (0, 0), "t02-b": (1, 1)}) == ["t02-b"]


def test_with_loaded_content(course_content):
    content = load_content(course_content)
    topic = find_topic(content.topics, "demo-topic", number_course="demo")
    assert continue_target(content.topics, {}) == (topic, 0)
    assert topic_status(topic, {}, {}, {}, content.recall).questions == 6
    picked = sample_test(content.recall, [topic.id], 3, random.Random(0))
    assert [q.level for q in picked] == ["easy", "medium", "hard"]
