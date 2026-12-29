"""Looking up linked courses, repositories and videos, and generating RESOURCES.md. Pure."""

from collections.abc import Iterable, Mapping

from aep.content import Resource

# Section heading per resource type, in the order RESOURCES.md lists them.
_SECTIONS = (
    ("course", "Courses"),
    ("repo", "Repositories"),
    ("video", "Videos"),
    ("blog", "Blogs"),
    ("book", "Books"),
)
# Characters that would end a Markdown link target or a table cell.
_URL_ESCAPES = str.maketrans({" ": "%20", "(": "%28", ")": "%29", "|": "%7C"})


def find_resources(resources: Mapping[str, Resource], topic: str) -> list[Resource]:
    """Resources with this topic or id, or with it in the title; free ones first."""
    wanted = topic.strip().casefold()
    if not wanted:
        return []  # "" is in every title
    return _ordered(
        r
        for r in resources.values()
        if wanted in (t.casefold() for t in r.topics)
        or wanted == r.id.casefold()
        or wanted in r.title.casefold()
    )


def all_topics(resources: Mapping[str, Resource]) -> list[str]:
    return sorted({topic for r in resources.values() for topic in r.topics})


def render_resources_md(resources: Mapping[str, Resource]) -> str:
    """The whole of RESOURCES.md. The same resources always give the same text."""
    blocks = ["# Resources"]
    for kind, heading in _SECTIONS:
        rows = [_row(r) for r in _ordered(resources.values()) if r.type == kind]
        if rows:
            table = ["| Title | Cost | Topics | Note |", "| --- | --- | --- | --- |", *rows]
            blocks += [f"## {heading}", "\n".join(table)]
    return "\n\n".join(blocks) + "\n"


def _ordered(resources: Iterable[Resource]) -> list[Resource]:
    """Free before paid, then by title; the id settles equal titles."""
    return sorted(resources, key=lambda r: (r.cost != "free", r.title.casefold(), r.id))


def _row(r: Resource) -> str:
    title = _cell(r.title).replace("[", "\\[").replace("]", "\\]")
    link = f"[{title}]({r.url.translate(_URL_ESCAPES)})"
    topics = _cell(", ".join(r.topics))
    return f"| {link} | {r.cost} | {topics} | {_cell(r.note or '')} |"


def _cell(text: str) -> str:
    """One line, with pipes escaped so they don't split the cell."""
    return " ".join(text.split()).replace("|", "\\|")
