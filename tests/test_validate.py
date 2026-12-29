import shutil

import pytest
import yaml
from rich.cells import cell_len
from typer.testing import CliRunner

from aep.checker import CheckResult
from aep.cli import app
from aep.validate import MAX_FENCED_WIDTH, validate_content

DEMO = "exercises/python/py-99-demo"
BROKEN_REFERENCE = "def add(a, b):\n    return 0\n"


def edit(path, old, new):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def test_fixture_content_is_valid(fixture_content):
    assert validate_content(fixture_content).problems == []


def test_failing_reference_is_reported(fixture_content):
    (fixture_content / DEMO / "reference.py").write_text(BROKEN_REFERENCE)

    [problem] = validate_content(fixture_content).problems

    assert problem.startswith(
        "py-99-demo: reference solution fails: "
        "test_adds_positive_numbers, test_adds_a_negative_number (assert 0 == "
    )
    assert problem.endswith(")")
    assert "\n" not in problem


@pytest.mark.parametrize(
    ("source", "why"),
    [
        ("def add(a, b:\n    return 0\n", "SyntaxError: "),
        ("import no_such_module\n", "ModuleNotFoundError: No module named 'no_such_module'"),
        ("x = 1\n", "ImportError: cannot import name 'add'"),
    ],
)
def test_reference_that_does_not_import_is_reported_with_the_error(fixture_content, source, why):
    (fixture_content / DEMO / "reference.py").write_text(source)

    [problem] = validate_content(fixture_content).problems

    assert problem.startswith("py-99-demo: reference solution fails: test_solution (")
    assert why in problem


def test_long_failure_reason_is_cut(fixture_content):
    (fixture_content / DEMO / "reference.py").write_text("raise RuntimeError('x' * 500)\n")

    [problem] = validate_content(fixture_content).problems

    why = problem.removeprefix("py-99-demo: reference solution fails: test_solution (")
    assert why.startswith("RuntimeError: xxx")
    assert why.endswith("…)")
    assert len(why) == 201  # 200 characters and the closing bracket


def test_reference_that_reports_no_tests_is_reported_with_its_status(fixture_content):
    (fixture_content / DEMO / "reference.py").write_text("import os\n\nos._exit(3)\n")

    assert validate_content(fixture_content).problems == [
        "py-99-demo: reference solution fails: error"
    ]


@pytest.mark.parametrize(
    ("status", "why"),
    [("error", "error (last words)"), ("timeout", "timeout (last words)")],
)
def test_run_with_no_results_is_reported_with_its_last_output_line(
    fixture_content, monkeypatch, status, why
):
    result = CheckResult(status, (), "first\nlast words\n\n", 0.1)
    monkeypatch.setattr("aep.validate.run_tests", lambda test_file, solution_file: result)

    assert (
        f"py-99-demo: reference solution fails: {why}" in validate_content(fixture_content).problems
    )


def test_passing_starter_is_reported(fixture_content):
    shutil.copyfile(fixture_content / DEMO / "reference.py", fixture_content / DEMO / "starter.py")

    assert validate_content(fixture_content).problems == ["py-99-demo: starter passes all tests"]


def test_unknown_resource_is_reported(fixture_content):
    edit(fixture_content / DEMO / "meta.yaml", "[python-docs-tutorial]", "[nope]")
    edit(
        fixture_content / "recall/python.yaml",
        "resources: [python-docs-tutorial]\n  - id: py-r002",
        "resources: [missing]\n  - id: py-r002",
    )

    assert validate_content(fixture_content, run=False).problems == [
        "py-99-demo: unknown resource 'nope'",
        "py-r001: unknown resource 'missing'",
    ]


@pytest.mark.parametrize("name", ["prompt.md", "starter.py", "reference.py", "test_solution.py"])
def test_missing_exercise_file_is_reported(fixture_content, name):
    (fixture_content / DEMO / name).unlink()

    assert validate_content(fixture_content).problems == [f"py-99-demo: missing {name}"]


def test_exercise_folder_without_meta_is_reported(fixture_content):
    (fixture_content / DEMO / "meta.yaml").unlink()

    assert validate_content(fixture_content).problems == [f"{DEMO}: missing meta.yaml"]


def test_hidden_exercise_folders_need_no_meta(fixture_content):
    (fixture_content / "exercises/.hidden/py-98-left").mkdir(parents=True)
    (fixture_content / "exercises/python/__pycache__").mkdir()

    assert validate_content(fixture_content, run=False).problems == []


