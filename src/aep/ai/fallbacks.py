"""Fit a request to what the provider supports.

A capability that is unknown (None) is tried for images and web search. A PDF is sent as
it is only when support is certain; otherwise its text is extracted here.
"""

from dataclasses import replace
from pathlib import Path

from aep.ai.base import AIRequest, CapabilityError, Message
from aep.ai.capabilities import Capabilities
from aep.errors import AEPError

MAX_PDF_CHARS = 100_000  # of each PDF's text


def apply_fallbacks(
    req: AIRequest, caps: Capabilities, *, label: str
) -> tuple[AIRequest, tuple[str, ...]]:
    """The request to send, and notes on what was left out of it."""
    notes: tuple[str, ...] = ()
    if caps.images is False and any(a.kind == "image" for a in req.attachments):
        raise CapabilityError(
            f"{label} can't read images.",
            hint="Choose a vision-capable model with `practice setup`, or paste the text instead.",
        )
    if caps.pdf is not True:
        req = _pdfs_as_text(req)
    if caps.web_search is False and req.web_search:
        req = replace(req, web_search=False)
        notes = (f"Web search isn't available for {label}; answered without it.",)
    return req, notes


def _pdfs_as_text(req: AIRequest) -> AIRequest:
    """The request with each PDF's text added to the last user message, in place of the file."""
    pdfs = [a for a in req.attachments if a.kind == "pdf"]
    if not pdfs:
        return req
    text = "".join(f"\n\n[Attached PDF: {a.path.name}]\n{_pdf_text(a.path)}" for a in pdfs)
    messages = list(req.messages)
    last = max(i for i, message in enumerate(messages) if message.role == "user")
    messages[last] = Message("user", messages[last].text + text)
    others = tuple(a for a in req.attachments if a.kind != "pdf")
    return replace(req, messages=tuple(messages), attachments=others)


def _pdf_text(path: Path) -> str:
    text = pdf_text(path)
    if not text:
        raise CapabilityError(
            "This PDF has no extractable text.",
            hint="Try a screenshot of it with a vision-capable model.",
        )
    return text


def pdf_text(path: Path) -> str:
    """The PDF's text, at most MAX_PDF_CHARS of it; "" if it has none, as a scan."""
    # Imported here: it takes a fifth of a second, which every command would pay at start.
    import pypdf

    pages: list[str] = []
    length = 0
    try:
        for page in pypdf.PdfReader(path).pages:
            pages.append(page.extract_text())
            length += len(pages[-1])
            if length >= MAX_PDF_CHARS:
                break
    except Exception as error:  # pypdf raises many kinds for a damaged file
        raise AEPError(f"Couldn't read the PDF {path.name}.") from error
    return "\n".join(pages).strip()[:MAX_PDF_CHARS]
