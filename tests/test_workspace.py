from aep.workspace import is_modified, prepare_workspace, solution_path


def test_prepare_workspace_copies_starter_and_prompt(fixture_exercise, tmp_path):
    p = prepare_workspace(fixture_exercise, tmp_path)

    assert p == solution_path(tmp_path, "py-99-demo") == tmp_path / "py-99-demo" / "solution.py"
    assert p.read_bytes() == fixture_exercise.starter_path.read_bytes()
    assert (p.parent / "PROMPT.md").read_text() == fixture_exercise.prompt_text()


def test_prepare_workspace_never_overwrites_learner_code(fixture_exercise, tmp_path):
    p = prepare_workspace(fixture_exercise, tmp_path)
    p.write_text("my work")

    prepare_workspace(fixture_exercise, tmp_path)

    assert p.read_text() == "my work" and (p.parent / "PROMPT.md").exists()


def test_prepare_workspace_refreshes_the_prompt(fixture_exercise, tmp_path):
    prepare_workspace(fixture_exercise, tmp_path)
    fixture_exercise.prompt_path.write_text("updated by git pull\n")

    p = prepare_workspace(fixture_exercise, tmp_path)

    assert (p.parent / "PROMPT.md").read_text() == "updated by git pull\n"


def test_is_modified_is_false_without_a_solution(fixture_exercise, tmp_path):
    assert not is_modified(fixture_exercise, tmp_path)


def test_is_modified_ignores_whitespace_only_changes(fixture_exercise, tmp_path):
    p = prepare_workspace(fixture_exercise, tmp_path)
    assert not is_modified(fixture_exercise, tmp_path)

    p.write_text(p.read_text().replace("\n", "  \r\n"))
    assert not is_modified(fixture_exercise, tmp_path)

    p.write_text(p.read_text() + "\nx = 1\n")
    assert is_modified(fixture_exercise, tmp_path)


def test_is_modified_accepts_a_solution_that_is_not_utf8(fixture_exercise, tmp_path):
    p = prepare_workspace(fixture_exercise, tmp_path)
    p.write_bytes(b"\xff\xfe not text")

    assert is_modified(fixture_exercise, tmp_path)
