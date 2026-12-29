"""Where the app reads and writes. Nothing here creates a directory; writers do that."""

import os
from pathlib import Path

import platformdirs

_APP_NAME = "ai-engineer-path"


def _from_env(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value) if value else None


def repo_root() -> Path:
    return _from_env("AEP_HOME") or Path(__file__).resolve().parents[2]


def content_dir() -> Path:
    return _from_env("AEP_CONTENT_DIR") or repo_root() / "content"


def workspace_dir() -> Path:
    return _from_env("AEP_WORKSPACE_DIR") or repo_root() / "workspace"


def prep_output_dir() -> Path:
    return _from_env("AEP_PREP_DIR") or repo_root() / "prep"


def data_dir() -> Path:
    return _from_env("AEP_DATA_DIR") or platformdirs.user_data_path(_APP_NAME)


def config_dir() -> Path:
    return _from_env("AEP_CONFIG_DIR") or platformdirs.user_config_path(_APP_NAME)