def test_prompt_without_examples_is_reported(fixture_content):
    edit(fixture_content / DEMO / "prompt.md", "## Examples", "## Samples")

    assert validate_content(fixture_content, run=False).problems == [
        "py-99-demo: prompt.md has no '## Examples' section"
    ]


def test_undecodable_prompt_is_reported(fixture_content):
    (fixture_content / DEMO / "prompt.md").write_bytes(b"\xff\xfe## Examples")

    assert validate_content(fixture_content, run=False).problems == [
        "py-99-demo: prompt.md is not valid UTF-8"
    ]


def test_wrong_leetcode_link_is_reported(fixture_content):
    meta = fixture_content / DEMO / "meta.yaml"
    meta.write_text(meta.read_text() + "leetcode_link: https://example.com/two-sum\n")

    assert validate_content(fixture_content, run=False).problems == [
        "py-99-demo: leetcode_link must start with https://leetcode.com/problems/"
    ]


def test_schema_problems_are_reported(fixture_content):
    edit(fixture_content / DEMO / "meta.yaml", "level: easy", "level: extreme")

    problems = validate_content(fixture_content).problems

    assert len(problems) == 1
    assert problems[0].startswith(f"{DEMO}/meta.yaml: level: ")


@pytest.mark.parametrize(
    ("after", "question_id"),
    [
        ('answer: "[1, 2]"\n    explanation: Assignment', "py-r002"),
        ('answer: "[1, 2]"\n    explanation: The default', "py-r001"),
    ],
)
def test_accept_on_a_question_that_is_not_short_is_reported(fixture_content, after, question_id):
    edit(
        fixture_content / "recall/python.yaml",
        after,
        after.replace("\n", '\n    accept: ["[1,2]"]\n'),
    )

    [problem] = validate_content(fixture_content, run=False).problems

    assert question_id in problem
    assert "accept is only allowed for short" in problem


@pytest.mark.parametrize("duplicate", ['"[1, 2]"', '"  [1,   2] "'])
def test_duplicate_choices_are_reported(fixture_content, duplicate):
    edit(fixture_content / "recall/python.yaml", '- "[2]"', f"- {duplicate}")

    [problem] = validate_content(fixture_content, run=False).problems

    assert "choices must be different" in problem


def test_choices_that_differ_only_in_case_are_duplicates(fixture_content):
    path = fixture_content / "recall/python.yaml"
    edit(path, '- "[2]"', '- "None"')
    edit(path, '- "[1]"', '- "none"')

    [problem] = validate_content(fixture_content, run=False).problems

    assert "choices must be different" in problem


def test_missing_content_folder_is_reported(tmp_path):
    report = validate_content(tmp_path / "nowhere")

    assert report.problems == [f"content folder not found: {tmp_path / 'nowhere'}"]
    assert report.counts == {}


def test_counts_by_kind_track_level(fixture_content):
    assert validate_content(fixture_content, run=False).counts == {
        ("exercise", "python", "easy"): 2,
        ("recall", "python", "easy"): 2,
        ("recall", "python", "medium"): 1,
    }


def test_no_run_skips_the_code_checks(fixture_content):
    (fixture_content / DEMO / "reference.py").write_text(BROKEN_REFERENCE)

    assert validate_content(fixture_content, run=False).problems == []


def test_cli_exit_codes(fixture_content):
    runner = CliRunner()
    result = runner.invoke(app, ["dev", "validate"])
    assert result.exit_code == 0
    assert "exercise" in result.output and "recall" in result.output
    assert result.output.rstrip().endswith("0 problems")

    (fixture_content / DEMO / "reference.py").write_text(BROKEN_REFERENCE)
    result = runner.invoke(app, ["dev", "validate"])
    assert result.exit_code == 1
    assert "reference solution fails" in result.output
    assert result.output.rstrip().endswith("1 problem")

    result = runner.invoke(app, ["dev", "validate", "--no-run"])
    assert result.exit_code == 0


def test_dev_commands_are_hidden_from_help():
    result = CliRunner().invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "dev" not in result.output


TOPIC = "courses/demo/01-demo-topic"
QUESTIONS = "recall/ai-engineering.yaml"


