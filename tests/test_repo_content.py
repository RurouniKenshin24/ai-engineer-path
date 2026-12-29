"""Checks on the repository's own content folder, not the test fixtures."""

import re
from collections import defaultdict

import pytest
import yaml

from aep.ai.redact import redact
from aep.content import LEVELS, ContentBundle, RecallQuestion, load_content
from aep.course import course_topics
from aep.paths import content_dir, repo_root
from aep.resources import render_resources_md
from aep.validate import validate_content


def level_counts(kind: str) -> dict[str, int]:
    """How many items of this kind ("exercise" or "recall") there are per level, all tracks."""
    counts = dict.fromkeys(LEVELS, 0)
    # Counting needs no code to run; test_repo_content_is_valid runs it.
    report = validate_content(content_dir(), run=False)
    for (item_kind, _track, level), count in report.counts.items():
        if item_kind == kind:
            counts[level] += count
    return counts


def test_repo_content_is_valid():
    assert validate_content(content_dir()).problems == []


# Every AI engineering topic and its pages, by file name. Progress keeps page reads by topic id
# and page file name, so a learner's reads match only while these stay the same.
AI_TOPIC_PAGES = {
    "t01-llm-fundamentals": (
        "01-tokens.md",
        "02-next-token-prediction.md",
        "03-sampling-and-determinism.md",
        "04-context-windows-and-model-tiers.md",
        "05-price-caching-and-latency.md",
    ),
    "t02-calling-apis": (
        "01-anatomy-of-a-request.md",
        "02-responses-and-state.md",
        "03-streaming.md",
        "04-errors-retries-and-rate-limits.md",
        "05-timeouts-keys-and-testing.md",
    ),
    "t03-prompt-engineering": (
        "01-instructions-and-system-prompts.md",
        "02-examples-and-delimiters.md",
        "03-output-formats-and-reasoning.md",
        "04-templates-and-versions.md",
        "05-testing-prompts.md",
    ),
    "t04-structured-output-tools": (
        "01-json-and-schemas.md",
        "02-validate-and-repair.md",
        "03-defining-tools.md",
        "04-the-tool-call-cycle.md",
        "05-tool-errors-and-safety.md",
    ),
    "t05-multimodal": (
        "01-images-documents-and-audio.md",
        "02-inline-url-or-upload.md",
        "03-what-media-costs.md",
        "04-vision-or-ocr.md",
        "05-keeping-uploads-private.md",
    ),
    "t06-open-models-frameworks": (
        "01-open-weight-and-hosted.md",
        "02-the-hugging-face-hub.md",
        "03-running-models-locally.md",
        "04-what-frameworks-do.md",
        "05-framework-or-plain-sdk.md",
    ),
    "t07-fine-tuning": (
        "01-when-to-fine-tune.md",
        "02-training-data.md",
        "03-data-quality-and-overfitting.md",
        "04-lora-and-peft.md",
        "05-evaluate-and-cost.md",
    ),
    "t08-embeddings": (
        "01-what-embeddings-are.md",
        "02-cosine-dot-product-and-normalisation.md",
        "03-dimensions.md",
        "04-semantic-keyword-and-hybrid-search.md",
        "05-recommendations-and-other-uses.md",
    ),
    "t09-vector-databases": (
        "01-why-a-vector-database.md",
        "02-approximate-indexes.md",
        "03-recall-and-latency.md",
        "04-filters-namespaces-and-tenants.md",
        "05-upserts-and-deletes.md",
    ),
    "t10-rag": (
        "01-the-rag-pipeline.md",
        "02-chunking.md",
        "03-retrieval-and-reranking.md",
        "04-prompts-citations-and-refusals.md",
        "05-evals-and-failures.md",
    ),
    "t11-agents": (
        "01-what-makes-an-agent.md",
        "02-the-loop-stopping-and-budgets.md",
        "03-tools-for-agents.md",
        "04-planning-and-memory.md",
        "05-failure-modes-and-workflows.md",
    ),
    "t12-agent-harnesses": (
        "01-what-a-harness-is.md",
        "02-managing-the-context.md",
        "03-sub-agents.md",
        "04-permissions-hooks-and-approval.md",
        "05-sandboxing.md",
    ),
    "t13-skills-mcp": (
        "01-skills.md",
        "02-hosts-clients-servers.md",
        "03-tools-resources-prompts.md",
        "04-transports.md",
        "05-security.md",
    ),
    "t14-evals-llmops": (
        "01-why-evals.md",
        "02-grading-outputs.md",
        "03-testing-in-ci.md",
        "04-traces-logs-and-cost.md",
        "05-guardrails-and-leaks.md",
    ),
    "t15-system-design": (
        "01-requirements-and-patterns.md",
        "02-capacity-and-cost.md",
        "03-latency-caching-and-queues.md",
        "04-fallbacks-safety-and-monitoring.md",
        "05-answering-a-design-question.md",
    ),
}


