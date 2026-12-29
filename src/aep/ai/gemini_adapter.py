"""Gemini, through Google's official `google-genai` SDK (an optional extra).

Labelled untested: no call to Google has checked it yet, only the SDK over a mock transport.
Every request streams. Setup's picks think at the medium level; any other model thinks as it
does by default. Only the reply's text reaches the learner. With web search on, Gemini
grounds its answer with Google Search; the pages it grounded on are the citations. A reply
stopped by a safety filter, or a prompt Gemini blocked, is an AIError; a reply cut short by
the token limit is still a reply, even an empty one, marked truncated.
"""

from collections import Counter
from collections.abc import Generator
from contextlib import closing
from typing import Any

import httpx2  # the SDK's HTTP library: its transport errors reach us unwrapped
import pydantic
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from google.genai.client import DebugConfig

from aep.ai.base import (
    DECLINED,
    AIError,
    AIRequest,
    AIResponse,
    Attachment,
    AuthError,
    Citation,
    ConnectionFailed,
    Done,
    RateLimitError,
    StreamEvent,
    TextDelta,
    Usage,
)
from aep.ai.capabilities import MODEL_PICKS, Capabilities, capabilities_for
from aep.ai.redact import redact, register_secret

# Pinned, at the SDK's own defaults for the Gemini API (google-genai 3.12.0): the SDK would
# otherwise follow GOOGLE_GEMINI_BASE_URL and GOOGLE_GENAI_API_VERSION.
API_BASE_URL = "https://generativelanguage.googleapis.com/"
API_VERSION = "v1"

# Finish reasons that mean a filter stopped the reply. MAX_TOKENS isn't one: a reply cut
# short is still a reply, marked truncated.
_FILTERED = frozenset(
    {
        types.FinishReason.SAFETY,
        types.FinishReason.RECITATION,
        types.FinishReason.BLOCKLIST,
        types.FinishReason.PROHIBITED_CONTENT,
        types.FinishReason.SPII,
        types.FinishReason.IMAGE_SAFETY,
        types.FinishReason.IMAGE_PROHIBITED_CONTENT,
        types.FinishReason.IMAGE_RECITATION,
        types.FinishReason.MODEL_ARMOR,
    }
)
_ROLES = {"user": "user", "assistant": "model"}
# Setup's picks think at "medium", the level Google suggests for interactive coding and chat, and
# one all three take. Their own defaults differ (Flash-Lite minimal, Helium high, Carbon medium),
# and thinking spends the same max_output_tokens as the reply. Which levels a model takes varies,
# so any other model keeps its own default.
_MEDIUM_THINKING = frozenset(pick.model for pick in MODEL_PICKS["gemini"])
# What a streamed request can raise, mapped by _mapped. google-genai has no common base class
# for its errors (anthropic.AnthropicError's counterpart), so each is named: the API's errors,
# a reply that isn't JSON (a ValueError), and httpx2's transport errors, which come unwrapped.
# httpx2's RequestError holds its TransportError (no connection, a timeout), DecodingError (a
# body that won't decompress) and TooManyRedirects. The SDK checks each reply against its
# pydantic types, whose ValidationError quotes the data it rejected.
_SDK_ERRORS = (
    genai_errors.APIError,
    genai_errors.UnknownApiResponseError,
    httpx2.RequestError,
    pydantic.ValidationError,
)
_UNREADABLE = "Gemini sent a reply the app couldn't read."


class GeminiProvider:
    name = "gemini"

    def __init__(self, model: str, api_key: str, *, client: Any | None = None) -> None:
        register_secret(api_key)
        self.model = model
        if client is None:
            client = _sdk_client(api_key)
        self._client = client

    def capabilities(self) -> Capabilities:
        return capabilities_for(self.name, self.model)

    def stream(self, req: AIRequest) -> Generator[StreamEvent, None, None]:
        kwargs = build_config(self.model, req)
        texts: list[str] = []
        citations: dict[str, Citation] = {}  # by URL, in the order first seen
        queries: Counter[str] = Counter()  # the web searches run (_add_sources)
        usage: types.GenerateContentResponseUsageMetadata | None = None
        truncated = False
        try:
            # The SDK's stream is a generator; closing it, by any way out of the `with`,
            # closes the HTTP response under it.
            stream = self._client.models.generate_content_stream(model=self.model, **kwargs)
            with closing(stream) as chunks:
                for chunk in chunks:
                    if chunk.prompt_feedback is not None and chunk.prompt_feedback.block_reason:
                        raise AIError(DECLINED)
                    if chunk.usage_metadata is not None:
                        usage = chunk.usage_metadata  # each one is the running total
                    if not chunk.candidates:
                        continue
                    candidate = chunk.candidates[0]
                    for text in _texts(candidate):
                        texts.append(text)
                        yield TextDelta(text)
                    _add_sources(candidate.grounding_metadata, citations, queries)
                    if candidate.finish_reason in _FILTERED:
                        raise AIError(DECLINED)
                    if candidate.finish_reason == types.FinishReason.MAX_TOKENS:
                        truncated = True
        except _SDK_ERRORS as error:
            raise _mapped(error) from None  # its text could carry a key: none of it rides along
        totals = _usage(usage, searches=queries.total())
        reply, sources = "".join(texts), tuple(citations.values())
        yield Done(AIResponse(reply, sources, usage=totals, truncated=truncated))


