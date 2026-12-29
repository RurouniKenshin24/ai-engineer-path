"""Run an exercise's tests against a solution file in a subprocess.

The learner's code may hang, print megabytes, not parse or read the environment,
so it runs in a throwaway folder, in its own process group, with a time limit and
without any variable that looks like a secret. pytest runs with its own defaults:
no settings from the learner's shell or from a project the temp folder sits in, and
no plugins installed for other projects.
"""

import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from aep.content import Exercise
from aep.errors import NotFoundError
from aep.workspace import solution_path

Status = Literal["passed", "failed", "error", "timeout"]
DEFAULT_TIMEOUT_S = 20.0
MAX_OUTPUT_CHARS = 4000
MAX_MESSAGE_CHARS = 1500

_SECRET_MARKERS = ("KEY", "TOKEN", "SECRET", "PASSWORD")
_CI_MARKERS = ("CI", "BUILD_NUMBER")  # either one stops pytest shortening failure messages

# pytest's notes on its own output, which the learner can't act on: they never see the
# XML report, and they never run pytest with -v or -vv.
_CUT_LINES_NOTE = re.compile(r"\n\[\+\d+ more lines?; full report in element text\]\Z")
_CUT_LINE_NOTE = re.compile(r"\n\[truncated; full report in element text\]\Z")
_VERBOSE_ADVICE = re.compile(r", use '?-vv?'? to show$")
_VERBOSE_ADVICE_LINE = "Use -v to get more diff"
# With junit_logging=system-out, each test's printed output starts with this line.
_CAPTURED_OUT_HEADER = re.compile(r"\A-+ Captured Out -+\n")


@dataclass(frozen=True)
class CheckedTest:  # not named Test* so pytest never tries to collect it
    name: str
    passed: bool
    message: str  # failure message, cut to MAX_MESSAGE_CHARS
    stdout: str = ""  # what the test printed, cut to its last MAX_OUTPUT_CHARS


@dataclass(frozen=True)
class CheckResult:
    status: Status
    tests: tuple[CheckedTest, ...]
    output: str  # tail of stdout+stderr
    duration_s: float

    @property
    def passed_count(self) -> int:
        return sum(test.passed for test in self.tests)

    @property
    def failed_names(self) -> list[str]:
        return [test.name for test in self.tests if not test.passed]

    @property
    def all_passed(self) -> bool:
        return self.status == "passed"


def child_env(env: Mapping[str, str]) -> dict[str, str]:
    """A copy of env without any variable whose name looks like it holds a secret."""
    return {
        name: value
        for name, value in env.items()
        if not any(marker in name.upper() for marker in _SECRET_MARKERS)
    }


def check_workspace(
    ex: Exercise, ws_root: Path, *, timeout_s: float = DEFAULT_TIMEOUT_S
) -> CheckResult:
    solution = solution_path(ws_root, ex.id)
    if not solution.is_file():
        raise NotFoundError(f"No workspace for {ex.id} yet. Run `practice next --id {ex.id}`.")
    return run_tests(ex.test_path, solution, timeout_s=timeout_s)


def run_tests(
    test_file: Path, solution_file: Path, *, timeout_s: float = DEFAULT_TIMEOUT_S
) -> CheckResult:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        tmp = Path(folder)
        shutil.copyfile(test_file, tmp / "test_solution.py")
        shutil.copyfile(solution_file, tmp / "solution.py")
        # pytest takes a pytest.ini as its configuration even when it is empty, and stops
        # looking further up. Without it, a pytest.ini, pyproject.toml or conftest.py in a
        # folder above could deselect the tests or make failing ones pass.
        (tmp / "pytest.ini").write_text("", encoding="utf-8")
        report = tmp / "report.xml"
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        # junit_logging puts what each failing test printed into the report, for the
        # learner to see; what passing tests print is left out.
        command += ["-o", "junit_logging=system-out", "-o", "junit_log_passing_tests=false"]
        command += [f"--junitxml={report}", str(tmp)]

        started = time.monotonic()
        exit_code, output = _run(command, tmp, timeout_s)
        duration_s = time.monotonic() - started

        tests = None if exit_code is None else _read_report(report)

    return CheckResult(_status(exit_code, tests), tests or (), _tail(output), duration_s)


