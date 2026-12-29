"""The six prep documents, as Markdown, and the private folder they are written to.

01 and 02 are laid out here from structured data; 03, 04 and 05 are the model's Markdown
under fixed headings, and so is sources.md's research summary. Everything written that came
from the model or the inputs is cleaned first (clean): a Markdown viewer
must not load a remote image, or read HTML, that an injected job page or search result built,
perhaps with resume data in its address, and a link is kept only to a host this run already
involves (link_hosts). The model's headings are moved down below the document's title where
they would stand beside it (_demoted), so each document has one H1.
"""

import html
import os
import re
import unicodedata
from collections.abc import Iterator, Sequence
from contextlib import suppress
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from aep.ai.redact import redact, strip_controls
from aep.content import ContentBundle
from aep.errors import AEPError
from aep.paths import prep_output_dir
from aep.prep.generate import NOT_ASSESSED, GapAnalysis, Match, StudyItem, recall_tracks
from aep.prep.models import JobInfo, Profile
from aep.prep.research import Research

FILE_NAMES = (
    "01-gap-analysis.md",
    "02-study-plan.md",
    "03-likely-questions.md",
    "04-story-drafts.md",
    "05-resume-suggestions.md",
    "sources.md",
)
DRAFT_MARK = "(draft — verify)"
_CITES = "[E1] and so on point to the evidence listed at the end of 01-gap-analysis.md."
# The fixed paragraph under each heading that has one. The rules in 04's and 05's are what
# the model was asked to keep, which no code checks, so they ask the learner to check.
GAP_INTRO = (
    "How your resume meets each requirement of the job post. Must and Nice are the "
    "qualifications it asks for; Duty is what it says the role involves. The evidence quotes "
    "your resume; the kinds, statuses and notes are the model's reading, so check them."
)
_KINDS = {"must": "Must", "nice": "Nice", "duty": "Duty"}  # 01's Kind column
STORIES_INTRO = (
    "The model was asked to draft these stories only from your resume's evidence, adding "
    f"nothing. Check each line against your resume before you use it. {_CITES}"
)
SUGGESTIONS_INTRO = (
    "The model was asked to suggest rewording and emphasis only, never new experience. "
    f"Check each suggestion against your resume before you use it. {_CITES}"
)
INTROS = {
    "01-gap-analysis.md": GAP_INTRO,
    "04-story-drafts.md": STORIES_INTRO,
    "05-resume-suggestions.md": SUGGESTIONS_INTRO,
}
_SLUG_CHARS = 40
_NOTHING_CAME_BACK = "_Nothing came back for this part. Run prep again, or try another model._"
_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")  # ![alt](address "title")
_BACKTICKS = re.compile(r"`+")
# A line that may hold a code fence, inside any list items and block quotes.
_FENCE_LIKE = re.compile(r"(?:[ \t>]|(?:[-*+]|\d{1,9}[.)])(?=[ \t]))*(`{3,}|~{3,})(.*)")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
_ATX_HEADING = re.compile(r"( {0,3}(?:> ?)*)(#{1,6})(?=[ \t]|$)")
_CLOSING_HASHES = re.compile(r"[ \t]+#+[ \t]*$")
_SETEXT_UNDERLINE = re.compile(r" {0,3}(?:=+|-+)[ \t]*$")
# A line that starts something other than a paragraph, so an underline after it isn't a heading's.
_NOT_PARAGRAPH = re.compile(r" {4}|\t| {0,3}(?:[-*+>#|]|\d+[.)])(?:[ \t]|$)")
# Links (_links). Brackets, parentheses, quotes and backticks end a bare URL, so one never runs
# into the Markdown around it; what is cut off is left as plain text. A browser reads
# "https:/host" and "https:\\host" as "https://host".
_URL_CHARS = r"[^\s<>\[\]()\"'`]"
_SCHEME = re.compile(r"(?i)(https?|ftp):[/\\]+")
_NEXT_LINE = r"(?:\n(?:[ \t]*>)*[ \t]*)?"  # a destination may start on the next line, quoted too
# A bare URL, with in "lead" the "](" or "]:" before it when it stands as a link's destination.
# "www." with nothing a URL holds after it is one too: GitHub's viewer links it, to the next
# ASCII space ("www.\u00a0@evil.example/"). So is a scheme alone, which GitHub's doesn't link.
_BARE_URL = re.compile(
    rf"(?P<lead>\][(:][ \t]*{_NEXT_LINE}<?)?"
    rf"(?P<url>(?i:(?:https?|ftp):[/\\]+|www\.){_URL_CHARS}*)"
)
# A host and a path written without a scheme, as resumes give profiles: "github.com/rosa".
_SCHEMELESS = re.compile(r"(?i)(?<![\w@./-])(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}(?=/)")
# What ends a sentence rather than a URL, and a backslash, which escapes what comes after it:
# both stay as written after a replaced URL.
_TRAILING = ".,:;!?*_~\\"
_ESCAPED = r"(?:[^\[\]\\]|\\.)"
# An inline link or what is left of an image: [text](destination "title"), its text holding
# one level of brackets and its destination one level of parentheses.
_LINK = re.compile(
    rf"(?<!\\)\[(?P<text>(?:{_ESCAPED}|\[{_ESCAPED}*\])*)\]"
    rf"\([ \t]*{_NEXT_LINE}(?P<dest><[^<>\n]*>|(?:[^\s()\\]|\\.|\((?:[^\s()\\]|\\.)*\))*)"
    r"(?:\s+(?:\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|\((?:[^()\\]|\\.)*\)))?[ \t]*\)"
)
# What a link the pattern above missed would still need: "](" and its destination, read as
# far as any viewer could read it: to the next ASCII space, tab, line break or ")" (a "(" in
# it is never allowed, so no viewer reads past that ")"). The destination is looked at, not
# consumed, so it can't hide a later "](" from the search (nor, in _DEFINITION, a later
# "]:"). Only its first _DEST_CHARS are looked at, so text full of "](" takes time in
# proportion to its length; "more" holds a character after them, and a destination with more
# is never allowed.
_DEST_CHARS = 2048
_LINK_TARGET = re.compile(
    rf"\]\((?=[ \t]*{_NEXT_LINE}"
    rf"(?P<dest><[^<>\n]{{0,{_DEST_CHARS}}}>|[^ \t\n)]{{0,{_DEST_CHARS}}})(?P<more>[^ \t\n)]?))"
)
# What a link reference definition, "[label]: destination", needs, wherever it stands (in a
# block quote, a list item, after a title over two lines): "]:" and a destination, perhaps on
# the next line, to the next ASCII space, tab or line break. Escaped backslashes ("\\" each)
# may stand before the "]"; one more backslash would escape the "]", which then ends no label.
_DEFINITION = re.compile(
    rf"(?<!\\)(?P<pairs>(?:\\\\)*)\]:(?=[ \t]*{_NEXT_LINE}"
    rf"(?P<dest><[^<>\n]{{0,{_DEST_CHARS}}}>|[^ \t\n]{{1,{_DEST_CHARS}}})(?P<more>[^ \t\n]?))"
)
# What viewers read differently in an address, so a kept one holds none of it, as written or
# as Markdown decodes it: "@" (a user name before the host), parentheses, quotes, brackets,
# "<", ">", backticks and backslashes, any space or control character, and any character
# beyond ASCII but a letter or digit (Unicode spaces, invisible characters, look-alike
# punctuation).
_UNSAFE = re.compile(r"[\x00-\x20\x7f@()'\"\\<>\[\]`]|[^\x00-\x7f\w]")
# A bare URL's run: what a viewer that links bare URLs (GitHub's) may take as the URL, to the
# next ASCII space, tab or line break. ("<" ends it there too, but here "<" becomes "&lt;".)
_RUN = re.compile(rf"[^ \t\n]{{0,{_DEST_CHARS}}}")
_CLOSING = ".,:;!?*_~)]'\"\\"  # punctuation at the end of a run, which can't change its host
# A URL whose host ends at a "/", "?" or "#" written in it, so nothing after can change it.
_HOST_ENDS = re.compile(r"(?i)(?:(?:https?|ftp):/+|www\.)[\w.-]+(?::[0-9]*)?[/?#]")
# Where a viewer may start a URL of its own inside one it didn't link: at any scheme or "www."
# (GitHub's needs no ASCII letter before a scheme, other viewers need nothing).
_INNER_URL = re.compile(r"(?i)(?:https?|ftp):[/\\]|www\.")
# A destination that leaves the document: a scheme, two slashes or backslashes ("//host",
# "\\host"), or an entity or escape that Markdown decodes into one ("&#47;&#47;", "\/\/").
_EXTERNAL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|[/\\]{2}|.*[&\\]", re.DOTALL)
# A host shown in place of a URL: letters, digits, dots and hyphens, so it can't form Markdown.
_SHOWN_HOST = re.compile(r"[^\W_](?:[\w.-]*[^\W_])?")
_NO_HOST = "a web address"  # shown for a URL whose host can't be shown
# What Markdown decodes in a link's address: an entity ("&sol;", "&#47;", "&#x2F;", each with its
# ";") or a backslash before ASCII punctuation.
_DECODED = re.compile(
    r"&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});|\\[!-/:-@\[-`{-~]"
)
_PASSES = 10  # of clean's loop; real text settles in two or three


