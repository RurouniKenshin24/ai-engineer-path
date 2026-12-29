import logging
import os
import shutil
import sys
from pathlib import Path

import keyring
import keyring.core
import pypdf
import pytest
import yaml
from fakes import FakeProvider, FakeUI, MemoryKeyring

from aep.ai import redact
from aep.app import AppContext
from aep.config import AppConfig
from aep.content import load_content, visible_content
from aep.progress import Progress

pytest_plugins = ("pytester",)

FIXTURE_CONTENT = Path(__file__).parent / "fixtures" / "content"
# A content root of its own, with a course topic, so the root above keeps its counts.
COURSE_CONTENT = Path(__file__).parent / "fixtures" / "course" / "content"
# Two courses: alpha, and beta, a draft with a lessons group and a problems group.
TWO_COURSES = Path(__file__).parent / "fixtures" / "two_courses" / "content"


def _is_live(request: pytest.FixtureRequest) -> bool:
    """Marked live: a real provider call, which needs a real key."""
    return request.node.get_closest_marker("live") is not None


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch, request):
    """Keep tests away from the user's real data, config, prep documents and API keys.

    The repo's .env becomes tmp_path/.env, which exists only if a test writes it. Child
    processes get keyring's null backend, so they can't reach the real keychain either.

    A test marked live keeps the real keychain backend, *_API_KEY variables and .env, so it
    can find the user's key; its data, config and workspace stay in tmp_path.
    """
    monkeypatch.setenv("AEP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AEP_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("AEP_WORKSPACE_DIR", str(tmp_path / "workspace"))
    monkeypatch.setenv("AEP_PREP_DIR", str(tmp_path / "prep"))  # never the repo's prep/
    names = ("AEP_HOME", "AEP_CONTENT_DIR", "AEP_PROVIDER", "AEP_MODEL", "AEP_BASE_URL")
    for name in (*names, "AEP_SHOW_DRAFTS"):
        monkeypatch.delenv(name, raising=False)
    if _is_live(request):
        return
    for name in list(os.environ):
        if name.endswith("_API_KEY"):
            monkeypatch.delenv(name)
    monkeypatch.setattr("aep.ai.keys.dotenv_path", lambda: tmp_path / ".env")
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")


@pytest.fixture(autouse=True)
def memory_keyring(request):
    """An in-memory keychain in place of the user's real one, for every test but a live one
    (None there)."""
    if _is_live(request):
        yield None
        return
    # Read the attribute, not get_keyring(), which would load the real backend.
    previous = keyring.core._keyring_backend
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    yield backend
    keyring.core._keyring_backend = previous  # set_keyring() refuses None


@pytest.fixture(autouse=True)
def forget_registered_secrets(monkeypatch):
    """Secrets registered in a test (find_key registers every key it finds) stay in it."""
    monkeypatch.setattr(redact, "_secrets", redact._secrets)


@pytest.fixture(autouse=True)
def restore_global_output():
    """Undo install_global_redaction(), which practice's main() runs, after each test.

    Not with monkeypatch: a test that sets sys.stdout after capsys started would have it
    put back to capsys's stream, closed by then.
    """
    root = logging.getLogger()
    saved = sys.stdout, sys.stderr, sys.excepthook, logging.getLogRecordFactory()
    filters = list(root.filters)
    yield
    sys.stdout, sys.stderr, sys.excepthook = saved[:3]
    logging.setLogRecordFactory(saved[3])
    root.filters[:] = filters


@pytest.fixture
def sample_pdf(tmp_path):
    """A one-page PDF that says "Hello PDF" in Helvetica."""
    content = b"BT /F1 24 Tf 20 100 Td (Hello PDF) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R"
            b" /Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    data = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    data += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    data += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    data += b"startxref\n%d\n%%%%EOF\n" % xref
    path = tmp_path / "sample.pdf"
    path.write_bytes(data)
    return path


@pytest.fixture
def blank_pdf(tmp_path):
    """A one-page PDF with no text."""
    writer = pypdf.PdfWriter()
    writer.add_blank_page(200, 200)
    path = tmp_path / "blank.pdf"
    writer.write(path)
    return path


@pytest.fixture
def sample_png(tmp_path):
    """A 1x1 PNG."""
    path = tmp_path / "sample.png"
    path.write_bytes(
        bytes.fromhex(
            "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
            "1f15c4890000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
        )
    )
    return path


def _copy_content(source, root, monkeypatch):
    shutil.copytree(source, root, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setenv("AEP_CONTENT_DIR", str(root))
    return root


@pytest.fixture
def fixture_content(tmp_path, monkeypatch):
    """A writable copy of the fixture content, set as the app's content folder."""
    return _copy_content(FIXTURE_CONTENT, tmp_path / "content", monkeypatch)


@pytest.fixture
def course_content(tmp_path, monkeypatch):
    """A writable copy of the content with a course topic, set as the app's content folder."""
    return _copy_content(COURSE_CONTENT, tmp_path / "course-content", monkeypatch)


@pytest.fixture
def two_courses(tmp_path, monkeypatch):
    """A writable copy of the content with two courses, set as the app's content folder."""
    return _copy_content(TWO_COURSES, tmp_path / "two-courses", monkeypatch)


@pytest.fixture
def both_courses(two_courses, tmp_path):
    """ctx over two courses, the draft one shown."""
    with Progress(tmp_path / "two-courses.db") as progress:
        yield AppContext(
            content=visible_content(load_content(two_courses), show_drafts=True),
            progress=progress,
            ui=FakeUI(),
            workspace_root=tmp_path / "workspace",
        )


@pytest.fixture
def fixture_exercise(fixture_content):
    return load_content(fixture_content).exercises["py-99-demo"]


@pytest.fixture
def ctx(fixture_content, tmp_path):
    """An app context over the fixture content, answering through a FakeUI."""
    with Progress(tmp_path / "progress.db") as progress:
        yield AppContext(
            content=load_content(fixture_content),
            progress=progress,
            ui=FakeUI(),
            workspace_root=tmp_path / "workspace",
        )


@pytest.fixture
def course_ctx(course_content, tmp_path):
    """ctx over the content with a course topic."""
    with Progress(tmp_path / "course-progress.db") as progress:
        yield AppContext(
            content=load_content(course_content),
            progress=progress,
            ui=FakeUI(),
            workspace_root=tmp_path / "workspace",
        )


@pytest.fixture
def two_topics(course_ctx, course_content):
    """course_ctx with a second topic, t02-second-topic: a copy of the first, three pages."""
    course = course_content / "courses/demo"
    second = course / "02-second-topic"
    shutil.copytree(course / "01-demo-topic", second)
    meta = yaml.safe_load((second / "topic.yaml").read_text(encoding="utf-8"))
    meta.update(id="t02-second-topic", order=2, title="Second topic")
    meta["project"].update(title="Sort a reading list", stretch=[])
    (second / "topic.yaml").write_text(yaml.safe_dump(meta, sort_keys=False), encoding="utf-8")
    course_meta = yaml.safe_load((course / "course.yaml").read_text(encoding="utf-8"))
    course_meta["groups"][-1]["last"] = 2  # so the course's group holds the new topic
    (course / "course.yaml").write_text(
        yaml.safe_dump(course_meta, sort_keys=False), encoding="utf-8"
    )
    (second / "01-what-it-is.md").write_text(
        "# Sorting\n\nPut things in order.\n", encoding="utf-8"
    )
    course_ctx.content = load_content(course_content)
    return course_ctx


@pytest.fixture
def two_quizzed_topics(two_topics, course_content):
    """two_topics, with three course questions of the second topic's own (ai-r911 to ai-r913,
    easy to hard), each answered "yes"."""
    path = course_content / "recall/ai-engineering.yaml"
    bank = yaml.safe_load(path.read_text(encoding="utf-8"))
    for number, level in ((911, "easy"), (912, "medium"), (913, "hard")):
        bank["questions"].append(
            {
                "id": f"ai-r{number}",
                "track": "ai-engineering",
                "level": level,
                "type": "short",
                "topic": "t02-second-topic",
                "course": True,
                "question": f"Is question {number} about sorting?",
                "answer": "yes",
                "explanation": "Every question here is.",
            }
        )
    path.write_text(yaml.safe_dump(bank, sort_keys=False), encoding="utf-8")
    two_topics.content = load_content(course_content)
    return two_topics


@pytest.fixture
def make_ai_ctx(ctx):
    """Builds ctx with AI set up: a FakeProvider that answers with `replies`, also kept as
    ctx.fake, and a FakeUI with `confirms` queued (by default one yes, for consent)."""

    def make(replies, *, confirms=(True,), **ui_queues):
        fake = FakeProvider(list(replies))
        ctx.config = AppConfig("fake", "fake-1")
        ctx.provider_factory = lambda cfg: fake
        ctx.ui = FakeUI(confirms=confirms, **ui_queues)
        ctx.fake = fake
        return ctx

    return make


@pytest.fixture
def cli_env(fixture_content, tmp_path, monkeypatch):
    """Run the CLI over the fixture content, with the workspace in tmp_path."""
    workspace = tmp_path / "workspace"
    monkeypatch.setenv("AEP_WORKSPACE_DIR", str(workspace))
    return workspace
