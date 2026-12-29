"""What happens to a request the provider can't take as it is."""

import subprocess
import sys

import pytest

from aep.ai import fallbacks
from aep.ai.base import AIRequest, Attachment, CapabilityError, Message
from aep.ai.capabilities import DEFAULT_MODELS, Capabilities
from aep.ai.fallbacks import apply_fallbacks
from aep.errors import AEPError

ALL = Capabilities(True, True, True)


def request(*paths, web_search=False):
    return AIRequest(
        system="s",
        messages=(Message("user", "first"), Message("assistant", "ok"), Message("user", "look")),
        attachments=tuple(Attachment.from_path(path) for path in paths),
        web_search=web_search,
    )


def test_a_supported_request_is_unchanged(sample_pdf, sample_png):
    req = request(sample_pdf, sample_png, web_search=True)
    assert apply_fallbacks(req, ALL, label="X") == (req, ())


@pytest.mark.parametrize("pdf", [False, None])
def test_pdf_becomes_text_when_unsupported(sample_pdf, pdf):
    req, notes = apply_fallbacks(request(sample_pdf), Capabilities(True, pdf, True), label="X")
    assert req.attachments == () and notes == ()
    assert req.messages[:2] == request().messages[:2]
    assert req.messages[-1].text.startswith("look\n\n[Attached PDF: sample.pdf]\n")
    assert "Hello PDF" in req.messages[-1].text


def test_pdf_text_keeps_the_images(sample_pdf, sample_png):
    req, _ = apply_fallbacks(
        request(sample_png, sample_pdf), Capabilities(None, False, True), label="X"
    )
    assert [attachment.kind for attachment in req.attachments] == ["image"]
    assert "Hello PDF" in req.messages[-1].text


def test_pdf_text_is_capped(sample_pdf, monkeypatch):
    monkeypatch.setattr(fallbacks, "MAX_PDF_CHARS", 5)
    req, _ = apply_fallbacks(request(sample_pdf), Capabilities(True, False, True), label="X")
    assert req.messages[-1].text == "look\n\n[Attached PDF: sample.pdf]\nHello"
    monkeypatch.undo()
    assert fallbacks.MAX_PDF_CHARS == 100_000


def test_pdf_without_text_raises(blank_pdf):
    with pytest.raises(CapabilityError) as error:
        apply_fallbacks(request(blank_pdf), Capabilities(True, False, True), label="X")
    assert str(error.value) == "This PDF has no extractable text."
    assert error.value.hint == "Try a screenshot of it with a vision-capable model."


def test_a_damaged_pdf_raises(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"not a pdf at all")
    with pytest.raises(AEPError, match="Couldn't read the PDF broken.pdf"):
        apply_fallbacks(request(path), Capabilities(True, False, True), label="X")


def test_images_unsupported_raises_with_advice(sample_png):
    with pytest.raises(CapabilityError) as error:
        apply_fallbacks(request(sample_png), Capabilities(False, True, True), label="Tiny")
    assert str(error.value) == "Tiny can't read images."
    assert error.value.hint == (
        "Choose a vision-capable model with `practice setup`, or paste the text instead."
    )


def test_images_are_sent_when_support_is_unknown(sample_png):
    req = request(sample_png)
    assert apply_fallbacks(req, Capabilities(None, True, True), label="X") == (req, ())


def test_web_search_unsupported_adds_note():
    req, notes = apply_fallbacks(
        request(web_search=True), Capabilities(True, True, False), label="Tiny"
    )
    assert req.web_search is False
    assert notes == ("Web search isn't available for Tiny; answered without it.",)


def test_no_note_when_web_search_was_not_asked_for():
    assert apply_fallbacks(request(), Capabilities(True, True, False), label="X")[1] == ()


def test_default_models_set_for_tested_providers():
    assert all(DEFAULT_MODELS[p] for p in ("anthropic", "openai", "openrouter"))


def test_the_cli_starts_without_importing_pypdf():
    """pypdf takes a fifth of a second to import; only a PDF that needs its text pays it."""
    code = "import sys, aep.cli; print('pypdf' in sys.modules)"
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "False"
