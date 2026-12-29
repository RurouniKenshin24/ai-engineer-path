"""The published repo holds no build notes: no planning wording and no private doc folders."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# Letters, not \b, bound the words that also turn up in identifiers: _ counts as a word
# character, so \b would miss them in a test or variable name.
MILESTONE = r"(?<![a-z])milestones?(?![a-z])"
RULING = r"(?<![a-z])rulings?(?![a-z])"
TASK = r"\btasks? \d+\b"
BUILD_SESSION = r"(?<![a-z])build[-_ ]sessions?(?![a-z])"
CHECKPOINT = r"(?<![a-z])owner[-_ ]checkpoints?(?![a-z])"
FIX_WAVE = r"(?<![a-z])fix[-_ ]waves?(?![a-z])"
SUPERPOWERS = r"superpowers"
M_NUMBER = r"\bM[1-9]\b"

PATTERNS = {
    pattern: re.compile(pattern, re.IGNORECASE)
    for pattern in (MILESTONE, RULING, TASK, BUILD_SESSION, CHECKPOINT, FIX_WAVE, SUPERPOWERS)
} | {M_NUMBER: re.compile(M_NUMBER)}  # case-sensitive: "m1" is ordinary text

ALLOWED = {
    # ignores the local .superpowers/ folder
    ".gitignore": {SUPERPOWERS},
    # asserts that the folder is git-ignored
    "tests/test_project.py": {SUPERPOWERS},
    # this file has to spell what it looks for
    "tests/test_public_repo.py": set(PATTERNS),
}

PRIVATE_DOC_DIRS = ("docs/superpowers/", "docs/how-it-works/", ".superpowers/")


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, encoding="utf-8"
    ).stdout


def tracked_files() -> list[str]:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    try:
        # An unpacked sdist may sit inside some other repository, which tracks none of it.
        if Path(git("rev-parse", "--show-toplevel").strip()).resolve() != ROOT:
            pytest.skip("not the root of a git work tree")
        return [rel for rel in git("ls-files", "-z").split("\0") if rel]
    except subprocess.CalledProcessError as error:
        pytest.skip(f"git cannot list the files: {error.stderr.strip()}")


def matches(rel: str) -> list[tuple[int, str]]:
    """(line number, pattern) for each hit in a tracked text file; none for a binary one."""
    path = ROOT / rel
    if not path.is_file():  # deleted in the work tree, or a submodule
        return []
    data = path.read_bytes()
    if b"\0" in data:
        return []
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return []
    return [
        (number, pattern)
        for number, line in enumerate(text.splitlines(), start=1)
        for pattern, regex in PATTERNS.items()
        if regex.search(line)
    ]


def test_no_build_process_words():
    found = [
        f"{rel}:{number}: {pattern}"
        for rel in tracked_files()
        for number, pattern in matches(rel)
        if pattern not in ALLOWED.get(rel, set())
    ]
    assert not found, (
        "build-process wording in tracked files (reword it, or for a real use add the path and "
        "pattern to ALLOWED with a comment):\n" + "\n".join(found)
    )


def test_no_private_doc_paths_tracked():
    found = [rel for rel in tracked_files() if rel.startswith(PRIVATE_DOC_DIRS)]
    assert not found, "private docs are tracked:\n" + "\n".join(found)


def test_allowed_entries_are_needed():
    tracked = set(tracked_files())
    stale = [
        f"{rel}: {pattern}"
        for rel, allowed in ALLOWED.items()
        for pattern in sorted(allowed - {p for _, p in matches(rel) if rel in tracked})
    ]
    assert not stale, "ALLOWED entries that nothing needs:\n" + "\n".join(stale)


@pytest.mark.parametrize(
    ("pattern", "line"),
    [
        (MILESTONE, "def test_milestone_one_loads():"),
        (MILESTONE, "Both Milestones shipped"),
        (RULING, "see Rulings AB, CD"),
        (TASK, "added in Tasks 34"),
        (BUILD_SESSION, "from the Build Session"),
        (CHECKPOINT, "wait for the owner checkpoint"),
        (FIX_WAVE, "the second fix wave"),
        (SUPERPOWERS, "docs/Superpowers/plan.md"),
        (M_NUMBER, "deferred to M5."),
        (BUILD_SESSION, "the build-session prompt"),
        (BUILD_SESSION, "two build sessions"),
        (BUILD_SESSION, "def test_build_session_notes():"),
        (CHECKPOINT, "both Owner Checkpoints"),
        (CHECKPOINT, "the owner-checkpoint list"),
        (FIX_WAVE, "both fix waves"),
        (FIX_WAVE, "the fix-wave commit"),
    ],
)
def test_pattern_catches(pattern, line):
    assert PATTERNS[pattern].search(line)


@pytest.mark.parametrize(
    "line",
    ["M10", "overruling", "m1", "XM1", "rebuild sessions", "prefix waves"],
)
def test_patterns_leave_ordinary_text(line):
    assert not [pattern for pattern, regex in PATTERNS.items() if regex.search(line)]


@pytest.mark.parametrize(
    "rel",
    ["docs/superpowers/plan.md", "docs/how-it-works/note.md", ".superpowers/notes/note.md"],
)
def test_private_paths_are_caught(rel):
    assert rel.startswith(PRIVATE_DOC_DIRS)


def test_a_failure_says_what_to_do(monkeypatch):
    monkeypatch.setitem(globals(), "tracked_files", lambda: ["some.md"])
    monkeypatch.setitem(globals(), "matches", lambda rel: [(3, TASK)])
    with pytest.raises(AssertionError, match="reword it, or for a real use add"):
        test_no_build_process_words()
