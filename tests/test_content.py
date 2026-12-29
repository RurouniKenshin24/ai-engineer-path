import shutil
from datetime import date

import pytest
import yaml

from aep.app import load_app_content
from aep.content import ContentError, load_content, visible_content
from aep.course import course_topics
from aep.validate import validate_content

META = "exercises/python/py-99-demo/meta.yaml"


def edit_yaml(path, change):
    data = yaml.safe_load(path.read_text())
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def load_error(root) -> ContentError:
    with pytest.raises(ContentError) as info:
        load_content(root)
    return info.value


def test_load_fixture_bundle(fixture_content):
    b = load_content(fixture_content)
    assert set(b.exercises) == {"py-99-demo", "py-99-double"}
    ex = b.exercises["py-99-demo"]
    assert ex.meta.level == "easy" and ex.test_path.name == "test_solution.py"
    assert {q.type for q in b.recall.values()} == {"multiple_choice", "output", "short"}
    assert set(b.resources) == {"fcc-dsa-python", "python-docs-tutorial"}


def test_exercise_paths_and_prompt_text(fixture_content):
    ex = load_content(fixture_content).exercises["py-99-demo"]
    assert ex.id == "py-99-demo"
    for path in (ex.prompt_path, ex.starter_path, ex.reference_path, ex.test_path):
        assert path.is_file(), path
    assert "## Examples" in ex.prompt_text()


def test_fixture_recall_order_and_answers(fixture_content):
    questions = list(load_content(fixture_content).recall.values())
    assert [q.id for q in questions] == ["py-r001", "py-r002", "py-r003"]
    assert [q.type for q in questions] == ["multiple_choice", "output", "short"]
    assert questions[0].answer == questions[0].choices[0] == "[1, 2]"
    assert questions[1].answer == "[1, 2]"
    assert questions[2].accept == ["constant"]


def test_multiple_choice_answer_must_be_a_choice(fixture_content):
    edit_yaml(
        fixture_content / "recall/python.yaml",
        lambda d: d["questions"][0].update(answer="zzz"),
    )
    message = str(load_error(fixture_content))
    assert "answer" in message and "python.yaml" in message


@pytest.mark.parametrize(
    ("index", "changes"),
    [
        (0, {"choices": None}),
        (0, {"choices": ["[1, 2]"]}),
        (1, {"choices": ["[1, 2]", "[2]"]}),
    ],
)
def test_choices_belong_to_multiple_choice_only(fixture_content, index, changes):
    edit_yaml(
        fixture_content / "recall/python.yaml",
        lambda d: d["questions"][index].update(changes),
    )
    assert "choices" in str(load_error(fixture_content))


def test_unknown_meta_field_is_rejected(fixture_content):
    with (fixture_content / META).open("a") as f:
        f.write("dificulty: easy\n")
    message = str(load_error(fixture_content))
    assert "meta.yaml" in message and "dificulty" in message


def test_duplicate_recall_ids_rejected(fixture_content):
    shutil.copy(fixture_content / "recall/python.yaml", fixture_content / "recall/more.yaml")
    err = load_error(fixture_content)
    assert len(err.problems) == 3
    assert all("duplicate id" in p for p in err.problems)
    assert "py-r001" in str(err)


def test_duplicate_resource_ids_rejected(fixture_content):
    edit_yaml(
        fixture_content / "resources.yaml",
        lambda d: d["resources"].append(d["resources"][0]),
    )
    message = str(load_error(fixture_content))
    assert "resources.yaml" in message and "duplicate id" in message


def test_exercise_folder_must_match_id(fixture_content):
    folder = fixture_content / "exercises/python/py-99-demo"
    folder.rename(folder.with_name("py-99-other"))
    message = str(load_error(fixture_content))
    assert "py-99-demo" in message and "py-99-other" in message


def test_exercise_parent_folder_must_match_track(fixture_content):
    edit_yaml(fixture_content / META, lambda d: d.update(track="practical"))
    message = str(load_error(fixture_content))
    assert "meta.yaml" in message and "track" in message


def test_resource_url_must_be_https(fixture_content):
    edit_yaml(
        fixture_content / "resources.yaml",
        lambda d: d["resources"][0].update(url="http://example.com"),
    )
    message = str(load_error(fixture_content))
    assert "resources.yaml" in message and "url" in message