def edit_yaml(path, change):
    data = yaml.safe_load(path.read_text())
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def add_topic(root, number, **changes):
    """A copy of the demo topic as topic `number`, with its own six questions and its own
    design prompt ids, and the demo course's group stretched to hold it."""
    topic_id = f"t{number:02}-extra"
    folder = root / f"courses/demo/{number:02}-extra"
    shutil.copytree(root / TOPIC, folder)
    edit_yaml(
        root / "courses/demo/course.yaml",
        lambda d: d["groups"][-1].update(last=max(d["groups"][-1]["last"], number)),
    )

    def make_its_own(data):
        for prompt in data["design_prompts"]:
            prompt["id"] = f"dp-{number:02}-{prompt['id'].split('-', 2)[2]}"
        data.update(id=topic_id, order=number, **changes)

    edit_yaml(folder / "topic.yaml", make_its_own)

    def copy_questions(data):
        data["questions"] += [
            q | {"id": f"ai-r{number}{i:02}", "topic": topic_id}
            for i, q in enumerate(data["questions"][:6])
        ]

    edit_yaml(root / QUESTIONS, copy_questions)
    return topic_id


def problems(root):
    return validate_content(root, run=False).problems


def test_course_content_is_valid(course_content):
    report = validate_content(course_content)

    assert report.problems == []
    assert report.counts[("exercise", "ai", "easy")] == 1


def test_second_topic_is_valid(course_content):
    add_topic(course_content, 2, prerequisites=["t01-demo-topic"])

    assert problems(course_content) == []


def test_topic_order_must_match_folder(course_content):
    add_topic(course_content, 2)
    edit_yaml(course_content / TOPIC / "topic.yaml", lambda d: d.update(order=2))
    edit_yaml(course_content / "courses/demo/02-extra/topic.yaml", lambda d: d.update(order=1))

    assert problems(course_content) == [
        "t02-extra: order: 1 does not match folder '02-extra'",
        "t01-demo-topic: order: 2 does not match folder '01-demo-topic'",
    ]


def test_design_prompt_ids_are_unique_across_the_course(course_content):
    again = {"id": "dp-01-notes-search", "prompt": "Again.", "checklist": ["a", "b", "c"]}
    add_topic(course_content, 2, design_prompts=[again])

    assert problems(course_content) == [
        "t02-extra: duplicate design prompt id 'dp-01-notes-search' (also in t01-demo-topic)"
    ]


def test_design_prompt_ids_are_unique_in_a_topic(course_content):
    edit_yaml(
        course_content / TOPIC / "topic.yaml",
        lambda d: d["design_prompts"].append(d["design_prompts"][0] | {"prompt": "Again."}),
    )

    assert problems(course_content) == [
        "t01-demo-topic: duplicate design prompt id 'dp-01-notes-search'"
    ]


def test_topic_orders_have_no_gaps(course_content):
    add_topic(course_content, 3)

    assert problems(course_content) == ["demo: topic orders must be 1 to 2 with no gaps: 1, 3"]


@pytest.mark.parametrize("count", [2, 6])
def test_topic_needs_three_to_five_pages(course_content, count):
    for page in (course_content / TOPIC).glob("*.md"):
        page.unlink()
    for number in range(1, count + 1):
        (course_content / TOPIC / f"{number:02}-page.md").write_text("# Page\n\nText.\n")

    assert problems(course_content) == [f"t01-demo-topic: needs 3 to 5 pages, found {count}"]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Text first.\n\n# Title\n",
        "\n# Title\n",
        "## Title\n",
        "# \n\nText.\n",
        "# Title\n\nText.\n\n# Another\n",
        "# Title\n\n```python\nx = 1\n```\n\n# Another\n",
        "# Title\n\n````\n```\n````\n\n# Another\n",
    ],
)
def test_page_needs_one_h1_first(course_content, text):
    (course_content / TOPIC / "02-scoring.md").write_text(text)

    assert problems(course_content) == [
        "t01-demo-topic: 02-scoring.md: needs exactly one '# ' heading, on the first line"
    ]


@pytest.mark.parametrize(
    "block",
    [
        "```\n# a comment\n```",
        "~~~python\n# a comment\n~~~",
        "```python\n# a comment\n  ```",
        "````\n```\n# a comment\n```\n````",
        "```\n~~~\n# a comment\n```",
    ],
)
def test_hash_lines_in_code_blocks_are_not_headings(course_content, block):
    (course_content / TOPIC / "02-scoring.md").write_text(f"# Title\n\n{block}\n")

    assert problems(course_content) == []


def test_undecodable_page_is_reported(course_content):
    (course_content / TOPIC / "02-scoring.md").write_bytes(b"\xff\xfe# Title")

    assert problems(course_content) == ["t01-demo-topic: 02-scoring.md is not valid UTF-8"]


