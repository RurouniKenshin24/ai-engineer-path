import subprocess
from pathlib import Path

from typer.testing import CliRunner

from aep.cli import app

ROOT = Path(__file__).resolve().parents[1]


def is_ignored(rel: str) -> bool:
    return subprocess.run(["git", "check-ignore", "-q", rel], cwd=ROOT, check=False).returncode == 0


def test_sensitive_paths_are_gitignored():
    for rel in [
        ".env",
        ".env.local",
        "workspace/py-01-group-by-status/solution.py",
        "prep/acme-backend-2027-01-05/01-gap-analysis.md",
        ".superpowers/brainstorm/x.html",
    ]:
        assert is_ignored(rel), rel


def test_source_and_examples_are_not_ignored():
    for rel in [".env.example", "src/aep/prep/__init__.py", "content/exercises/python/x/meta.yaml"]:
        assert not is_ignored(rel), rel


def test_env_example_has_names_only():
    """Only keys are read from .env; the AEP_ settings appear in comments, as environment
    variables."""
    lines = (ROOT / ".env.example").read_text().splitlines()
    for line in lines:
        if line.strip() and not line.startswith("#"):
            name, _, value = line.partition("=")
            assert name.endswith("_API_KEY") and value == ""
    for name in ("AEP_PROVIDER", "AEP_MODEL", "AEP_BASE_URL"):
        assert f"# export {name}=" in lines


def test_version_option():
    result = CliRunner().invoke(app, ["--version"])
    assert result.exit_code == 0 and "practice 0.1.0" in result.output


def test_no_litellm_in_lockfile():
    assert 'name = "litellm"' not in (ROOT / "uv.lock").read_text()