def _sdk_client(api_key: str) -> genai.Client:
    """An SDK client that sends the learner's key to Google's Gemini API, and nothing from the
    environment.

    google-genai 3.12.0 reads several environment variables that would change where the key
    goes or how it is used. Each is pinned here:
    - GOOGLE_GEMINI_BASE_URL and GOOGLE_GENAI_API_VERSION: the base URL and API version;
    - GOOGLE_GENAI_USE_VERTEXAI and GOOGLE_GENAI_USE_ENTERPRISE, with GOOGLE_CLOUD_PROJECT and
      GOOGLE_CLOUD_LOCATION: Vertex AI in place of the Gemini API (vertexai=False);
    - GOOGLE_API_KEY and GEMINI_API_KEY: read only when no key is given, and one always is;
    - GOOGLE_GENAI_CLIENT_MODE and its replay settings: record or replay every request and
      reply on disk (a DebugConfig with none of them).
    No headers come from the environment: the key goes in the SDK's own x-goog-api-key header.
    Tests pin all of it over a mock transport.

    Unlike the other SDKs, this one has no supported way to leave out the Python version: it
    adds "gl-python/<version>" to its user-agent and x-goog-api-client headers whatever headers
    it is given (append_library_version_headers, google/genai/_api_client.py). So those stay;
    the README says so, and a test pins it.
    """
    return genai.Client(
        api_key=api_key,
        vertexai=False,
        http_options=types.HttpOptions(base_url=API_BASE_URL, api_version=API_VERSION),
        debug_config=DebugConfig(client_mode=None, replays_directory=None, replay_id=None),
    )


def build_config(model: str, req: AIRequest) -> dict:
    """The keyword arguments for `models.generate_content_stream` with this model, but the
    model itself.

    No function is declared, so the SDK's automatic function calling is turned off: it would
    have nothing to call, and the stream is then a single request.
    """
    search = [types.Tool(google_search=types.GoogleSearch())] if req.web_search else None
    thinking = None
    if model in _MEDIUM_THINKING:
        thinking = types.ThinkingConfig(thinking_level=types.ThinkingLevel.MEDIUM)
    config = types.GenerateContentConfig(
        system_instruction=req.system,
        max_output_tokens=req.max_tokens,
        tools=search,
        thinking_config=thinking,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    return {"contents": _contents(req), "config": config}


def _contents(req: AIRequest) -> list[types.Content]:
    """Each message as a text part; the attachments go first in the last user message."""
    last_user = max(
        (i for i, message in enumerate(req.messages) if message.role == "user"), default=None
    )
    contents = []
    for i, message in enumerate(req.messages):
        parts = [_attachment_part(a) for a in req.attachments] if i == last_user else []
        parts.append(types.Part.from_text(text=message.text))
        contents.append(types.Content(role=_ROLES[message.role], parts=parts))
    return contents


def _attachment_part(attachment: Attachment) -> types.Part:
    """An image or PDF, inline: the SDK takes the bytes and encodes them itself."""
    return types.Part.from_bytes(data=attachment.data(), mime_type=attachment.media_type)


def _texts(candidate: types.Candidate) -> list[str]:
    """The text parts; thought summaries, should a model send them, aren't for the learner."""
    if candidate.content is None or not candidate.content.parts:
        return []
    return [part.text for part in candidate.content.parts if part.text and not part.thought]


def _add_sources(
    metadata: types.GroundingMetadata | None,
    citations: dict[str, Citation],
    queries: Counter[str],
) -> None:
    """Add the web pages the reply was grounded on, and the searches run, to those seen.

    Grounding is billed for each search query the model runs, not for each request
    (https://aistudio.google.com/docs/pricing, as read on 2026-12-22). So each query in
    web_search_queries counts: a query listed twice in one chunk's metadata is two searches, but a
    later chunk listing it again repeats it, so the most times any one chunk lists a query is what
    counts (a Counter union). The reply holds no billed count, and Google says the billed queries
    can be more than those listed.
    """
    if metadata is None:
        return
    for grounding_chunk in metadata.grounding_chunks or ():
        web = grounding_chunk.web
        if web is not None and web.uri:
            citations.setdefault(web.uri, Citation(web.uri, web.title or None))
    queries |= Counter(metadata.web_search_queries or ())


def _usage(usage: types.GenerateContentResponseUsageMetadata | None, *, searches: int) -> Usage:
    """Tokens in and out, and the web searches the grounding metadata names.

    Out is the reply's candidates token count plus its thoughts_token_count: Gemini counts
    thinking tokens apart, and bills them as output.
    """
    if usage is None:
        return Usage(web_searches=searches)
    return Usage(
        input_tokens=usage.prompt_token_count or 0,
        output_tokens=(usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0),
        web_searches=searches,
    )


def _mapped(error: Exception) -> AIError:
    """The SDK's error as one of ours, with nothing unredacted from the provider in it."""
    if isinstance(error, httpx2.TransportError | httpx2.TooManyRedirects):  # timeouts too
        return ConnectionFailed("Couldn't reach Gemini.")
    # The raw body, a proxy's page say, or the data that didn't fit: none of it rides along.
    readable = (genai_errors.UnknownApiResponseError, httpx2.RequestError, pydantic.ValidationError)
    if isinstance(error, readable):
        return AIError(_UNREADABLE)
    if isinstance(error, genai_errors.ClientError):
        if error.code in (401, 403) or _reason(error) == "API_KEY_INVALID":
            return AuthError("Gemini rejected the key.", hint="Run `practice setup`.")
        if error.code == 429:
            return RateLimitError("Gemini is rate-limiting requests; try again in a minute.")
    return AIError(redact(str(error)))


def _reason(error: genai_errors.APIError) -> str | None:
    """The reason in Google's error details, such as API_KEY_INVALID: how the Gemini API
    answers a key that isn't valid, with a 400."""
    body = error.details.get("error") if isinstance(error.details, dict) else None
    details = body.get("details") if isinstance(body, dict) else None
    for detail in details if isinstance(details, list) else ():
        if isinstance(detail, dict) and isinstance(detail.get("reason"), str):
            return detail["reason"]
    return None