def test_a_file_that_is_not_a_page_is_reported(course_content):
    folder = course_content / TOPIC
    for name in ("intro.md", "4-extra.md", "notes.txt"):
        (folder / name).write_text("# Lost\n\nThe app never shows this.\n")
    (folder / "drafts").mkdir()
    (folder / ".DS_Store").write_bytes(b"")  # hidden files are left alone

    assert problems(course_content) == [
        f"t01-demo-topic: not a page name: {name}; pages are NN-page-slug.md"
        for name in ("4-extra.md", "drafts", "intro.md", "notes.txt")
    ]


def test_course_folder_without_topic_yaml_is_reported(course_content):
    (course_content / "courses/demo/02-empty").mkdir()

    assert problems(course_content) == ["courses/demo/02-empty: missing topic.yaml"]


def test_course_folder_without_course_yaml_is_reported(course_content):
    shutil.copytree(course_content / TOPIC, course_content / "courses/other/01-demo-topic")
    (course_content / "courses/.hidden").mkdir()

    assert problems(course_content) == ["courses/other: missing course.yaml"]


@pytest.mark.parametrize("prerequisite", ["t01-demo-topic", "t02-extra", "t09-nowhere"])
def test_prerequisite_must_be_earlier(course_content, prerequisite):
    add_topic(course_content, 2)
    edit_yaml(
        course_content / TOPIC / "topic.yaml",
        lambda d: d.update(prerequisites=[prerequisite]),
    )

    assert problems(course_content) == [
        f"t01-demo-topic: prerequisite {prerequisite!r} is not an earlier topic of demo"
    ]


@pytest.mark.parametrize("field", ["prepare", "resources"])
def test_topic_resources_must_exist(course_content, field):
    edit_yaml(course_content / TOPIC / "topic.yaml", lambda d: d.update({field: ["nope"]}))

    assert problems(course_content) == ["t01-demo-topic: unknown resource 'nope'"]


@pytest.mark.parametrize("exercise", ["py-99-demo", "ai-99-nope"])
def test_topic_exercise_must_be_ai_track(course_content, exercise):
    edit_yaml(course_content / TOPIC / "topic.yaml", lambda d: d.update(exercise=exercise))

    assert problems(course_content) == [
        f"t01-demo-topic: exercise {exercise!r} is not an exercise in the ai track"
    ]


def test_topic_needs_six_questions_two_levels(course_content):
    edit_yaml(course_content / QUESTIONS, lambda d: d["questions"].pop())

    assert problems(course_content) == ["t01-demo-topic: needs at least 6 questions, found 5"]


def test_topic_questions_need_two_levels(course_content):
    def all_easy(data):
        for question in data["questions"]:
            question["level"] = "easy"

    edit_yaml(course_content / QUESTIONS, all_easy)

    assert problems(course_content) == ["t01-demo-topic: its questions need at least two levels"]


def test_question_topic_must_be_loaded(course_content):
    def add_stray(data):
        data["questions"].append(data["questions"][0] | {"id": "ai-r950", "topic": "t09-nowhere"})

    edit_yaml(course_content / QUESTIONS, add_stray)

    assert problems(course_content) == ["ai-r950: unknown topic 't09-nowhere'"]


def test_every_ai_engineering_question_has_a_topic(course_content):
    def add_strays(data):
        stray = {key: value for key, value in data["questions"][0].items() if key != "topic"}
        data["questions"] += [
            stray | {"id": "ai-r950"},
            stray | {"id": "py-r950", "track": "python"},
            stray | {"id": "al-r950", "track": "algorithms"},
        ]

    edit_yaml(course_content / QUESTIONS, add_strays)

    assert problems(course_content) == [
        "ai-r950: no topic; every ai-engineering question belongs to a course topic"
    ]


def test_a_course_with_no_topics_yet_cannot_take_questions_without_one(two_courses):
    # Hidden as a draft, such a course would take every question on the track with it.
    gamma = two_courses / "courses/gamma"
    gamma.mkdir()
    meta = {"id": "gamma", "title": "Gamma course", "subject": "gamma", "order": 3}
    meta |= {"draft": True, "topic_prefix": "g", "recall_track": "python"}
    group = {"title": "Problems", "first": 1, "last": 1, "kind": "problems", "pages": [3, 5]}
    (gamma / "course.yaml").write_text(yaml.safe_dump(meta | {"groups": [group]}), "utf-8")
    assert problems(two_courses) == []
    question = {"id": "py-r950", "track": "python", "level": "easy", "type": "short"}
    question |= {"question": "Is 2 even?", "answer": "yes", "explanation": "It is."}
    (two_courses / "recall/python.yaml").write_text(
        yaml.safe_dump({"questions": [question]}), "utf-8"
    )

    assert problems(two_courses) == [
        "py-r950: no topic; every python question belongs to a course topic"
    ]