def test_all_problems_are_reported_together(fixture_content):
    (fixture_content / META).write_text("id: [unclosed\n")
    (fixture_content / "recall/python.yaml").write_text("- not a mapping\n")
    edit_yaml(
        fixture_content / "resources.yaml",
        lambda d: d["resources"][1].pop("title"),
    )
    err = load_error(fixture_content)
    assert len(err.problems) == 3
    for name in ("meta.yaml", "python.yaml", "resources.yaml", "title"):
        assert name in str(err)


def test_recall_and_resources_are_optional(fixture_content):
    shutil.rmtree(fixture_content / "recall")
    (fixture_content / "resources.yaml").unlink()
    b = load_content(fixture_content)
    assert b.recall == {} and b.resources == {}
    assert set(b.exercises) == {"py-99-demo", "py-99-double"}


TOPIC = "courses/demo/01-demo-topic"
QUESTIONS = "recall/ai-engineering.yaml"


def test_topic_loads_with_pages_in_order(course_content):
    bundle = load_content(course_content)

    [topic] = bundle.topics.values()
    assert topic.id == "t01-demo-topic" and topic.dir == course_content / TOPIC
    assert topic.course == "demo" and list(bundle.courses) == ["demo"]
    assert topic.meta.exercise == "ai-99-demo"
    assert topic.meta.checked == date(2026, 12, 26)
    assert topic.meta.project.skills == ["ranking", "text handling"]
    assert [prompt.id for prompt in topic.meta.design_prompts] == ["dp-01-notes-search"]
    assert [page.name for page in topic.pages] == [
        "01-what-it-is.md",
        "02-scoring.md",
        "03-limits.md",
    ]
    assert topic.page_title(0) == "What ranking is"
    assert topic.page_title(2) == "Where word counts fail"
    assert bundle.recall["ai-r901"].topic == "t01-demo-topic"
    assert not bundle.recall["ai-r901"].course and bundle.recall["ai-r904"].course


def test_topics_are_ordered_by_order_not_by_folder(course_content):
    shutil.copytree(course_content / TOPIC, course_content / "courses/demo/02-second")
    edit_yaml(
        course_content / "courses/demo/02-second/topic.yaml",
        lambda d: d.update(id="t02-second", order=1),
    )
    edit_yaml(course_content / TOPIC / "topic.yaml", lambda d: d.update(order=2))

    assert list(load_content(course_content).topics) == ["t02-second", "t01-demo-topic"]


def test_topic_folder_must_match_id(course_content):
    (course_content / TOPIC).rename(course_content / "courses/demo/01-other")

    assert load_error(course_content).problems == [
        "courses/demo/01-other/topic.yaml: id: 't01-demo-topic' does not match folder '01-other'"
    ]


@pytest.mark.parametrize(
    ("field", "change"),
    [
        ("est_minutes", lambda d: d.update(est_minutes=121)),
        ("order", lambda d: d.update(order=0)),
        ("project.skills", lambda d: d["project"].update(skills=[])),
        ("design_prompts.0.checklist", lambda d: d["design_prompts"][0]["checklist"].pop()),
        ("design_prompts.0.id", lambda d: d["design_prompts"][0].update(id="notes")),
        ("minutes", lambda d: d.update(minutes=3)),
    ],
)
def test_topic_schema_problems_name_the_field(course_content, field, change):
    edit_yaml(course_content / TOPIC / "topic.yaml", change)

    [problem] = load_error(course_content).problems

    assert problem.startswith(f"{TOPIC}/topic.yaml: {field}: ")


@pytest.mark.parametrize(
    "changes",
    [{"topic": None, "course": True}, {"track": "python", "topic": None, "course": True}],
)
def test_course_question_needs_topic(course_content, changes):
    edit_yaml(course_content / QUESTIONS, lambda d: d["questions"][0].update(changes))

    [problem] = load_error(course_content).problems

    assert "ai-r901" in problem and problem.endswith("a course question needs a topic")


def test_question_on_any_track_may_name_a_topic(course_content):
    # Which tracks take a topic depends on the courses, so the validator checks that.
    edit_yaml(course_content / QUESTIONS, lambda d: d["questions"][0].update(track="python"))

    question = load_content(course_content).recall["ai-r901"]

    assert (question.track, question.topic) == ("python", "t01-demo-topic")