def output_dir(job: JobInfo, today: date) -> Path:
    """The folder for this job's documents, under prep_output_dir(), numbered -2, -3 … when
    the name is taken. Nothing is created."""
    name = f"{_slug(job.company, 'company')}-{_slug(job.role, 'role')}-{today.isoformat()}"
    folder, number = prep_output_dir() / name, 1
    while folder.exists():
        number += 1
        folder = prep_output_dir() / f"{name}-{number}"
    return folder


def render_documents(
    *,
    profile: Profile,
    job: JobInfo,
    research: Research,
    gaps: GapAnalysis,
    study: Sequence[StudyItem],
    questions_md: str,
    stories_md: str,
    resume_md: str,
    content: ContentBundle,
    source_hosts: frozenset[str] = frozenset(),
) -> dict[str, str]:
    """Each document's text, by file name, in FILE_NAMES's order.

    A link is kept only to a host in source_hosts (the job page's and those of the URLs in
    the resume and the job post: PrepResult.source_hosts), research's sources or the app's
    resources; see clean.
    """
    hosts = (
        source_hosts
        | link_hosts(*(citation.url for citation in research.citations))
        | link_hosts(*(resource.url for resource in content.resources.values()))
    )
    title = _title(job, hosts)
    texts = [
        _gap_analysis(profile, job, gaps, hosts),
        _study_plan(title, study, content, hosts),
        _draft(f"Likely questions: {title}", "", questions_md, hosts),
        _mark_draft_headings(_draft(f"Story drafts: {title}", STORIES_INTRO, stories_md, hosts)),
        _draft(f"Resume suggestions: {title}", SUGGESTIONS_INTRO, resume_md, hosts),
        _sources(job, research, hosts),
    ]
    return dict(zip(FILE_NAMES, texts, strict=True))