def test_ai_engineering_questions_need_no_topic_without_a_course(fixture_content):
    question = {
        "id": "ai-r950",
        "track": "ai-engineering",
        "level": "easy",
        "type": "short",
        "question": "What does a search return first?",
        "answer": "best match",
        "explanation": "The results are ordered by score, the best first.",
    }
    path = fixture_content / QUESTIONS
    assert not path.exists()
    path.write_text(yaml.safe_dump({"questions": [question]}), encoding="utf-8")

    report = validate_content(fixture_content, run=False)

    assert report.problems == []
    assert report.counts[("recall", "ai-engineering", "easy")] == 1


# Two courses: alpha (prefix t) and beta (prefix s, a draft), whose topic 1 is in a lessons
# group with pages 3 to 5 and topic 2 in a problems group with pages 5 to 7.
BETA = "courses/beta"
CACHING = f"{BETA}/01-caching"
SHORTENER = f"{BETA}/02-link-shortener"


def test_two_courses_content_is_valid(two_courses):
    report = validate_content(two_courses)

    assert report.problems == []
    assert report.counts[("exercise", "system-design", "easy")] == 1
    assert report.counts[("recall", "system-design", "hard")] == 2


def test_topic_orders_run_per_course(two_courses):
    # Each course numbers its topics from 1.
    assert problems(two_courses) == []

    # Beta without its topic 1.
    shutil.rmtree(two_courses / CACHING)
    edit_yaml(
        two_courses / "recall/system-design.yaml",
        lambda d: d.update(questions=[q for q in d["questions"] if q["topic"] != "s01-caching"]),
    )
    edit_yaml(two_courses / SHORTENER / "topic.yaml", lambda d: d.update(prerequisites=[]))

    # Alpha's topic 1 does not fill the gap in beta.
    assert problems(two_courses) == ["beta: topic orders must be 1 to 1 with no gaps: 2"]


def set_page_count(folder, count):
    """Keep the folder's first `count` pages, adding plain ones after them if there are fewer."""
    pages = sorted(folder.glob("[0-9][0-9]-*.md"))
    for page in pages[count:]:
        page.unlink()
    for number in range(len(pages) + 1, count + 1):
        (folder / f"{number:02}-more.md").write_text("# More\n\nText.\n")


@pytest.mark.parametrize(
    ("folder", "count", "expected"),
    [
        (SHORTENER, 4, ["s02-link-shortener: needs 5 to 7 pages, found 4"]),
        (SHORTENER, 7, []),
        (SHORTENER, 8, ["s02-link-shortener: needs 5 to 7 pages, found 8"]),
        (CACHING, 3, []),
        (CACHING, 6, ["s01-caching: needs 3 to 5 pages, found 6"]),
    ],
)
def test_group_page_limits(two_courses, folder, count, expected):
    set_page_count(two_courses / folder, count)

    assert problems(two_courses) == expected


LESSONS = {"title": "Building blocks", "kind": "lessons", "pages": [3, 5]}
PROBLEMS = {"title": "Problems", "kind": "problems", "pages": [5, 7]}