def test_ai_exercise_id_pattern(course_content):
    assert load_content(course_content).exercises["ai-99-demo"].meta.track == "ai"

    meta = course_content / "exercises/ai/ai-99-demo/meta.yaml"
    edit_yaml(meta, lambda d: d.update(id="ai-r999-demo"))

    [problem] = load_error(course_content).problems
    assert problem.startswith("exercises/ai/ai-99-demo/meta.yaml: id: ")


def test_content_without_courses_loads(fixture_content):
    assert not (fixture_content / "courses").exists()
    bundle = load_content(fixture_content)
    assert bundle.courses == {} and bundle.topics == {}

    (fixture_content / "courses").mkdir()
    bundle = load_content(fixture_content)
    assert bundle.courses == {} and bundle.topics == {}


def test_old_course_folder_is_reported(course_content):
    shutil.copytree(course_content / TOPIC, course_content / "course/01-demo-topic")

    assert load_error(course_content).problems == [
        "content/course/ has moved to content/courses/<id>/"
    ]


def test_old_course_folder_with_only_hidden_files_is_left_alone(course_content):
    # A folder the move left behind because Finder had put a .DS_Store in it.
    left = course_content / "course/01-demo-topic"
    left.mkdir(parents=True)
    (left / ".DS_Store").write_bytes(b"")

    assert list(load_content(course_content).topics) == ["t01-demo-topic"]


BETA = "courses/beta"


def test_course_loads_with_its_topics(two_courses):
    bundle = load_content(two_courses)

    assert list(bundle.courses) == ["alpha", "beta"]
    beta = bundle.courses["beta"]
    assert beta.id == "beta" and beta.dir == two_courses / BETA
    meta = beta.meta
    assert (meta.title, meta.subject, meta.order) == ("Beta course", "beta", 2)
    assert meta.draft and not bundle.courses["alpha"].meta.draft
    assert meta.topic_prefix == "s"
    assert meta.recall_track == meta.exercise_track == "system-design"
    assert [(g.title, g.first, g.last, g.kind, g.pages) for g in meta.groups] == [
        ("Building blocks", 1, 1, "lessons", (3, 5)),
        ("Problems", 2, 2, "problems", (5, 7)),
    ]

    # One flat dict of every course's topics: course order, then topic order.
    assert list(bundle.topics) == ["t01-alpha-basics", "s01-caching", "s02-link-shortener"]
    assert list(course_topics(bundle, "alpha")) == ["t01-alpha-basics"]
    topics = course_topics(bundle, "beta")
    assert list(topics) == ["s01-caching", "s02-link-shortener"]
    problem = topics["s02-link-shortener"]
    assert problem.course == "beta" and bundle.topics["t01-alpha-basics"].course == "alpha"
    assert problem.dir == two_courses / BETA / "02-link-shortener"
    assert len(problem.pages) == 5
    assert problem.meta.exercise is None
    assert [p.id for p in problem.meta.design_prompts] == ["dp-s02-link-shortener"]
    assert topics["s01-caching"].meta.exercise == "sd-99-cache"
    assert bundle.exercises["sd-99-cache"].meta.track == "system-design"
    assert bundle.recall["sd-r901"].topic == "s01-caching"
    assert course_topics(bundle, "nowhere") == {}


def test_courses_are_ordered_by_order_not_by_folder(two_courses):
    edit_yaml(two_courses / BETA / "course.yaml", lambda d: d.update(order=1))
    edit_yaml(two_courses / "courses/alpha/course.yaml", lambda d: d.update(order=2))

    bundle = load_content(two_courses)

    assert list(bundle.courses) == ["beta", "alpha"]
    assert list(bundle.topics) == ["s01-caching", "s02-link-shortener", "t01-alpha-basics"]


def test_course_folder_must_match_id(two_courses):
    (two_courses / BETA).rename(two_courses / "courses/gamma")

    assert load_error(two_courses).problems == [
        "courses/gamma/course.yaml: id: 'beta' does not match folder 'gamma'"
    ]


COURSE_YAML = f"{BETA}/course.yaml"


def test_topic_id_uses_course_prefix(two_courses):
    edit_yaml(two_courses / BETA / "01-caching/topic.yaml", lambda d: d.update(id="t01-caching"))

    [problem] = load_error(two_courses).problems
    assert problem == (
        f"{BETA}/01-caching/topic.yaml: id: 't01-caching'"
        " does not start with the course's topic prefix 's'"
    )

    edit_yaml(two_courses / COURSE_YAML, lambda d: d.update(topic_prefix="t"))
    edit_yaml(two_courses / BETA / "01-caching/topic.yaml", lambda d: d.update(id="s01-caching"))

    assert load_error(two_courses).problems == [
        f"{BETA}/{folder}/topic.yaml: id: 's{folder}'"
        " does not start with the course's topic prefix 't'"
        for folder in ("01-caching", "02-link-shortener")
    ]