def write_documents(
    out_dir: Path,
    *,
    profile: Profile,
    job: JobInfo,
    research: Research,
    gaps: GapAnalysis,
    study: Sequence[StudyItem],
    questions_md: str,
    stories_md: str,
    resume_md: str,
    content: ContentBundle,
    source_hosts: frozenset[str] = frozenset(),
) -> list[Path]:
    """Write the six documents into out_dir, a new folder, and return their paths.

    The folder (and prep/, if it is made here) is readable by its owner only, and so is each
    file: they hold personal data. Every text is rendered before anything is written, and a
    write that fails part way removes what it wrote, so a folder is whole or absent.
    """
    texts = render_documents(
        profile=profile,
        job=job,
        research=research,
        gaps=gaps,
        study=study,
        questions_md=questions_md,
        stories_md=stories_md,
        resume_md=resume_md,
        content=content,
        source_hosts=source_hosts,
    )
    try:
        out_dir.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        out_dir.mkdir(mode=0o700)
    except OSError as error:
        raise _not_written(error, out_dir) from None
    paths = [out_dir / name for name in texts]
    try:
        for path, text in zip(paths, texts.values(), strict=True):
            _write_private(path, text)
    except BaseException as error:  # Ctrl+C too: never leave half a folder
        for path in paths:
            with suppress(OSError):
                path.unlink(missing_ok=True)
        with suppress(OSError):
            out_dir.rmdir()
        if isinstance(error, OSError):
            raise _not_written(error, out_dir) from None
        raise
    return paths


def clean(text: str, *, hosts: frozenset[str]) -> str:
    """Text from the model or the inputs, safe to write into Markdown: no control characters,
    keys redacted, each image replaced by its alt text (and any "![" left escaped, so a
    reference-style image stays text), a link kept only to one of these hosts (_links), and
    "<" escaped, so no HTML.

    Code stays as it is: in a code span or a fenced code block nothing renders as HTML or as a
    link. Only code this can find for certain counts (see _code); where it can't tell, the "<" is
    escaped and the links are checked.

    Rewriting a link can move where code is (a dropped link can leave a fence behind) or
    build an image ("!" before what was a URL), so the passes repeat until a whole pass
    changes nothing, and "<" is escaped against where code is in that final text. Text that
    doesn't settle is cleaned as if none of it were code.
    """
    text = redact(strip_controls(text))
    for _ in range(_PASSES):
        imageless = _without_images(text)
        if imageless != text:
            text = imageless
            continue
        linked = _outside_code(text, lambda plain: _links(plain, hosts))
        if linked == text:
            return _outside_code(text, lambda plain: plain.replace("<", "&lt;"))
        text = linked
    return _all_plain(text, hosts)