@pytest.mark.parametrize(
    ("course", "groups", "draft", "expected"),
    [
        (
            "beta",
            [LESSONS | {"first": 1, "last": 1}, PROBLEMS | {"first": 3, "last": 3}],
            True,
            ["beta: group 2 starts at topic 3, leaving a gap; it should start at 2"],
        ),
        (
            "beta",
            [PROBLEMS | {"first": 2, "last": 2}],
            True,
            ["beta: group 1 starts at topic 2, leaving a gap; it should start at 1"],
        ),
        (
            "beta",
            [LESSONS | {"first": 1, "last": 2}, PROBLEMS | {"first": 2, "last": 2}],
            True,
            ["beta: group 2 starts at topic 2, overlapping an earlier group; it should start at 3"],
        ),
        # A group nested in an earlier one leaves where the next should start unchanged.
        (
            "beta",
            [
                LESSONS | {"first": 1, "last": 5},
                PROBLEMS | {"first": 2, "last": 3},
                PROBLEMS | {"first": 6, "last": 6},
            ],
            True,
            ["beta: group 2 starts at topic 2, overlapping an earlier group; it should start at 6"],
        ),
        (
            "beta",
            [LESSONS | {"first": 1, "last": 1}],
            True,
            ["s02-link-shortener: in no group; the groups of beta end at topic 1"],
        ),
        # A draft course is still being written: its groups may run past its last topic, and
        # trailing groups may hold no topic yet.
        (
            "beta",
            [LESSONS | {"first": 1, "last": 1}, PROBLEMS | {"first": 2, "last": 16}],
            True,
            [],
        ),
        (
            "beta",
            [
                LESSONS | {"first": 1, "last": 1},
                PROBLEMS | {"first": 2, "last": 2},
                PROBLEMS | {"first": 3, "last": 5},
            ],
            True,
            [],
        ),
        # A course that isn't a draft has exactly the topics its groups hold.
        (
            "beta",
            [LESSONS | {"first": 1, "last": 1}, PROBLEMS | {"first": 2, "last": 16}],
            False,
            ["beta: the groups run to topic 16, but the last topic is 2"],
        ),
        (
            "alpha",
            [LESSONS | {"first": 1, "last": 3}],
            False,
            ["alpha: the groups run to topic 3, but the last topic is 1"],
        ),
    ],
)
def test_groups_cover_every_topic(two_courses, course, groups, draft, expected):
    edit_yaml(
        two_courses / f"courses/{course}/course.yaml",
        lambda d: d.update(groups=groups, draft=draft),
    )

    assert problems(two_courses) == expected


def test_courses_need_their_own_topic_prefix(two_courses):
    gamma = two_courses / "courses/gamma"
    gamma.mkdir()
    # A third course with no topics yet, so that only the prefix is shared, with beta.
    (gamma / "course.yaml").write_text(
        "id: gamma\n"
        "title: Gamma course\n"
        "subject: gamma\n"
        "order: 3\n"
        "draft: true\n"
        "topic_prefix: s\n"
        "recall_track: python\n"
        "groups:\n"
        "  - {first: 1, last: 1, kind: problems, pages: [5, 7]}\n",
        encoding="utf-8",
    )

    assert problems(two_courses) == [
        "gamma: topic_prefix 's' is already beta's; each course needs its own"
    ]


def test_a_course_without_topics_must_be_a_draft(two_courses):
    shutil.rmtree(two_courses / "courses/alpha/01-alpha-basics")
    (two_courses / "recall/ai-engineering.yaml").unlink()

    assert problems(two_courses) == ["alpha: the groups run to topic 1, but it has no topics"]

    edit_yaml(two_courses / "courses/alpha/course.yaml", lambda d: d.update(draft=True))

    assert problems(two_courses) == []


@pytest.mark.parametrize(
    ("folder", "exercise", "expected"),
    [
        (CACHING, None, "s01-caching: needs an exercise in the system-design track"),
        (
            CACHING,
            "ai-99-alpha",
            "s01-caching: exercise 'ai-99-alpha' is not an exercise in the system-design track",
        ),
        (
            CACHING,
            "sd-99-nope",
            "s01-caching: exercise 'sd-99-nope' is not an exercise in the system-design track",
        ),
        (
            "courses/alpha/01-alpha-basics",
            "sd-99-cache",
            "t01-alpha-basics: exercise 'sd-99-cache' is not an exercise in the ai track",
        ),
    ],
)
def test_lessons_need_an_exercise_on_the_course_track(two_courses, folder, exercise, expected):
    edit_yaml(two_courses / folder / "topic.yaml", lambda d: d.update(exercise=exercise))

    assert problems(two_courses) == [expected]


def test_problems_have_no_exercise(two_courses):
    edit_yaml(two_courses / SHORTENER / "topic.yaml", lambda d: d.update(exercise="sd-99-cache"))

    assert problems(two_courses) == [
        "s02-link-shortener: a problems topic has no exercise; found 'sd-99-cache'"
    ]


@pytest.mark.parametrize(
    ("prerequisite", "expected"),
    [
        ("s01-caching", []),
        (
            "t01-alpha-basics",
            ["s02-link-shortener: prerequisite 't01-alpha-basics' is not an earlier topic of beta"],
        ),
    ],
)
def test_prerequisite_must_be_earlier_in_same_course(two_courses, prerequisite, expected):
    edit_yaml(
        two_courses / SHORTENER / "topic.yaml",
        lambda d: d.update(prerequisites=[prerequisite]),
    )

    assert problems(two_courses) == expected