@pytest.mark.parametrize(
    ("field", "change"),
    [
        ("id", lambda d: d.update(id="Beta")),
        ("order", lambda d: d.update(order=0)),
        ("topic_prefix", lambda d: d.update(topic_prefix="sd")),
        ("recall_track", lambda d: d.update(recall_track="design")),
        ("exercise_track", lambda d: d.update(exercise_track="design")),
        ("groups", lambda d: d.update(groups=[])),
        ("groups.1.kind", lambda d: d["groups"][1].update(kind="quiz")),
        ("groups.1.pages.1", lambda d: d["groups"][1].update(pages=[5])),
        ("groups.1", lambda d: d["groups"][1].update(first=3)),
        ("groups.1", lambda d: d["groups"][1].update(pages=[7, 5])),
        ("groups.1", lambda d: d["groups"][1].update(pages=[0, 5])),
        ("groups.1.colour", lambda d: d["groups"][1].update(colour="red")),
        ("level", lambda d: d.update(level="easy")),
    ],
)
def test_course_schema_problems_name_the_field(two_courses, field, change):
    edit_yaml(two_courses / COURSE_YAML, change)

    [problem] = load_error(two_courses).problems

    assert problem.startswith(f"{COURSE_YAML}: {field}: ")


def test_lessons_need_an_exercise_track(two_courses):
    edit_yaml(two_courses / COURSE_YAML, lambda d: d.update(exercise_track=None))

    assert load_error(two_courses).problems == [
        f"{COURSE_YAML}: a course with a lessons group needs an exercise_track"
    ]


# --- Draft courses ----------------------------------------------------------------------------


def test_draft_course_is_hidden(two_courses, monkeypatch):
    monkeypatch.delenv("AEP_SHOW_DRAFTS", raising=False)
    full = load_content(two_courses)

    shown = load_app_content(two_courses)

    assert list(shown.courses) == ["alpha"]
    assert list(shown.topics) == ["t01-alpha-basics"]
    assert set(shown.exercises) == {"ai-99-alpha"}
    assert {q.track for q in shown.recall.values()} == {"ai-engineering"}
    assert shown.resources == full.resources
    assert shown.hidden_recall_tracks == {"system-design"}
    assert shown.hidden_exercise_tracks == {"system-design"}
    assert full.hidden_recall_tracks == full.hidden_exercise_tracks == frozenset()
    assert "beta" in full.courses and "sd-99-cache" in full.exercises  # left as it was


def test_hiding_drafts_keeps_the_order_of_what_is_left(two_courses):
    edit_yaml(two_courses / "courses/alpha/course.yaml", lambda d: d.update(draft=True))
    edit_yaml(two_courses / BETA / "course.yaml", lambda d: d.update(draft=False))

    shown = visible_content(load_content(two_courses), show_drafts=False)

    assert list(shown.courses) == ["beta"]
    assert list(shown.topics) == ["s01-caching", "s02-link-shortener"]
    assert set(shown.exercises) == {"sd-99-cache"}
    assert {q.track for q in shown.recall.values()} == {"system-design"}


@pytest.mark.parametrize("value", ["1", "0", "true", "", None])
def test_show_drafts_variable_shows_it(two_courses, monkeypatch, value):
    if value is None:
        monkeypatch.delenv("AEP_SHOW_DRAFTS", raising=False)
    else:
        monkeypatch.setenv("AEP_SHOW_DRAFTS", value)

    shown = load_app_content(two_courses)

    assert list(shown.courses) == (["alpha", "beta"] if value == "1" else ["alpha"])
    assert ("sd-99-cache" in shown.exercises) == (value == "1")


def test_validator_checks_draft_courses(two_courses, monkeypatch):
    monkeypatch.delenv("AEP_SHOW_DRAFTS", raising=False)
    edit_yaml(
        two_courses / BETA / "01-caching/topic.yaml", lambda d: d.update(exercise="sd-00-none")
    )

    report = validate_content(two_courses, run=False)

    assert any("sd-00-none" in problem for problem in report.problems)
