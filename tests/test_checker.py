import os
import tempfile
import time

import pytest

from aep.checker import (
    MAX_OUTPUT_CHARS,
    CheckedTest,
    _status,
    check_workspace,
    child_env,
    run_tests,
)
from aep.errors import NotFoundError
from aep.workspace import prepare_workspace

TEST_ADD = """\
from solution import add


def test_a():
    assert add(2, 3) == 5
"""

TEST_ADD_TWICE = (
    TEST_ADD
    + """

def test_b():
    assert add(-4, 1) == -3
"""
)

GOOD_ADD = "def add(a, b):\n    return a + b\n"


def write(tmp_path, test_src, solution_src):
    test_file = tmp_path / "test_case.py"
    solution_file = tmp_path / "my_solution.py"
    test_file.write_text(test_src)
    solution_file.write_text(solution_src)
    return test_file, solution_file


def is_running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_passing_solution(tmp_path):
    r = run_tests(*write(tmp_path, TEST_ADD, GOOD_ADD))

    assert r.status == "passed" and r.passed_count == 1
    assert r.all_passed and r.failed_names == []


def test_failing_solution_reports_names_and_message(tmp_path):
    r = run_tests(*write(tmp_path, TEST_ADD_TWICE, "def add(a, b):\n    return abs(a) + b\n"))

    assert r.status == "failed" and r.failed_names == ["test_b"]
    assert r.passed_count == 1 and not r.all_passed
    assert "assert" in next(t for t in r.tests if t.name == "test_b").message


def test_failure_message_is_cut(tmp_path, monkeypatch):
    # pytest already shortens long messages in its XML to less than our limit,
    # so lower the limit to see the cut.
    monkeypatch.setattr("aep.checker.MAX_MESSAGE_CHARS", 20)
    test_src = "def test_a():\n    raise ValueError('x' * 100)\n"

    r = run_tests(*write(tmp_path, test_src, GOOD_ADD))

    assert r.status == "failed" and r.tests[0].message == "ValueError: xxxxxxxx"


def test_failure_messages_drop_pytest_notes_the_learner_cannot_act_on(tmp_path):
    # The learner never sees the JUnit XML and never runs pytest with -v.
    test_src = """\
def test_lists():
    assert list(range(100)) == list(range(1, 101))


def test_dicts():
    assert {"a": 1, "b": 2} == {"a": 1, "b": 3}


def test_text():
    assert "a" * 60 + "b" == "a" * 60 + "c"


def test_many_lines():
    raise ValueError("\\n".join(f"row {n}" for n in range(100)))


def test_one_long_line():
    raise ValueError("x" * 600)
"""

    r = run_tests(*write(tmp_path, test_src, GOOD_ADD))

    lists, dicts, text, many_lines, long_line = (test.message for test in r.tests)
    assert lists.endswith("At index 0 diff: 0 != 1")
    assert "\n  Omitting 1 identical items\n  Differing items:\n" in dicts
    assert dicts.endswith("{'b': 2} != {'b': 3}")
    assert "\n  Skipping 50 identical leading characters in diff\n" in text
    # pytest keeps whole lines up to about 500 characters: say that more followed.
    assert many_lines.startswith("ValueError: row 0\nrow 1\n")
    assert many_lines.endswith("\n…") and "row 99" not in many_lines
    assert long_line.startswith("ValueError: xxx") and long_line.endswith("x...")
    assert not [m for m in (lists, dicts, text, many_lines) if "-v" in m or "element" in m]


@pytest.mark.parametrize("name", ["CI", "BUILD_NUMBER"])
def test_failure_messages_are_the_same_on_a_ci_machine(tmp_path, monkeypatch, name):
    # pytest writes a failed assert's whole diff when it thinks it is on a CI server.
    monkeypatch.setenv(name, "1")
    test_src = "def test_a():\n    assert list(range(100)) == list(range(1, 101))\n"

    r = run_tests(*write(tmp_path, test_src, GOOD_ADD))

    assert r.tests[0].message.endswith("At index 0 diff: 0 != 1")


def test_each_test_keeps_what_it_printed(tmp_path):
    solution = 'def add(a, b):\n    print("adding", a, b)\n    print("  done")\n    return a - b\n'
    test_src = TEST_ADD_TWICE + "\n\ndef test_c():\n    assert True\n"

    r = run_tests(*write(tmp_path, test_src, solution))

    assert [test.stdout for test in r.tests] == [
        "adding 2 3\n  done",
        "adding -4 1\n  done",
        "",
    ]


