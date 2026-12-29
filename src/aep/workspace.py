"""The learner's copies of exercises: workspace/<id>/solution.py and PROMPT.md."""

from contextlib import suppress
from pathlib import Path

from aep.content import Exercise


def solution_path(ws_root: Path, exercise_id: str) -> Path:
    return ws_root / exercise_id / "solution.py"


def prepare_workspace(ex: Exercise, ws_root: Path) -> Path:
    """Create the solution from the starter if missing, refresh PROMPT.md, return the solution."""
    solution = solution_path(ws_root, ex.id)
    solution.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive mode: the learner's code can never be overwritten.
    with suppress(FileExistsError), solution.open("xb") as file:
        file.write(ex.starter_path.read_bytes())
    (solution.parent / "PROMPT.md").write_bytes(ex.prompt_path.read_bytes())
    return solution


def is_modified(ex: Exercise, ws_root: Path) -> bool:
    """Whether the solution differs from the starter by more than line endings and spacing."""
    solution = solution_path(ws_root, ex.id)
    if not solution.is_file():
        return False
    return _normalised(solution) != _normalised(ex.starter_path)


def _normalised(path: Path) -> list[str]:
    # read_text already turns every line ending into "\n". A file that is not UTF-8
    # must not crash the comparison.
    text = path.read_text(encoding="utf-8", errors="replace")
    return [line.rstrip() for line in text.split("\n")]