def test_ai_course_is_unchanged_by_the_move():
    content = load_content(content_dir())
    course = content.courses["ai-engineering"]
    topics = course_topics(content, "ai-engineering")

    assert course.dir == content_dir() / "courses" / "ai-engineering"
    meta = course.meta
    assert (meta.title, meta.subject, meta.order, meta.draft) == (
        "AI engineering",
        "AI engineering",
        1,
        False,
    )
    assert (meta.topic_prefix, meta.recall_track, meta.exercise_track) == (
        "t",
        "ai-engineering",
        "ai",
    )
    assert [(g.title, g.first, g.last, g.kind, g.pages) for g in meta.groups] == [
        (None, 1, 15, "lessons", (3, 5))
    ]
    assert list(topics) == list(AI_TOPIC_PAGES)
    for topic_id, pages in AI_TOPIC_PAGES.items():
        topic = topics[topic_id]
        assert topic.course == "ai-engineering"
        assert topic.dir.parent == course.dir
        assert tuple(page.name for page in topic.pages) == pages, topic_id
    questions = [q for q in content.recall.values() if q.track == "ai-engineering"]
    assert len(questions) >= 15 * 6
    assert [q.id for q in questions if q.topic not in topics] == []


def test_resources_md_is_current():
    expected = render_resources_md(load_content(content_dir()).resources)
    assert (repo_root() / "RESOURCES.md").read_text(encoding="utf-8") == expected


@pytest.mark.parametrize("kind", ["exercise", "recall"])
def test_level_mix(kind):
    counts = level_counts(kind)
    total = sum(counts.values())
    if total < 20:
        pytest.skip("too few items to judge the mix")
    assert 0.25 <= counts["easy"] / total <= 0.45
    assert 0.40 <= counts["medium"] / total <= 0.60
    assert 0.05 <= counts["hard"] / total <= 0.25


def answer_is_longest_and_shortest(question: RecallQuestion) -> tuple[bool, bool]:
    """Whether the answer is the longest choice, and whether it is the shortest; ties count."""
    choices = question.choices or []
    answer = choices.index(question.answer)
    others = [len(choice) for i, choice in enumerate(choices) if i != answer]
    return len(question.answer) >= max(others), len(question.answer) <= min(others)


def course_choice_questions(content: ContentBundle) -> dict[str, list[RecallQuestion]]:
    """Each course's multiple-choice course questions, by course id."""
    return {
        course.id: [
            q
            for q in content.recall.values()
            if q.course and q.type == "multiple_choice" and q.track == course.meta.recall_track
        ]
        for course in content.courses.values()
    }


def length_problems(course: str, questions: list[RecallQuestion]) -> list[str]:
    """Where the length of a course's choices gives its answers away.

    Choices are shown in file order. If the answer were nearly always the longest choice, or
    the shortest, a learner could pick it without knowing the material.
    """
    problems = []
    by_topic: dict[str, list[tuple[str, bool, bool]]] = defaultdict(list)
    for q in questions:
        longest, shortest = answer_is_longest_and_shortest(q)
        by_topic[q.topic or ""].append((q.id, longest, shortest))
    rows = [row for topic_rows in by_topic.values() for row in topic_rows]

    # With four choices, each would come up about a quarter of the time by chance. A course
    # with few questions is too small for its shares to mean much.
    if len(rows) >= 20:
        for name, column in (("longest", 1), ("shortest", 2)):
            share = sum(row[column] for row in rows) / len(rows)
            if not 0.15 <= share <= 0.35:
                problems.append(f"{course}: answer is the {name} choice in {share:.0%}")

    for topic, topic_rows in sorted(by_topic.items()):
        longest_ids = [qid for qid, longest, _ in topic_rows if longest]
        shortest_ids = [qid for qid, _, shortest in topic_rows if shortest]
        if len(longest_ids) > len(topic_rows) / 2:
            problems.append(f"{topic}: longest in {', '.join(longest_ids)}")
        if len(shortest_ids) > len(topic_rows) / 2:
            problems.append(f"{topic}: shortest in {', '.join(shortest_ids)}")
    return problems


def test_course_answers_are_not_given_away_by_length():
    by_course = course_choice_questions(load_content(content_dir()))
    counts = {course: len(qs) for course, qs in by_course.items()}
    assert all(count >= 20 for count in counts.values()), counts  # every course, not just one

    assert [p for course, qs in by_course.items() for p in length_problems(course, qs)] == []


