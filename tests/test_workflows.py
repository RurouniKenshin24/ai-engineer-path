"""The manual evals workflow: what a dispatch spends follows from its inputs."""

import itertools
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "evals.yml"
INPUT = re.compile(r"\$\{\{ inputs\.(\w+) \}\}")


def test_evals_workflow_web_is_off_by_default(tmp_path: Path) -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    # PyYAML follows YAML 1.1, where the bare key `on` is the boolean True.
    triggers = workflow.get("on", workflow.get(True))
    web = triggers["workflow_dispatch"]["inputs"]["web"]
    assert web["type"] == "boolean"
    assert web["default"] is False

    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash is not installed")
    [step] = [s for s in workflow["jobs"]["evals"]["steps"] if "evals.run" in s.get("run", "")]
    # A stub uv, first on PATH, prints its arguments: nothing is run or spent.
    stub = tmp_path / "uv"
    stub.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n', encoding="utf-8")
    stub.chmod(0o755)

    for suite, smoke, searches in itertools.product(
        ("tutor", "prep"), ("true", "false"), ("true", "false")
    ):
        inputs = {"suite": suite, "smoke": smoke, "web": searches}
        env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
        for name, value in step["env"].items():
            if match := INPUT.fullmatch(value):
                env[name] = inputs[match[1]]
        done = subprocess.run(
            [bash, "-e", "-c", step["run"]],
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        args = done.stdout.splitlines()

        no_web = suite == "prep" and smoke == "false" and searches == "false"
        assert ("--no-web" in args) is no_web, inputs
        assert ("--smoke" in args) is (smoke == "true"), inputs
        assert args[args.index("--suite") + 1] == suite, inputs
        assert "--yes" in args, inputs