def link_hosts(*texts: str) -> frozenset[str]:
    """The hosts of the URLs written in these texts, as links are compared (_host): with a
    scheme, starting "www.", or a host followed by a path, such as "github.com/rosa". Only
    hosts with a dot: a bare "www." ("Apply at www. our site") gives "www", which is no
    site's host."""
    found = set()
    for text in texts:
        found.update(_host(_address(url["url"])[0]) for url in _BARE_URL.finditer(text))
        found.update(_host(f"https://{host[0]}") for host in _SCHEMELESS.finditer(text))
    return frozenset(host for host in found if host and "." in host)


def _without_images(text: str) -> str:
    """Each Markdown image replaced by its alt text, and any "![" left escaped."""
    return _IMAGE.sub(lambda image: image[1], text).replace("![", "!\\[")


def _outside_code(text: str, change) -> str:
    """The text with change applied to each part that _code doesn't find is code."""
    parts, end = [], 0
    for start, stop in _code(text):
        parts += [change(text[end:start]), text[start:stop]]
        end = stop
    parts.append(change(text[end:]))
    return "".join(parts)


def _all_plain(text: str, hosts: frozenset[str]) -> str:
    """Cleaned as if none of it were code: no image, every link checked, every "<" escaped.
    For table cells and for text that clean's passes don't settle."""
    for _ in range(_PASSES):
        settled = _links(_without_images(text), hosts)
        if settled == text:
            break
        text = settled
    return _without_images(text).replace("<", "&lt;")


def _links(text: str, hosts: frozenset[str]) -> str:
    """The text with a link kept only when its host is one of these (as _host compares
    them): the run's research sources, the job page, the app's resources and the URLs in the
    resume and the job post. Any other Markdown link keeps its text without its address, a
    reference definition is turned into text, and a bare URL becomes its host as plain text.
    So an address an injected page wrote, perhaps with resume text in it, isn't a link to
    click. Each pass catches what an earlier one missed; the bare URL pass, last, leaves no
    other host's URL whole.

    Where viewers may disagree on where an address ends, it fails closed: an address is kept
    only when every way a CommonMark or GitHub viewer could cut it gives the same allowed
    host (_allowed, _kept_url). So some links to allowed hosts lose their link too: those with
    parentheses, quotes, "@" or characters beyond ASCII but letters and digits.
    """
    for _ in range(10):  # each pass unwraps one more level of links inside links
        unwrapped = _LINK.sub(lambda link: _kept_link(link, hosts), text)
        if unwrapped == text:
            break
        text = unwrapped
    text = _LINK_TARGET.sub(
        lambda link: (
            link[0] if not link["more"] and _allowed(link["dest"], hosts) else "]\\" + link[0][1:]
        ),
        text,
    )
    # A definition whose destination leaves the document for another host gets "\\]:",
    # which is no definition; one to a relative address ("[E1]: Built …") is harmless text.
    text = _DEFINITION.sub(
        lambda found: (
            found[0]
            if not found["more"]
            and (_allowed(found["dest"], hosts) or not _external(found["dest"]))
            else f"{found['pairs']}\\{found[0][len(found['pairs']) :]}"
        ),
        text,
    )
    return _BARE_URL.sub(lambda url: _kept_url(url, hosts), text)


def _kept_link(link: re.Match[str], hosts: frozenset[str]) -> str:
    """A link to an allowed host, with the links in its text checked too; else its text."""
    # A viewer ends the destination at an ASCII space, tab, line break or ")" only.
    if link.string[link.end("dest")] not in " \t\n)" or not _allowed(link["dest"], hosts):
        return link["text"]
    after_text = link[0][link.end("text") - link.start() :]
    return f"[{_links(link['text'], hosts)}{after_text}"


def _kept_url(url: re.Match[str], hosts: frozenset[str]) -> str:
    """A bare URL, whole if every way a viewer could cut it gives the same allowed host, else
    its host as plain text; punctuation that ends the sentence stays after it.

    A viewer that links bare URLs (GitHub's) runs one on to the next ASCII space, through
    parentheses, quotes and "@", where this pattern stops. So the URL is kept only if that
    whole run, less closing punctuation at its end, holds nothing _UNSAFE. A link's own
    destination (after "](" or "]:", judged by _allowed) may be followed by more text, which
    a viewer that shows the link as text would run on into: it is kept if its host ends at a
    "/", "?" or "#" written in it, so that text can't change the host. A viewer may not link
    a URL at all (one right after a letter, or whose host it finds invalid) and link one that
    starts inside it instead, so each of those must pass the same check. A URL longer than
    _DEST_CHARS is never kept, as a destination that long isn't, so those checks take time in
    proportion to the text.
    """
    text, start, found, lead = url.string, url.start("url"), url["url"], bool(url["lead"])
    if (
        len(found) <= _DEST_CHARS
        and _safe_url(text, start, found, lead, hosts)
        and all(
            _safe_url(text, start + inner.start(), found[inner.start() :], lead, hosts)
            for inner in _INNER_URL.finditer(found, 1)
        )
    ):
        return url[0]
    address, tail = _address(found)
    return (url["lead"] or "") + _shown_host(address) + tail


