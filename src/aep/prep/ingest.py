"""Loading the user's resume and a job post as text.

Both are private: nothing here prints or logs them. A file's text is read on this machine;
only an image, or a PDF with no text of its own, goes to the AI provider, to be
transcribed.
"""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from aep.ai.base import AIRequest, Attachment, Message, Provider, complete
from aep.ai.fallbacks import apply_fallbacks, pdf_text
from aep.config import RUNTIME_LABELS
from aep.errors import AEPError
from aep.prep.fetch import check_url, fetch_job_page, megabytes

MAX_FILE_BYTES = 2_000_000  # of a .txt or .md file
MAX_SOURCE_CHARS = 40_000
MIN_PAGE_CHARS = 300  # a fetched page with less is almost surely built with JavaScript
PASTED = "pasted text"
_TEXT_SUFFIXES = (".txt", ".md")
_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
_TRANSCRIBE_SYSTEM = "Transcribe all text in the image exactly. Output only the text."
_TRANSCRIBE_MAX_TOKENS = 8_000
_PASTE = "Paste the job text instead."
# A web address typed without its scheme: "www.…", or a host name and a path ("name.tld/…").
_WEB_ADDRESS = re.compile(r"www\.|[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}/")


@dataclass(frozen=True)
class SourceText:
    text: str
    origin: str  # a file's name (never its full path), the URL, or PASTED
    cut: bool = False  # the text was longer than MAX_SOURCE_CHARS


def load_resume(source: str, provider: Provider | None) -> SourceText:
    """The resume in the file at this path."""
    return _load_file(source.strip(), provider)


def load_job_post(source: str, provider: Provider | None) -> SourceText:
    """The job post at this http(s) URL or file path."""
    source = source.strip()
    if _is_url(source):
        page = _source(fetch_job_page(source), source)
        if len(page.text) < MIN_PAGE_CHARS:
            raise AEPError(
                "The page has almost no text; it may be built with JavaScript.", hint=_PASTE
            )
        return page
    return _load_file(source, provider, job=True)


def pasted_text(text: str) -> SourceText:
    """Text the user pasted, as a source."""
    if not text.strip():
        raise AEPError("Nothing was pasted.", hint="Paste the text, or give a file path.")
    return _source(text, PASTED)


def tidy_path(text: str) -> str:
    """A path or URL as a terminal types or drops it, tidied: surrounding white space and one
    pair of matching quotes gone, backslash escapes undone outside quotes ("My\\ CV.pdf" is
    "My CV.pdf"; a backslash before a letter or digit, as in a Windows path, stays), and a
    leading ~ expanded."""
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        text = text[1:-1]
    else:
        text = re.sub(r"\\([^A-Za-z0-9])", r"\1", text)
    return os.path.expanduser(text)


def check_source(source: str, *, job: bool = False) -> str:
    """The source, tidied (tidy_path), once it is one that can be loaded: an existing file of
    a type that is read or, for a job post, a URL that fetch_job_page would try (check_url).
    AEPError otherwise. Nothing is read or fetched, so this can come before asking to send
    anything."""
    source = tidy_path(source)
    if job and _is_url(source):
        check_url(source)
    else:
        _file_path(source, job=job)
    return source


def source_origin(source: str) -> str:
    """What a SourceText loaded from this source names as its origin: the URL, or the file's
    name without its folders."""
    return source if _is_url(source) else Path(source).expanduser().name


def transcribe_image(path: Path, provider: Provider) -> str:
    """The text in an image (or a scanned PDF), as the provider reads it."""
    req = AIRequest(
        system=_TRANSCRIBE_SYSTEM,
        messages=(Message("user", "Transcribe this file."),),
        attachments=(Attachment.from_path(path),),
        max_tokens=_TRANSCRIBE_MAX_TOKENS,
    )
    label = RUNTIME_LABELS.get(provider.name, provider.name)
    req, _ = apply_fallbacks(req, provider.capabilities(), label=label)
    response = complete(provider, req)
    text = response.text.strip()
    if response.truncated or not text:
        problem = "was cut off" if response.truncated else "came back empty"
        raise AEPError(
            f"The transcription of {path.name} {problem}.", hint="Paste the text instead."
        )
    return text


def _load_file(source: str, provider: Provider | None, *, job: bool = False) -> SourceText:
    path = _file_path(source, job=job)
    suffix = path.suffix.lower()
    if suffix in _TEXT_SUFFIXES:
        text = _read_text(path)
    elif suffix == ".pdf":
        text = _read_pdf(path, provider)
    else:  # an image: _file_path allows nothing else
        if provider is None:
            raise AEPError(
                "Reading an image needs an AI provider.",
                hint="Run `practice setup`, or paste the text instead.",
            )
        text = transcribe_image(path, provider)
    return _source(text, path.name)


def _file_path(source: str, *, job: bool = False) -> Path:
    """The file at this path, if it is one of a type that is read; AEPError otherwise."""
    try:
        path = Path(source).expanduser()
        found = path.is_file()
    except (OSError, RuntimeError):  # a name too long, or ~ for a user that doesn't exist
        found = False
    if not found:
        if job and _WEB_ADDRESS.match(source):
            raise AEPError("That looks like a web address: start it with https://")
        raise AEPError(f"No file at {source}.", hint="Check the path, or paste the text instead.")
    if path.suffix.lower() not in (*_TEXT_SUFFIXES, ".pdf", *_IMAGE_SUFFIXES):
        *others, last = (*_TEXT_SUFFIXES, ".pdf", *_IMAGE_SUFFIXES)
        raise AEPError(f"Can't read {path.name}: use a {', '.join(others)} or {last} file.")
    return path


def _is_url(source: str) -> bool:
    return source.lower().startswith(("http://", "https://"))


def _read_text(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise AEPError(
                f"Can't read {path.name}: it is larger than {megabytes(MAX_FILE_BYTES)}."
            )
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as error:
        raise AEPError(f"Couldn't read the file ({error.strerror}): {path}") from None


def _read_pdf(path: Path, provider: Provider | None) -> str:
    """The PDF's own text, or a transcription of one that has none (a scan)."""
    text = pdf_text(path)
    if text:
        return text
    if provider is None or provider.capabilities().pdf is not True:
        raise AEPError(
            "This PDF has no text to read.",
            hint="Take a screenshot of it and use a vision-capable model, or paste the text.",
        )
    return transcribe_image(path, provider)


def _source(text: str, origin: str) -> SourceText:
    text = text.strip()
    if not text:
        raise AEPError(f"No text found in {origin}.", hint="Paste the text instead.")
    return SourceText(text[:MAX_SOURCE_CHARS], origin, cut=len(text) > MAX_SOURCE_CHARS)
