import pytest
from typer.testing import CliRunner

from aep.cli import app
from aep.content import Resource
from aep.resources import all_topics, find_resources, render_resources_md


def resource(id, title, *, type="course", cost="free", topics=("python",), note=None, url=None):
    return Resource(
        id=id,
        title=title,
        url=url or f"https://example.com/{id}",
        type=type,
        cost=cost,
        topics=list(topics),
        note=note,
    )


def bank(*items):
    return {item.id: item for item in items}


SAMPLE = bank(
    resource("zeta", "Zeta course"),
    resource("paid-one", "Alpha deep dive", cost="paid", topics=["python", "rag"]),
    resource("beta", "Beta guide", topics=["algorithms"]),
    resource("evals", "Judging models", type="blog", topics=["evals"], note="Short read"),
)


def titles(found):
    return [r.title for r in found]


def run(*args):
    return CliRunner().invoke(app, list(args))


def test_find_resources_by_topic_id_and_title():
    assert titles(find_resources(SAMPLE, "python")) == ["Zeta course", "Alpha deep dive"]
    assert titles(find_resources(SAMPLE, "beta")) == ["Beta guide"]
    assert titles(find_resources(SAMPLE, "paid-one")) == ["Alpha deep dive"]
    assert titles(find_resources(SAMPLE, "JUDGING")) == ["Judging models"]
    assert titles(find_resources(SAMPLE, "RAG")) == ["Alpha deep dive"]
    assert find_resources(SAMPLE, "cobol") == []
    assert find_resources(SAMPLE, "  ") == []


def test_all_topics_are_sorted_and_unique():
    assert all_topics(SAMPLE) == ["algorithms", "evals", "python", "rag"]


def test_render_resources_md_marks_paid():
    text = render_resources_md(SAMPLE)

    assert text == (
        "# Resources\n"
        "\n"
        "## Courses\n"
        "\n"
        "| Title | Cost | Topics | Note |\n"
        "| --- | --- | --- | --- |\n"
        "| [Beta guide](https://example.com/beta) | free | algorithms |  |\n"
        "| [Zeta course](https://example.com/zeta) | free | python |  |\n"
        "| [Alpha deep dive](https://example.com/paid-one) | paid | python, rag |  |\n"
        "\n"
        "## Blogs\n"
        "\n"
        "| Title | Cost | Topics | Note |\n"
        "| --- | --- | --- | --- |\n"
        "| [Judging models](https://example.com/evals) | free | evals | Short read |\n"
    )
    assert render_resources_md(dict(reversed(SAMPLE.items()))) == text


def test_render_resources_md_orders_sections_and_escapes_cells():
    types = ("book", "blog", "video", "repo", "course")
    text = render_resources_md(bank(*(resource(t, t, type=t) for t in types)))
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == ["## Courses", "## Repositories", "## Videos", "## Blogs", "## Books"]

    odd = resource("odd", "A | [B]", note="one|two\nthree", url="https://example.com/a_(b)|c")
    row = render_resources_md(bank(odd)).splitlines()[-1]
    assert row == (
        r"| [A \| \[B\]](https://example.com/a_%28b%29%7Cc) | free | python | one\|two three |"
    )


def test_cli_learn_lists_matches(cli_env):
    r = run("learn", "python")

    assert r.exit_code == 0, r.output
    assert "The Python Tutorial" in r.output
    assert "https://docs.python.org/3/tutorial/" in r.output


def test_cli_learn_unknown_topic_lists_topics(cli_env):
    r = run("learn", "cobol")

    assert r.exit_code == 0, r.output
    assert "No resources match 'cobol'." in r.output
    assert "Topics: algorithms, python" in r.output


@pytest.fixture
def home(tmp_path, monkeypatch, fixture_content):
    """A scratch repo root, so tests never write the real RESOURCES.md."""
    root = tmp_path / "home"
    root.mkdir()
    monkeypatch.setenv("AEP_HOME", str(root))
    return root


def test_cli_dev_resources_writes_then_checks(home):
    missing = run("dev", "resources", "--check")
    assert missing.exit_code == 1 and "practice dev resources" in missing.output
    assert not (home / "RESOURCES.md").exists()

    assert run("dev", "resources").exit_code == 0
    written = (home / "RESOURCES.md").read_text(encoding="utf-8")
    assert written.startswith("# Resources\n") and "The Python Tutorial" in written
    assert run("dev", "resources", "--check").exit_code == 0

    (home / "RESOURCES.md").write_text(written + "edited\n", encoding="utf-8")
    stale = run("dev", "resources", "--check")
    assert stale.exit_code == 1 and "out of date" in stale.output


def test_cli_dev_resources_needs_the_resources_file(home, fixture_content):
    (fixture_content / "resources.yaml").unlink()

    r = run("dev", "resources")

    assert r.exit_code == 1 and "resources.yaml" in r.output
    assert not (home / "RESOURCES.md").exists()