def _safe_url(text: str, start: int, found: str, lead: bool, hosts: frozenset[str]) -> bool:
    """Whether the URL found at start has an allowed host and a clean run (_run_is_clean),
    or, as a link's destination (lead), an allowed host that ends at a written "/", "?" or
    "#"."""
    host = _host(_address(found)[0])
    return host in hosts and bool(
        _run_is_clean(text, start, host) or (lead and _HOST_ENDS.match(found))
    )


def _run_is_clean(text: str, start: int, host: str) -> bool:
    """Whether the run of the URL at start (_RUN) holds nothing _UNSAFE and has this host. A
    run too long to read whole isn't."""
    run = _RUN.match(text, start)
    if run.end() < len(text) and text[run.end()] not in " \t\n":
        return False
    body = run[0].rstrip(_CLOSING)
    return not _unsafe(body) and _host(_address(body)[0]) == host


def _address(url: str) -> tuple[str, str]:
    """A bare URL as an address with "scheme://", as a browser reads it, and the punctuation
    after it that ends the sentence rather than the URL."""
    body = url.rstrip(_TRAILING)
    scheme = _SCHEME.match(body)
    address = f"{scheme[1]}://{body[scheme.end() :]}" if scheme else f"https://{body}"
    return address, url[len(body) :]


def _external(destination: str) -> bool:
    """Whether a link destination leaves the document, or may once Markdown decodes it. One
    with anything _UNSAFE in it counts as leaving."""
    destination = _unwrapped(destination)
    return bool(_EXTERNAL.match(destination)) or _unsafe(destination)


def _allowed(destination: str, hosts: frozenset[str]) -> bool:
    """Whether a link's destination is a web address (or one without a scheme, "//host/…")
    on one of the hosts, with nothing _UNSAFE in it, so every viewer reads the same host.
    The patterns read it to an ASCII space, tab or line break (or ")" inline, after which
    nothing else can be read as the destination, as it holds no "(")."""
    destination = _unwrapped(destination)
    if _unsafe(destination):
        return False
    try:
        scheme = urlsplit(destination).scheme.lower()
    except ValueError:
        return False
    if scheme not in ("http", "https") and not (not scheme and destination.startswith("//")):
        return False
    return _host(destination) in hosts


def _unwrapped(destination: str) -> str:
    """A destination without the "<" and ">" around it, if it has both."""
    if len(destination) > 1 and destination[0] == "<" and destination[-1] == ">":
        return destination[1:-1]
    return destination


def _unsafe(address: str) -> bool:
    """Whether an address holds anything _UNSAFE, as written or as Markdown decodes it."""
    decoded = _DECODED.sub(lambda found: _decode(found[0]), address)
    return bool(_UNSAFE.search(address) or _UNSAFE.search(decoded))


def _host(url: str) -> str | None:
    """A URL's host as links are compared: as written, in lower case, without its port, a
    trailing dot or a leading "www."; None if it has none.

    None too when the host depends on who reads it: for a backslash before the path, which a
    browser reads as "/" but Markdown reads "\\@" as "@", and when the URL as Markdown decodes
    it has another host ("https://evil.example&sol;x@corvid.example" goes to evil.example).
    """
    as_written = _plain_host(url)
    decoded = _DECODED.sub(lambda found: _decode(found[0]), url)
    return as_written if decoded == url or _plain_host(decoded) == as_written else None


def _plain_host(url: str) -> str | None:
    """_host, as the URL is written. None for a port that isn't a number, which a browser
    refuses and a reader may take as part of the host."""
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 - raises ValueError for "host:443evil.example"
    except ValueError:
        return None
    if "\\" in parts.netloc or not parts.hostname:
        return None
    return parts.hostname.rstrip(".").removeprefix("www.") or None


def _decode(found: str) -> str:
    """An entity or a backslash escape as Markdown reads it; an unknown entity stays."""
    return found[1] if found.startswith("\\") else html.unescape(found)