def test_every_question_on_a_course_recall_track_has_a_topic(two_courses):
    def add_stray(data):
        stray = {key: value for key, value in data["questions"][0].items() if key != "topic"}
        data["questions"].append(stray | {"id": "sd-r950"})

    edit_yaml(two_courses / "recall/system-design.yaml", add_stray)

    assert problems(two_courses) == [
        "sd-r950: no topic; every system-design question belongs to a course topic"
    ]


def test_course_orders_unique_across_courses(two_courses):
    edit_yaml(two_courses / BETA / "course.yaml", lambda d: d.update(order=1))

    assert problems(two_courses) == ["beta: order 1 is already alpha's; each course needs its own"]


def test_topic_slugs_unique_across_courses(two_courses):
    # Beta's caching topic takes the slug of alpha's topic.
    (two_courses / CACHING).rename(two_courses / BETA / "01-alpha-basics")
    edit_yaml(
        two_courses / BETA / "01-alpha-basics/topic.yaml",
        lambda d: d.update(id="s01-alpha-basics"),
    )
    edit_yaml(
        two_courses / "recall/system-design.yaml",
        lambda d: [
            q.update(topic="s01-alpha-basics")
            for q in d["questions"]
            if q["topic"] == "s01-caching"
        ],
    )
    edit_yaml(
        two_courses / SHORTENER / "topic.yaml",
        lambda d: d.update(prerequisites=["s01-alpha-basics"]),
    )

    assert problems(two_courses) == [
        "s01-alpha-basics: duplicate topic slug 'alpha-basics' (also in t01-alpha-basics)"
    ]


def test_design_prompt_ids_unique_across_courses(two_courses):
    edit_yaml(
        two_courses / "courses/alpha/01-alpha-basics/topic.yaml",
        lambda d: d.update(
            design_prompts=[
                {"id": "dp-s02-link-shortener", "prompt": "Again.", "checklist": ["a", "b", "c"]}
            ]
        ),
    )

    assert problems(two_courses) == [
        (
            "s02-link-shortener: duplicate design prompt id 'dp-s02-link-shortener'"
            " (also in t01-alpha-basics)"
        )
    ]


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        (
            {"recall_track": "ai-engineering"},
            "beta: recall_track 'ai-engineering' is already alpha's; each course needs its own",
        ),
        (
            {"exercise_track": "ai"},
            "beta: exercise_track 'ai' is already alpha's; each course needs its own",
        ),
        (
            {"exercise_track": "python"},
            "beta: exercise_track 'python' is a drill track; a course needs one of its own",
        ),
    ],
)
def test_course_tracks_are_their_own(two_courses, changes, expected):
    edit_yaml(two_courses / BETA / "course.yaml", lambda d: d.update(changes))

    assert expected in problems(two_courses)


def add_question(root, bank, **changes):
    """A copy of the bank's first question, changed."""
    edit_yaml(root / bank, lambda d: d["questions"].append(d["questions"][0] | changes))


@pytest.mark.parametrize(
    ("bank", "question_id", "topic", "expected"),
    [
        (
            "recall/system-design.yaml",
            "sd-r950",
            "t01-alpha-basics",
            (
                "sd-r950: topic 't01-alpha-basics' is not a topic of beta,"
                " the course for system-design questions"
            ),
        ),
        (
            "recall/ai-engineering.yaml",
            "ai-r950",
            "s01-caching",
            (
                "ai-r950: topic 's01-caching' is not a topic of alpha,"
                " the course for ai-engineering questions"
            ),
        ),
    ],
)
def test_question_topic_must_be_in_its_course(two_courses, bank, question_id, topic, expected):
    add_question(two_courses, bank, id=question_id, topic=topic)

    assert problems(two_courses) == [expected]


@pytest.mark.parametrize("topic", ["t01-alpha-basics", "t09-nowhere"])
def test_topic_only_on_a_course_track(two_courses, topic):
    add_question(
        two_courses, "recall/ai-engineering.yaml", id="py-r950", track="python", topic=topic
    )

    assert problems(two_courses) == [
        f"py-r950: topic {topic!r}, but no course takes python questions"
    ]


def shortener_prompt(root, change):
    edit_yaml(root / SHORTENER / "topic.yaml", lambda d: change(d["design_prompts"]))


@pytest.mark.parametrize("count", [0, 2])
def test_problem_topic_needs_one_design_prompt(two_courses, count):
    def change(prompts):
        second = prompts[0] | {"id": "dp-s02-another"}
        prompts[:] = [prompts[0], second][:count]

    shortener_prompt(two_courses, change)

    assert problems(two_courses) == [
        f"s02-link-shortener: a problems topic has exactly one design prompt, found {count}"
    ]