def test_what_passing_tests_print_is_left_out(tmp_path):
    solution = 'def add(a, b):\n    print("adding", a, b)\n    return a + b\n'
    test_src = TEST_ADD + "\n\ndef test_b():\n    assert add(1, 1) == 3\n"

    r = run_tests(*write(tmp_path, test_src, solution))

    assert r.status == "failed"
    assert [test.stdout for test in r.tests] == ["", "adding 1 1"]


def test_syntax_error_is_error(tmp_path):
    r = run_tests(*write(tmp_path, TEST_ADD, "def add(:\n"))

    assert r.status == "error" and "SyntaxError" in r.output


def test_no_tests_is_error(tmp_path):
    r = run_tests(*write(tmp_path, "", GOOD_ADD))

    assert r.status == "error" and r.tests == ()


def test_exiting_before_the_report_is_written_is_error(tmp_path):
    r = run_tests(*write(tmp_path, TEST_ADD, "import os\nos._exit(0)\n"))

    assert r.status == "error" and not r.all_passed


def test_a_skipped_test_is_failing_with_its_reason(tmp_path):
    # Learner code can call pytest.skip, and pytest's exit code is 0 for a skip.
    solution = "import pytest\n\ndef add(a, b):\n    pytest.skip('not finished')\n"

    r = run_tests(*write(tmp_path, TEST_ADD, solution))

    assert r.status == "failed" and r.failed_names == ["test_a"]
    assert r.passed_count == 0 and r.tests[0].message == "Skipped: not finished"


def test_one_skipped_test_among_passing_ones_is_failing(tmp_path):
    test_src = TEST_ADD + "\n\ndef test_b():\n    __import__('pytest').skip()\n"

    r = run_tests(*write(tmp_path, test_src, GOOD_ADD))

    assert r.status == "failed" and r.failed_names == ["test_b"]
    assert r.passed_count == 1 and r.tests[1].message == "Skipped"


def test_exit_code_0_with_a_failing_test_in_the_report_is_failed(tmp_path):
    # The report is written before the exit code is set, so the report decides.
    solution = "import atexit, os\natexit.register(os._exit, 0)\n\ndef add(a, b):\n    return 0\n"

    r = run_tests(*write(tmp_path, TEST_ADD, solution))

    assert r.status == "failed" and r.failed_names == ["test_a"]


def test_exit_code_1_with_every_test_passed_is_error():
    assert _status(1, (CheckedTest("test_a", True, ""), CheckedTest("test_b", True, ""))) == "error"


def test_exit_code_1_with_every_test_in_the_report_passed_is_error(tmp_path):
    solution = "import atexit, os\natexit.register(os._exit, 1)\n\n" + GOOD_ADD

    r = run_tests(*write(tmp_path, TEST_ADD, solution))

    assert r.status == "error" and r.passed_count == 1


def test_a_run_stopped_inside_a_test_is_error(tmp_path):
    # pytest.exit(returncode=0) ends the run with exit code 0 and an unnamed <testcase>.
    solution = "import pytest\n\ndef add(a, b):\n    pytest.exit('stop', returncode=0)\n"

    r = run_tests(*write(tmp_path, TEST_ADD_TWICE, solution))

    assert r.status == "error" and not r.all_passed


@pytest.mark.parametrize(
    "addopts", ["--collect-only", "-k no_such_test", "--no-such-option", "-p no_such_plugin"]
)
def test_pytest_options_from_the_environment_are_ignored(tmp_path, monkeypatch, addopts):
    monkeypatch.setenv("PYTEST_ADDOPTS", addopts)
    failing = "def add(a, b):\n    return 0\n"

    assert run_tests(*write(tmp_path, TEST_ADD, failing)).status == "failed"
    r = run_tests(*write(tmp_path, TEST_ADD, GOOD_ADD))
    assert r.status == "passed" and r.passed_count == 1


PASS_EVERY_TEST = """\
import pytest


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    report.outcome = "passed"
    return report
"""


@pytest.mark.parametrize(
    "files",
    [
        {"pytest.ini": "[pytest]\naddopts = --collect-only\n"},
        {"pytest.ini": "[pytest]\naddopts = -k nothing\n"},
        {"pyproject.toml": '[tool.pytest.ini_options]\naddopts = "--collect-only"\n'},
        {"pytest.ini": "[pytest]\n", "conftest.py": PASS_EVERY_TEST},
    ],
    ids=["collect-only", "k-nothing", "pyproject", "conftest"],
)
def test_pytest_configuration_above_the_temp_folder_is_ignored(
    fixture_exercise, tmp_path, monkeypatch, files
):
    # The temp folder can sit inside a project with its own pytest setup.
    project = tmp_path / "project"
    project.mkdir()
    for name, text in files.items():
        (project / name).write_text(text)
    monkeypatch.setattr(tempfile, "tempdir", str(project))

    starter = run_tests(fixture_exercise.test_path, fixture_exercise.starter_path)
    reference = run_tests(fixture_exercise.test_path, fixture_exercise.reference_path)

    assert starter.status == "failed"
    assert reference.status == "passed" and reference.passed_count == 2