def test_choice_questions_are_grouped_by_course(two_courses):
    for track, question_id in (("ai-engineering", "ai-r904"), ("system-design", "sd-r904")):
        path = two_courses / f"recall/{track}.yaml"
        bank = yaml.safe_load(path.read_text(encoding="utf-8"))
        question = next(q for q in bank["questions"] if q["id"] == question_id)
        question.update(type="multiple_choice", choices=["yes", "no"], answer="yes")
        question.pop("accept", None)
        path.write_text(yaml.safe_dump(bank, sort_keys=False), encoding="utf-8")

    by_course = course_choice_questions(load_content(two_courses))

    assert {course: [q.id for q in qs] for course, qs in by_course.items()} == {
        "alpha": ["ai-r904"],
        "beta": ["sd-r904"],
    }


def test_a_small_course_is_judged_by_topic_only():
    def question(number: int, answer: str) -> RecallQuestion:
        return RecallQuestion(
            id=f"sd-r{number}",
            track="system-design",
            level="easy",
            type="multiple_choice",
            topic="s01-caching",
            course=True,
            question="Which?",
            choices=["aa", "bbbb", "cccccc"],
            answer=answer,
            explanation="Because.",
        )

    assert length_problems("beta", []) == []
    assert reason_problems("beta", []) == []
    # Never the shortest or the longest: fine by topic, and too few to judge the shares.
    assert length_problems("beta", [question(901, "bbbb")]) == []
    assert length_problems("beta", [question(901, "cccccc")]) == ["s01-caching: longest in sd-r901"]


# A clause giving a reason or a purpose: "since …", "because …", ", as …", "so that …", or a
# choice that starts "So …". ", as long as" and similar are conditions or comparisons, not reasons.
# "since" counts even when it is about time, so choices say "after" or "from" for that instead.
REASON_CLAUSE = re.compile(
    r"\b(?:because|since|so that)\b|, as\b(?! (?:long|well|with|if|in)\b)|^so\b", re.IGNORECASE
)


def reason_problems(course: str, questions: list[RecallQuestion]) -> list[str]:
    """Where reason clauses in a course's choices give its answers away.

    If wrong choices justified themselves far more often than answers did, a learner could
    skip every choice that gives a reason and be left with the answer.
    """
    problems = []
    counts: dict[str, int] = defaultdict(int)
    for q in questions:
        wrong = [choice for choice in q.choices or [] if choice != q.answer]
        answer_has = bool(REASON_CLAUSE.search(q.answer))
        wrong_have = [bool(REASON_CLAUSE.search(choice)) for choice in wrong]
        # Within a question, a reason on every wrong choice but not the answer, or on the
        # answer alone, marks the answer.
        if all(wrong_have) and not answer_has:
            problems.append(f"{q.id}: every wrong choice gives a reason, the answer doesn't")
        if answer_has and not any(wrong_have):
            problems.append(f"{q.id}: only the answer gives a reason")
        counts["answers"] += 1
        counts["answers with"] += answer_has
        counts["wrong"] += len(wrong)
        counts["wrong with"] += sum(wrong_have)

    if counts["answers with"] + counts["wrong with"] < 20:
        return problems  # too few to judge the shares
    answer_share = counts["answers with"] / counts["answers"]
    wrong_share = counts["wrong with"] / counts["wrong"]
    if answer_share < wrong_share / 2 or wrong_share < answer_share / 2:
        shares = f"answers {answer_share:.0%}, wrong choices {wrong_share:.0%}"
        problems.append(f"{course}: reasons in {shares}")
    return problems


def test_course_answers_are_not_given_away_by_reasons():
    by_course = course_choice_questions(load_content(content_dir()))

    assert [p for course, qs in by_course.items() for p in reason_problems(course, qs)] == []


def test_redaction_leaves_the_shipped_content_alone():
    # Redaction must never change what a learner reads or writes.
    content = load_content(content_dir())
    texts: dict[str, str] = {}
    for ex in content.exercises.values():
        texts[f"{ex.id} title"] = ex.meta.title
        texts[f"{ex.id} prompt"] = ex.prompt_text()
        texts[f"{ex.id} starter"] = ex.starter_path.read_text(encoding="utf-8")
        texts[f"{ex.id} reference"] = ex.reference_path.read_text(encoding="utf-8")
    for q in content.recall.values():
        parts = [q.question, q.code or "", q.answer, q.explanation, *(q.choices or []), *q.accept]
        texts[q.id] = "\n".join(parts)
    for resource in content.resources.values():
        texts[resource.id] = f"{resource.title}\n{resource.url}\n{resource.note or ''}"

    assert len(texts) > 50
    assert [name for name, text in texts.items() if redact(text) != text] == []