@pytest.mark.parametrize(("count", "reported"), [(4, True), (5, False), (8, False), (9, True)])
def test_problem_checklist_has_five_to_eight_items(two_courses, count, reported):
    items = [f"Says thing {number}" for number in range(count)]
    shortener_prompt(two_courses, lambda prompts: prompts[0].update(checklist=items))

    expected = [
        (f"s02-link-shortener: dp-s02-link-shortener: needs 5 to 8 checklist items, found {count}")
    ]
    assert problems(two_courses) == (expected if reported else [])


@pytest.mark.parametrize("prompt_id", ["dp-s01-link-shortener", "dp-02-link-shortener"])
def test_problem_prompt_id_names_its_topic(two_courses, prompt_id):
    shortener_prompt(two_courses, lambda prompts: prompts[0].update(id=prompt_id))

    assert problems(two_courses) == [
        f"s02-link-shortener: design prompt id {prompt_id!r} does not start with 'dp-s02-'"
    ]


@pytest.mark.parametrize(
    ("block", "found"),
    [
        ("```text\na ──► b\n```", True),
        ("~~~ text\na\n~~~", True),
        ("```\na\n```", False),
        ("```python\nx = 1\n```", False),
        ("````markdown\n```text\na\n```\n````", False),
        ("A text diagram.", False),
    ],
)
def test_problem_topic_needs_a_text_diagram(two_courses, block, found):
    page = two_courses / SHORTENER / "03-high-level-design.md"
    page.write_text(f"# High-level design\n\n{block}\n", encoding="utf-8")

    expected = ["s02-link-shortener: a problems topic needs at least one ```text diagram"]
    assert problems(two_courses) == ([] if found else expected)


@pytest.mark.parametrize(
    "line",
    [
        "x" * (MAX_FENCED_WIDTH + 1),
        "─" * (MAX_FENCED_WIDTH + 1),
        "漢" * (MAX_FENCED_WIDTH // 2 + 1),  # two cells each
        "\t" + "x" * (MAX_FENCED_WIDTH - 3),  # a tab is shown as four spaces
    ],
)
def test_wide_fenced_line_is_reported(two_courses, line):
    wide = "x" * 200  # prose wraps, so only lines in code blocks count
    page = two_courses / SHORTENER / "04-deep-dive.md"
    page.write_text(f"# Deep dive\n\n{wide}\n\n```text\nok\n{line}\n```\n\n{wide}\n")
    width = cell_len(line.expandtabs(4))

    assert width > MAX_FENCED_WIDTH
    assert problems(two_courses) == [
        (
            f"s02-link-shortener: 04-deep-dive.md: line 7 is {width} cells wide;"
            f" a line in a code block fits {MAX_FENCED_WIDTH}"
        )
    ]


NESTED = "start code blocks at the left margin, not inside a list or quote"


@pytest.mark.parametrize(
    ("block", "line"),
    [
        ("  ```text\na\n  ```", 3),
        ("- item\n\n  ```text\n  a\n  ```", 5),
        ("10. item\n\n    ```text\n    a\n    ```", 5),
        ("- ```text\n  a\n  ```", 3),
        ("> ```text\n> a\n> ```", 3),
        (">~~~\n> a\n>~~~", 3),
    ],
)
def test_fence_in_a_list_or_quote_is_reported(course_content, block, line):
    (course_content / TOPIC / "02-scoring.md").write_text(f"# Title\n\n{block}\n\nText.\n")

    assert problems(course_content) == [f"t01-demo-topic: 02-scoring.md: line {line}: {NESTED}"]


def test_fence_shown_inside_a_code_block_is_not_reported(course_content):
    block = "````markdown\n- item\n\n  ```\n> ```\n````"
    (course_content / TOPIC / "02-scoring.md").write_text(f"# Title\n\n{block}\n")

    assert problems(course_content) == []


def test_inline_triple_backticks_are_not_a_fence(course_content):
    text = f"# Title\n\n```x``` is inline\n\n{'word ' * 30}\n"
    (course_content / TOPIC / "02-scoring.md").write_text(text)

    assert problems(course_content) == []


@pytest.mark.parametrize("block", ["```text\n```", "```text\n\n   \n```", "```text"])
def test_empty_text_block_is_not_a_diagram(two_courses, block):
    page = two_courses / SHORTENER / "03-high-level-design.md"
    page.write_text(f"# High-level design\n\n{block}\n", encoding="utf-8")

    assert problems(two_courses) == [
        "s02-link-shortener: a problems topic needs at least one ```text diagram"
    ]