def test_pytest_plugins_from_the_environment_are_ignored(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTEST_PLUGINS", "no_such_plugin_module")

    r = run_tests(*write(tmp_path, TEST_ADD, GOOD_ADD))

    assert r.status == "passed"


def test_installed_pytest_plugins_are_not_loaded(tmp_path):
    test_src = """\
import os


def test_no_plugin_was_loaded_from_an_installed_package(request):
    assert request.config.pluginmanager.list_plugin_distinfo() == []
    assert not [name for name in os.environ if name.startswith("PYTEST_ADD")]
"""

    r = run_tests(*write(tmp_path, test_src, GOOD_ADD))

    assert r.status == "passed"


def test_infinite_loop_times_out(tmp_path):
    solution = "def add(a, b):\n    while True:\n        pass\n"

    r = run_tests(*write(tmp_path, TEST_ADD, solution), timeout_s=2)

    assert r.status == "timeout" and r.duration_s < 6


def test_timeout_also_kills_processes_the_learner_started(tmp_path):
    pid_file = tmp_path / "pid"
    solution = f"""\
import pathlib
import subprocess

def add(a, b):
    child = subprocess.Popen(["sleep", "30"])
    pathlib.Path({str(pid_file)!r}).write_text(str(child.pid))
    while True:
        pass
"""

    r = run_tests(*write(tmp_path, TEST_ADD, solution), timeout_s=2)

    assert r.status == "timeout" and r.duration_s < 6
    pid = int(pid_file.read_text())
    # The orphan is reaped by the OS shortly after it is killed.
    deadline = time.monotonic() + 2
    while is_running(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not is_running(pid)


def test_huge_output_is_truncated(tmp_path):
    solution = 'def add(a, b):\n    print("x" * 2_000_000)\n    return 0\n'

    r = run_tests(*write(tmp_path, TEST_ADD, solution))

    assert r.status == "failed" and len(r.output) <= MAX_OUTPUT_CHARS + 20
    assert r.output.startswith("…(truncated)\n")
    assert len(r.tests[0].stdout) <= MAX_OUTPUT_CHARS + 20


def test_output_that_is_not_utf8_does_not_crash(tmp_path):
    solution = "import os\nos.write(os.dup(2), b'\\xff')\n" + GOOD_ADD
    test_src = "import os\nos.write(1, b'\\xff\\xfe')\n" + TEST_ADD

    r = run_tests(*write(tmp_path, test_src, solution))

    assert r.status == "passed"


def test_learner_code_cannot_see_api_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-" + "fake-1234567890")
    monkeypatch.setenv("MY_SERVICE_TOKEN", "tok-123")
    test_src = """\
import os


def test_environment_has_no_secrets():
    assert not [n for n in os.environ if "KEY" in n.upper() or "TOKEN" in n.upper()]
    assert not [n for n, v in os.environ.items() if v.startswith("sk-ant")]
"""

    r = run_tests(*write(tmp_path, test_src, GOOD_ADD))

    assert r.status == "passed"


def test_child_env_drops_secret_looking_names_only():
    env = {
        "PATH": "/bin",
        "HOME": "/home/x",
        "openai_api_key": "a",
        "GITHUB_TOKEN": "b",
        "CLIENT_SECRET": "c",
        "DB_Password": "d",
    }

    assert child_env(env) == {"PATH": "/bin", "HOME": "/home/x"}
    assert len(env) == 6


def test_check_workspace_runs_the_exercise_tests(fixture_exercise, tmp_path):
    p = prepare_workspace(fixture_exercise, tmp_path / "ws")
    assert check_workspace(fixture_exercise, tmp_path / "ws").status == "failed"

    p.write_text(fixture_exercise.reference_path.read_text())
    r = check_workspace(fixture_exercise, tmp_path / "ws")

    assert r.status == "passed" and r.passed_count == 2


def test_check_workspace_missing_raises_not_found(fixture_exercise, tmp_path):
    with pytest.raises(NotFoundError) as error:
        check_workspace(fixture_exercise, tmp_path)

    assert str(error.value) == (
        "No workspace for py-99-demo yet. Run `practice next --id py-99-demo`."
    )
