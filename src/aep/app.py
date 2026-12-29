"""Everything a service needs, built once per command or shell session."""

import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from aep.ai.base import Provider
from aep.config import AppConfig, load_config
from aep.content import ContentBundle, load_content, visible_content
from aep.errors import NotFoundError
from aep.paths import content_dir, data_dir, workspace_dir
from aep.progress import Progress
from aep.ui import UI


@dataclass
class AppContext:
    content: ContentBundle
    progress: Progress  # the caller closes it
    ui: UI
    workspace_root: Path
    config: AppConfig | None = None  # None when no provider is set: AI isn't set up
    # Builds the AI provider in place of ai.factory.get_provider; tests inject a FakeProvider.
    provider_factory: Callable[[AppConfig | None], Provider] | None = None
    session_started: datetime | None = None
    session_minutes: int | None = None  # the session's length, set with session_started
    # For the shell's save watcher: the exercise last opened or checked there, and the
    # lock that keeps a save's check and a typed /check from running into each other.
    watch_id: str | None = None
    check_lock: threading.Lock = field(default_factory=threading.Lock)
    # True in the shell, whose reports name its slash commands (/prep) in place of the CLI's.
    shell: bool = False
    # The course page last shown: (topic id, page index from 0).
    course_position: tuple[str, int] | None = None


def load_app_content(root: Path) -> ContentBundle:
    """The content under root as the app shows it: a draft course is left out unless
    AEP_SHOW_DRAFTS is 1. The dev commands, which check all of it, use load_content."""
    return visible_content(load_content(root), show_drafts=os.environ.get("AEP_SHOW_DRAFTS") == "1")


def build_context(ui: UI, *, read_config: bool = True) -> AppContext:
    """Load the content and the AI config, then open the progress store; the caller closes
    ctx.progress. A bad config raises AEPError, before anything opens. `practice setup`,
    which replaces the config, passes read_config=False to start with none."""
    root = content_dir()
    if not root.is_dir():
        # Without this, an empty bundle would look like every exercise was solved.
        raise NotFoundError(
            f"Content folder not found: {root}",
            hint="Run practice from a clone of the repository, or set AEP_CONTENT_DIR.",
        )
    # Both before the store, so an error in either leaves nothing open.
    content = load_app_content(root)
    config = load_config() if read_config else None
    return AppContext(
        content=content,
        progress=Progress(data_dir() / "progress.db"),
        ui=ui,
        workspace_root=workspace_dir(),
        config=config,
    )