def _status(exit_code: int | None, tests: tuple[CheckedTest, ...] | None) -> Status:
    """Passed only when pytest exits with 0 and the report has tests that all passed.

    pytest also exits with 0 when every test was skipped, so the report decides.
    """
    if exit_code is None:
        return "timeout"
    if not tests or exit_code not in (0, 1):
        return "error"
    if all(test.passed for test in tests):
        return "passed" if exit_code == 0 else "error"
    return "failed"


def _pytest_env() -> dict[str, str]:
    """The child's environment: no secrets, no PYTEST_* or CI settings, no plugin autoloading.

    PYTEST_ADDOPTS=--collect-only, say, would make a check pass with no test run, and
    plugins installed in the environment would load into every check.
    """
    env = {
        name: value
        for name, value in child_env(os.environ).items()
        if not name.startswith("PYTEST_") and name not in _CI_MARKERS
    }
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    return env


def _run(command: list[str], cwd: Path, timeout_s: float) -> tuple[int | None, str]:
    """Return (exit code, stdout+stderr). The exit code is None if the time ran out."""
    with subprocess.Popen(
        command,
        cwd=cwd,
        env=_pytest_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        start_new_session=True,
    ) as process:
        try:
            out, err = process.communicate(timeout=timeout_s)
            return process.returncode, out + err
        except subprocess.TimeoutExpired:
            _kill_group(process)
            try:
                out, err = process.communicate(timeout=1)
            except subprocess.TimeoutExpired:
                # A process that left the group still holds the pipes: give up on the output.
                out, err = "", ""
            return None, out + err
        except BaseException:
            # The child has its own session, so Ctrl-C does not reach it by itself.
            _kill_group(process)
            raise


def _kill_group(process: subprocess.Popen[str]) -> None:
    # macOS raises PermissionError when only an exited, unreaped process is left.
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)


def _read_report(report: Path) -> tuple[CheckedTest, ...] | None:
    """The tests in pytest's JUnit XML, or None if it is missing, unreadable or incomplete.

    A skipped test counts as not passed. A <testcase> without a name means the run was
    stopped inside a test (pytest.exit), so tests may be missing from the report.
    """
    try:
        root = ET.parse(report).getroot()
    except (OSError, ET.ParseError):
        return None
    tests = []
    for case in root.iter("testcase"):
        name = case.get("name")
        if not name:
            return None
        problem = next((c for c in case if c.tag in ("failure", "error", "skipped")), None)
        message = _message(problem)[:MAX_MESSAGE_CHARS]
        tests.append(CheckedTest(name, problem is None, message, _stdout(case)))
    return tuple(tests)


def _stdout(case: ET.Element) -> str:
    """What the test printed. A skipped test has two copies of it; they are the same."""
    outputs = case.findall("system-out")
    if not outputs:
        return ""
    return _tail(_CAPTURED_OUT_HEADER.sub("", outputs[-1].text or "").rstrip())


def _message(problem: ET.Element | None) -> str:
    """Why the test didn't pass, as the learner should read it; empty if it passed."""
    if problem is None:
        return ""
    message = problem.get("message") or problem.text or ""
    return _skip_message(message) if problem.tag == "skipped" else _clean_message(message)


def _clean_message(message: str) -> str:
    """The failure message without pytest's notes about its XML report and -v options.

    pytest cuts the message to whole lines of about 500 characters in all; "…" marks
    where it dropped lines. A cut first line already ends in "...".
    """
    message = _CUT_LINE_NOTE.sub("", _CUT_LINES_NOTE.sub("\n…", message))
    return "\n".join(
        _VERBOSE_ADVICE.sub("", line)
        for line in message.splitlines()
        if line.strip() != _VERBOSE_ADVICE_LINE
    )


def _skip_message(reason: str) -> str:
    """Say that the test was skipped. pytest writes "Skipped" for a skip with no reason."""
    if reason.startswith("Skipped"):
        return reason
    return f"Skipped: {reason}" if reason else "Skipped"


def _tail(output: str) -> str:
    if len(output) <= MAX_OUTPUT_CHARS:
        return output
    return "…(truncated)\n" + output[-MAX_OUTPUT_CHARS:]
