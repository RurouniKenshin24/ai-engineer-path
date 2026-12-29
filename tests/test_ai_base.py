"""The provider interface: attachments, draining a stream and the error family."""

import base64

import pytest
from fakes import FakeProvider

from aep.ai.base import (
    DECLINED,
    AIError,
    AIRequest,
    AIResponse,
    Attachment,
    AuthError,
    CapabilityError,
    ConnectionFailed,
    Done,
    Message,
    MissingExtraError,
    RateLimitError,
    TextDelta,
    complete,
)
from aep.ai.capabilities import Capabilities, capabilities_for
from aep.errors import AEPError

REQUEST = AIRequest(system="Be brief.", messages=(Message("user", "hi"),))


@pytest.mark.parametrize(
    ("name", "kind", "media_type"),
    [
        ("a.png", "image", "image/png"),
        ("a.jpg", "image", "image/jpeg"),
        ("a.JPEG", "image", "image/jpeg"),
        ("a.webp", "image", "image/webp"),
        ("a.gif", "image", "image/gif"),
        ("a.PDF", "pdf", "application/pdf"),
    ],
)
def test_attachment_kind_and_media_type_come_from_the_suffix(tmp_path, name, kind, media_type):
    path = tmp_path / name
    path.write_bytes(b"x")
    assert Attachment.from_path(path) == Attachment(kind, path, media_type)


@pytest.mark.parametrize("name", ["notes.txt", "picture.bmp", "png"])
def test_other_files_cannot_be_attached(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"x")
    with pytest.raises(AEPError, match="Can't attach"):
        Attachment.from_path(path)


def test_a_file_over_20_mb_cannot_be_attached(tmp_path):
    path = tmp_path / "big.png"
    with path.open("wb") as file:
        file.truncate(20 * 1024 * 1024)
    assert Attachment.from_path(path).kind == "image"
    with path.open("wb") as file:
        file.truncate(20 * 1024 * 1024 + 1)
    with pytest.raises(AEPError, match="20 MB"):
        Attachment.from_path(path)


def test_a_missing_file_cannot_be_attached(tmp_path):
    with pytest.raises(AEPError, match="Couldn't read"):
        Attachment.from_path(tmp_path / "missing.png")


def test_an_attachment_reads_as_bytes_and_as_base64(sample_png):
    # One helper for every adapter: Claude and OpenAI send base64, Gemini's SDK takes bytes.
    attachment = Attachment.from_path(sample_png)
    assert attachment.data() == sample_png.read_bytes()
    assert attachment.base64() == base64.standard_b64encode(sample_png.read_bytes()).decode()


def test_an_attachment_that_cannot_be_read_any_more_is_an_aep_error(sample_png):
    attachment = Attachment.from_path(sample_png)
    sample_png.unlink()  # gone between attaching it and sending it
    for read in (attachment.data, attachment.base64):
        with pytest.raises(AEPError, match="Couldn't read the file") as error:
            read()
        assert str(sample_png) in str(error.value)
        assert error.value.__cause__ is None and error.value.__suppress_context__


def test_every_adapter_declines_with_the_same_words():
    assert DECLINED == "The model declined this request."


def test_complete_drains_the_stream():
    provider = FakeProvider(["hello world"])
    assert complete(provider, REQUEST) == AIResponse("hello world")
    assert provider.requests == [REQUEST] and provider.closed


def test_fake_provider_streams_three_chunks_then_done():
    events = list(FakeProvider(["hello world"]).stream(REQUEST))
    assert [type(event) for event in events] == [TextDelta, TextDelta, TextDelta, Done]
    assert "".join(event.text for event in events[:3]) == "hello world"


def test_a_stream_without_done_is_an_error():
    class CutOff(FakeProvider):
        def stream(self, req):
            yield TextDelta("half")

    with pytest.raises(AIError, match="ended early"):
        complete(CutOff([]), REQUEST)


def test_error_family():
    for error in (AuthError, RateLimitError, ConnectionFailed, CapabilityError):
        assert issubclass(error, AIError) and issubclass(error, AEPError)
    assert issubclass(MissingExtraError, AEPError) and not issubclass(MissingExtraError, AIError)


@pytest.mark.parametrize(
    ("provider", "expected"),
    [
        ("anthropic", Capabilities(True, True, True)),
        ("openai", Capabilities(True, True, True)),
        ("openrouter", Capabilities(None, True, True)),
        ("gemini", Capabilities(True, True, True)),
        ("litellm", Capabilities(None, False, False)),
    ],
)
def test_capabilities_per_provider(provider, expected):
    assert capabilities_for(provider, "any-model") == expected