def _shown_host(url: str) -> str:
    """The host a bare URL went to, as plain text in its place: no path, query or user name,
    so nothing that was in the address. Never empty, and only letters, digits, dots and
    hyphens, so what is left can't make Markdown (a fence, an escape, an image) of what is
    around it. Without a leading "www.", so no viewer links it: GitHub's links a bare
    "www." host, not one without it or a scheme. What follows it (the sentence's punctuation,
    then a character no URL holds, _URL_CHARS) can't make it one either. A host of "www"
    alone isn't shown: with a "." after it, it would be "www." again."""
    try:  # a browser reads a backslash as "/", so the host ends there
        host = urlsplit(url.split("\\")[0]).hostname or ""
    except ValueError:
        host = ""
    while host.startswith("www."):
        host = host.removeprefix("www.")
    return host if _SHOWN_HOST.fullmatch(host) and host != "www" else _NO_HOST


def _code(text: str) -> list[tuple[int, int]]:
    """Where the text is certainly code, as (start, end) offsets in order: the lines inside
    each fenced code block, and each code span's content.

    It follows CommonMark, and finds no code wherever a viewer could read the text another
    way: after a fence that is never closed; in a fence, or anywhere when a fence is indented
    or inside a list or a block quote, whose extent depends on what holds it; and in all of
    the text when it has "$$" (a math block) or "%%" (a comment, in Obsidian), either of which
    can hide a fence's line, or a fence whose info string starts with "{" (raw HTML, in Pandoc
    and MyST) or names mermaid (a diagram, which can hold HTML).
    """
    if "$$" in text or "%%" in text:
        return []
    lines = text.split("\n")
    fences = [found for line in lines if (found := _FENCE_LIKE.match(line))]
    for fence in fences:
        info = fence[2].strip().lower()
        if info.startswith("{") or info.split()[:1] == ["mermaid"]:
            return []
    fenced = all(fence.start(1) == 0 for fence in fences)
    code: list[tuple[int, int]] = []
    paragraph: list[tuple[int, str]] = []
    offset, index = 0, 0
    while index < len(lines):
        line = lines[index]
        closing = _closing_fence(lines, index) if fenced else None
        if closing is None:
            if line.strip(" \t"):  # only spaces and tabs make a blank line, not U+00A0
                paragraph.append((offset, line))
            else:
                code += _code_spans(paragraph)
                paragraph = []
            offset += len(line) + 1
            index += 1
            continue
        code += _code_spans(paragraph)  # a fence ends a paragraph
        paragraph = []
        if closing < 0:  # never closed: the rest may all be code, or none of it
            return code
        offset += len(line) + 1
        for inner in lines[index + 1 : closing]:
            code.append((offset, offset + len(inner)))
            offset += len(inner) + 1
        offset += len(lines[closing]) + 1
        index = closing + 1
    return code + _code_spans(paragraph)


def _closing_fence(lines: Sequence[str], index: int) -> int | None:
    """The index of the line that closes the fence lines[index] opens, -1 if none does, or
    None if lines[index] opens no fence. Only a fence with no indent counts."""
    opening = re.match(r"(`{3,}|~{3,})(.*)", lines[index])
    if not opening or (opening[1][0] == "`" and "`" in opening[2]):
        return None
    closing = re.compile(rf"{re.escape(opening[1][0])}{{{len(opening[1])},}}[ \t]*")
    following = range(index + 1, len(lines))
    return next((after for after in following if closing.fullmatch(lines[after])), -1)


def _code_spans(paragraph: Sequence[tuple[int, str]]) -> list[tuple[int, int]]:
    """The offsets of each code span's content in a paragraph, given as (offset, line) pairs.

    None at all if a line has a backtick string left open (it could pair with one on another
    line), or, outside the code spans, a "]" (a link's address or title can hold backticks),
    a "$" (math can) or a code span followed by "{" (raw HTML, in Pandoc). A line with "|"
    may be a table row, whose cells split before code spans are read, so its spans don't
    count.
    """
    found = []
    for offset, line in paragraph:
        spans = _line_spans(line)
        if spans is None:
            return []
        if "|" not in line:
            found += [(offset + start, offset + end) for start, end in spans]
    return found


def _line_spans(line: str) -> list[tuple[int, int]] | None:
    """The code spans' contents in one line, or None if the line has what _code_spans gives
    up on."""
    spans = []
    at = 0
    while at < len(line):
        if line[at] == "\\":  # it makes the next character plain text
            at += 2
        elif line[at] in "]$":
            return None
        elif line[at] != "`":
            at += 1
        else:
            opening = len(line) - at - len(line[at:].lstrip("`"))  # the backtick string's length
            closing = next(
                (run for run in _BACKTICKS.finditer(line, at + opening) if len(run[0]) == opening),
                None,
            )
            if closing is None or line.startswith("{", closing.end()):
                return None
            spans.append((at + opening, closing.start()))
            at = closing.end()
    return spans


