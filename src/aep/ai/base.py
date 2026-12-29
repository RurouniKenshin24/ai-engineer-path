"""The one interface every AI provider adapter implements, and its errors.

An adapter streams zero or more TextDelta events, then exactly one Done with the whole
response. Closing the stream early closes the HTTP stream under it.
"""

from base64 import standard_b64encode
from collections.abc import Generator, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from aep.ai.capabilities import Capabilities
from aep.errors import AEPError

_MEDIA_TYPES: dict[str, tuple[Literal["image", "pdf"], str]] = {
    ".png": ("image", "image/png"),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".webp": ("image", "image/webp"),
    ".gif": ("image", "image/gif"),
    ".pdf": ("pdf", "application/pdf"),
}
_MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024

DECLINED = "The model declined this request."  # a refusal, a safety stop or a blocked prompt
# The headers the anthropic and openai SDKs add to every request to give this machine's
# operating system, CPU architecture and Python. They describe the user's machine and no request
# needs them, so every client the app builds leaves them out, with the SDK's own `omit`, which
# removes a default header.
SYSTEM_INFO_HEADERS = (
    "X-Stainless-OS",
    "X-Stainless-Arch",
    "X-Stainless-Runtime",
    "X-Stainless-Runtime-Version",
)


class AIError(AEPError):
    """A call to the AI provider failed."""


class AuthError(AIError):
    """The provider rejected the key."""


class RateLimitError(AIError):
    """The provider is rate-limiting requests."""


class ConnectionFailed(AIError):
    """The provider couldn't be reached."""


class CapabilityError(AIError):
    """The provider or model can't take this request."""


class MissingExtraError(AEPError):
    """The provider's library, an optional extra, isn't installed."""


@dataclass(frozen=True)
class Attachment:
    kind: Literal["image", "pdf"]
    path: Path
    media_type: str

    @staticmethod
    def from_path(path: Path) -> "Attachment":
        """An image or PDF of at most 20 MB; AEPError for anything else."""
        known = _MEDIA_TYPES.get(path.suffix.lower())
        if known is None:
            raise AEPError(
                f"Can't attach {path.name}: only PNG, JPEG, WebP, GIF and PDF files work."
            )
        try:
            size = path.stat().st_size
        except OSError as error:
            raise AEPError(f"Couldn't read the file ({error.strerror}): {path}") from None
        if size > _MAX_ATTACHMENT_BYTES:
            raise AEPError(f"Can't attach {path.name}: it is larger than 20 MB.")
        kind, media_type = known
        return Attachment(kind, path, media_type)

    def data(self) -> bytes:
        """The file's bytes; AEPError if it can't be read any more."""
        try:
            return self.path.read_bytes()
        except OSError as error:
            raise AEPError(f"Couldn't read the file ({error.strerror}): {self.path}") from None

    def base64(self) -> str:
        """The file's bytes in standard base64, as most providers take them."""
        return standard_b64encode(self.data()).decode("ascii")


@dataclass(frozen=True)
class Message:
    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class AIRequest:
    system: str
    messages: tuple[Message, ...]
    attachments: tuple[Attachment, ...] = ()  # attached to the last user message
    web_search: bool = False
    max_tokens: int = 4096


@dataclass(frozen=True)
class Citation:
    url: str
    title: str | None = None


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    web_searches: int = 0


@dataclass(frozen=True)
class AIResponse:
    text: str
    citations: tuple[Citation, ...] = ()
    notes: tuple[str, ...] = ()
    usage: Usage = Usage()
    truncated: bool = False  # cut off part way: at max_tokens, or at the model's context window


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class Done:
    response: AIResponse


StreamEvent = TextDelta | Done


class Provider(Protocol):
    name: str
    model: str

    def capabilities(self) -> Capabilities: ...

    def stream(self, req: AIRequest) -> Generator[StreamEvent, None, None]:
        """Zero or more TextDelta, then exactly one Done.

        A generator, so callers can close it (ask_provider does, with contextlib.closing).
        Closing it early must close the underlying HTTP stream (use with or try/finally).
        """
        ...


def drain(events: Iterable[StreamEvent]) -> AIResponse:
    """Read the stream to its end and return its response."""
    response = None
    for event in events:
        if isinstance(event, Done):
            response = event.response
    if response is None:
        raise AIError("The model's reply ended early.")
    return response


def complete(provider: Provider, req: AIRequest) -> AIResponse:
    return drain(provider.stream(req))