def _gap_analysis(profile: Profile, job: JobInfo, gaps: GapAnalysis, hosts: frozenset[str]) -> str:
    evidence = {item.id: item for item in profile.evidence}
    matches = {match.requirement_id: match for match in gaps.matches}
    lines = [
        f"# Gap analysis: {_title(job, hosts)}",
        "",
        GAP_INTRO,
        "",
        "| Requirement | Kind | Status | Evidence |",
        "| --- | --- | --- | --- |",
    ]
    for requirement in job.requirements:
        match = matches.get(requirement.id) or Match(
            requirement_id=requirement.id, evidence_ids=[], status="gap", note=NOT_ASSESSED
        )
        status = f"{match.status} — {match.note}" if match.note.strip() else match.status
        quotes = "; ".join(
            f'{i}: "{evidence[i].source_quote}"' for i in match.evidence_ids if i in evidence
        )
        cells = (
            f"{requirement.id} · {requirement.text}",
            _KINDS[requirement.kind],
            status,
            quotes or "—",
        )
        lines.append("| " + " | ".join(_cell(cell, hosts) for cell in cells) + " |")
    lines += ["", "## Evidence from your resume", ""]
    lines += [
        f'- **{item.id}** ({item.kind}): "{_inline(item.source_quote, hosts)}"'
        for item in profile.evidence
    ]
    return _document(lines)


def _study_plan(
    title: str, study: Sequence[StudyItem], content: ContentBundle, hosts: frozenset[str]
) -> str:
    lines = [
        f"# Study plan: {title}",
        "",
        (
            "Practise these before the interview, the most useful first. In the shell, type "
            "the command with / in place of `practice `."
        ),
        "",
    ]
    tracks = recall_tracks(content)
    number = 0
    for item in study:
        if item.ref in content.exercises:
            exercise = content.exercises[item.ref]
            name = _inline(exercise.meta.title, hosts)
            head = f"**{name}** — run `practice next --id {exercise.id}`"
        elif item.ref in tracks:
            head = f"**Recall: {item.ref}** — run `practice recall --track {item.ref}`"
        elif item.ref in content.resources:
            resource = content.resources[item.ref]
            link = f"[{_inline(resource.title, hosts)}]({resource.url})"
            head = f"**{link}** ({resource.type}, {resource.cost})"
        elif item.ref in content.topics:
            topic = content.topics[item.ref]
            course = _inline(content.courses[topic.course].meta.title, hosts)
            name = f"{course} · {topic.meta.order} {_inline(topic.meta.title, hosts)}"
            head = f"**{name}** — run `practice course {topic.id}`"
        else:  # plan_study keeps only refs in the catalogue
            continue
        number += 1
        lines += [f"{number}. {head}", f"   {_inline(item.reason, hosts)}"]
    if not number:
        lines.append("Nothing in this app's exercises, course topics and resources fits this job.")
    return _document(lines)


def _draft(heading: str, intro: str, text: str, hosts: frozenset[str]) -> str:
    """The model's Markdown, cleaned, under a fixed heading and an intro."""
    lines = [f"# {heading}", ""]
    if intro:
        lines += [intro, ""]
    lines.append(_trimmed(_demoted(clean(text, hosts=hosts))) or _NOTHING_CAME_BACK)
    return _document(lines)


def _sources(job: JobInfo, research: Research, hosts: frozenset[str]) -> str:
    company = _inline(job.company, hosts)
    heading = f"Company research: {company}" if company else "Company research"
    lines = [f"# {heading}", ""]
    summary = _trimmed(_demoted(clean(research.summary_md, hosts=hosts)))
    if not research.searched:
        note = _inline(research.note, hosts)
        lines += [f"**Researched without the web.** {note}".rstrip(), ""]
        if summary:
            lines += [
                (
                    "The company facts here come from the model's own knowledge and may be out "
                    "of date: check them yourself."
                ),
                "",
            ]
    if summary:
        lines += [summary, ""]
    for note in research.notes:
        lines += [f"**Note:** {_inline(note, hosts)}", ""]
    if research.citations:
        lines += ["## Sources", ""]
        for number, citation in enumerate(research.citations, 1):
            # Cleaned together: a backtick in one could pair with one in the other.
            title = citation.title or ""
            cited = f"{title} — {citation.url}" if _inline(title, hosts) else citation.url
            lines.append(f"{number}. {_inline(cited, hosts)}")
    elif research.searched:
        lines.append(
            "The research cites no sources: check the company facts in 03-likely-questions.md "
            "yourself."
        )
    return _document(lines)


def _mark_draft_headings(text: str) -> str:
    """The Markdown with DRAFT_MARK at the end of every heading that lacks it (see _headings)."""
    lines = text.split("\n")
    for index, _, setext in list(_headings(lines)):
        line = lines[index] if setext else _CLOSING_HASHES.sub("", lines[index].rstrip())
        line = line.rstrip()
        if not line.endswith(DRAFT_MARK):
            lines[index] = f"{line} {DRAFT_MARK}"
    return "\n".join(lines)


def _demoted(text: str) -> str:
    """The model's Markdown with its headings moved down just enough that none is an H1, since it
    goes under the document's own title: when it has an H1, every heading goes one level down (an
    H6 stays one), so the document keeps a single H1. A setext heading moved down is written as an
    ATX one, its underline dropped. Headings in a fenced code block are left as they are (see
    _headings)."""
    lines = text.split("\n")
    found = list(_headings(lines))
    shift = 2 - min((level for _, level, _ in found), default=2)
    if shift <= 0:
        return text
    for index, level, setext in reversed(found):  # from the end: an underline goes
        hashes = "#" * min(level + shift, 6)
        if setext:
            lines[index : index + 2] = [f"{hashes} {lines[index].strip()}"]
        else:
            opening = _ATX_HEADING.match(lines[index])
            assert opening is not None  # _headings found it so
            lines[index] = opening[1] + hashes + lines[index][opening.end() :]
    return "\n".join(lines)


def _headings(lines: Sequence[str]) -> Iterator[tuple[int, int, bool]]:
    """Each heading as (its line's index, its level, whether it is setext), none in a fenced
    code block: ATX ("## …") and setext (a paragraph line underlined with = for level 1 or -
    for level 2)."""
    fence = ""
    for index, line in enumerate(lines):
        opened = _FENCE.match(line)
        if fence:
            if opened and opened[1][0] == fence[0] and len(opened[1]) >= len(fence):
                fence = ""
            continue
        if opened:
            fence = opened[1]
            continue
        following = lines[index + 1] if index + 1 < len(lines) else ""
        atx = _ATX_HEADING.match(line)
        if atx:
            yield index, len(atx[2]), False
        elif (
            line.strip()
            and _SETEXT_UNDERLINE.match(following)
            and not _NOT_PARAGRAPH.match(line)
            and not _SETEXT_UNDERLINE.match(line)
        ):
            yield index, 1 if following.strip().startswith("=") else 2, True


def _title(job: JobInfo, hosts: frozenset[str]) -> str:
    """ "<role> at <company>", or whichever of them the post names."""
    role, company = _inline(job.role, hosts), _inline(job.company, hosts)
    if role and company:
        # Cleaned together: a backtick in one could pair with one in the other.
        return _inline(f"{job.role} at {job.company}", hosts)
    return role or company or "the job"


def _inline(text: str, hosts: frozenset[str]) -> str:
    """Cleaned text on one line, for a heading or a list item. The lines are joined before
    it is cleaned, so its code is found in the line as it is written."""
    return " ".join(clean(" ".join(text.split()), hosts=hosts).split())


def _cell(text: str, hosts: frozenset[str]) -> str:
    """Cleaned text for a table cell: one line, with its pipes escaped and every "<" escaped,
    in code too. A viewer without tables reads the rows as one paragraph, where a backtick in
    one cell can pair with another cell's, so no cell's code is certain. Its links
    are checked in code too, for the same reason."""
    return _all_plain(_inline(text, hosts), hosts).replace("|", "\\|")


def _trimmed(text: str) -> str:
    """The text without blank lines at its start or white space at its end. The first line
    keeps its indent, which can make it code."""
    return re.sub(r"\A\s*\n", "", text).rstrip()


def _document(lines: Sequence[str]) -> str:
    return "\n".join(lines).rstrip() + "\n"


def _slug(text: str, fallback: str) -> str:
    """ASCII letters, digits and single hyphens, at most _SLUG_CHARS long."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return slug[:_SLUG_CHARS].rstrip("-") or fallback


def _write_private(path: Path, text: str) -> None:
    """Write a new file that only its owner can read."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with open(descriptor, "w", encoding="utf-8", newline="\n") as file:
        file.write(text)


def _not_written(error: OSError, folder: Path) -> AEPError:
    return AEPError(f"Couldn't write the prep documents ({error.strerror or error}): {folder}")
