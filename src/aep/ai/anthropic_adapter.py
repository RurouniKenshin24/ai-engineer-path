"""Claude, through the official `anthropic` SDK (an optional extra).

Requests stream with adaptive thinking at the chosen effort; only text reaches the learner.
With web search on, Claude also gets web fetch, to read a page whole.
Models that offer Anthropic's server-side refusal fallback ask for it, so a request that
model's safety classifiers decline can still be answered by the model Anthropic recommends
for that kind of refusal. A refusal that stands is an AIError. A reply cut off at max_tokens,
or at the model's context window, is still a reply, even an empty one, marked truncated.
"""

from collections.abc import Generator
from typing import Any

import anthropic
from anthropic.types import Message as ClaudeMessage
from anthropic.types import Usage as ClaudeUsage
from anthropic.types.beta import BetaMessage, BetaUsage

from aep.ai.base import (
    DECLINED,
    SYSTEM_INFO_HEADERS,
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
from aep.ai.capabilities import (
    PAGE_READ_LIMIT,
    PAGE_READ_MAX_TOKENS,
    WEB_SEARCH_LIMIT,
    Capabilities,
    capabilities_for,
)
from aep.ai.redact import redact, register_secret

# Pinned: the SDK would otherwise follow ANTHROPIC_BASE_URL, even with an explicit key, and
# send the key to whatever host that names.
API_BASE_URL = "https://api.anthropic.com"
WEB_SEARCH_TOOL = {
    "type": "web_search_20260318",
    "name": "web_search",
    "max_uses": WEB_SEARCH_LIMIT,
}
# Its citations stay off, the default: a citation into a fetched page names a document
# index, not a URL, and the pages it read are listed as sources instead. Capped like web
# search: a fetched page's text is billed as input tokens, so at most PAGE_READ_LIMIT pages
# of up to PAGE_READ_MAX_TOKENS each.
WEB_FETCH_TOOL = {
    "type": "web_fetch_20260318",
    "name": "web_fetch",
    "max_uses": PAGE_READ_LIMIT,
    "max_content_tokens": PAGE_READ_MAX_TOKENS,
}
# The models up to Opus level that take the server-side `fallbacks` parameter, as listed on
# platform.claude.com/docs/en/build-with-claude/refusals-and-fallback/reference/fallback-models
# (checked 2026-12-25); Claude Haiku 5.5 has none. "default" lets Anthropic pick the fallback
# model for each refusal category.
FALLBACK_MODELS = frozenset(
    {
        "claude-opus-5-6",
        "claude-opus-5-5",
        "claude-opus-5",
        "claude-sonnet-5-6",
        "claude-sonnet-5-5",
    }
)
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Each header that describes this machine, as the SDK's `omit`: the client leaves it out.
NO_SYSTEM_INFO: dict[str, Any] = dict.fromkeys(SYSTEM_INFO_HEADERS, anthropic.omit)
MAX_CONTINUATIONS = 3  # pause_turn: a long server-side web search, resumed this many times
# The stop reasons of a reply cut off before its end: at max_tokens, or (Claude 4.5 and newer)
# when the generation reaches the model's context window.
CUT_OFF_STOPS = frozenset({"max_tokens", "model_context_window_exceeded"})
# What the API says, with HTTP 400 and invalid_request_error, to an organization or workspace
# without data retention that asks for a model that needs it, as Opus 5.6 does: "In order to
# access this model, your organization or workspace must have data retention enabled."
_NEEDS_RETENTION = "must have data retention enabled"

_Reply = ClaudeMessage | BetaMessage  # beta.messages.stream gives a BetaMessage

_STILL_SEARCHING = (
    f"Claude was still searching after {MAX_CONTINUATIONS} continuations,"
    " so this reply may be incomplete."
)


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self, model: str, api_key: str, *, client: Any | None = None, effort: str = "medium"
    ) -> None:
        register_secret(api_key)
        self.model = model
        self._effort = effort
        if client is None:
            client = _sdk_client(api_key)
        self._client = client

    def capabilities(self) -> Capabilities:
        return capabilities_for(self.name, self.model)

    def stream(self, req: AIRequest) -> Generator[StreamEvent, None, None]:
        params = build_params(self.model, req, effort=self._effort)
        endpoint = self._client.beta.messages if "fallbacks" in params else self._client.messages
        texts: list[str] = []
        citations: dict[str, Citation] = {}  # by URL, in the order first seen
        usage = Usage()
        notes: tuple[str, ...] = ()
        truncated = False
        try:
            for _ in range(1 + MAX_CONTINUATIONS):
                # Leaving the `with`, by any way out, closes the HTTP stream.
                with endpoint.stream(**params) as stream:
                    for text in stream.text_stream:
                        yield TextDelta(text)
                    message = stream.get_final_message()
                if message.stop_reason == "refusal":
                    raise AIError(DECLINED)
                texts += _texts(message)
                for citation in _sources(message):
                    citations.setdefault(citation.url, citation)
                usage = _add_usage(usage, message.usage)
                truncated = message.stop_reason in CUT_OFF_STOPS
                if message.stop_reason != "pause_turn":
                    break
                params = _continued(params, message)
            else:
                notes = (_STILL_SEARCHING,)
        except anthropic.AnthropicError as error:
            # Its text could carry a key: none of it rides along.
            raise _mapped(error, self.model) from None
        reply = "".join(texts)
        yield Done(AIResponse(reply, tuple(citations.values()), notes, usage, truncated))


def _sdk_client(api_key: str) -> anthropic.Anthropic:
    """An SDK client that sends the learner's key to Anthropic, and nothing from the environment
    or about this machine.

    The SDK adds ANTHROPIC_CUSTOM_HEADERS to every request, and an Authorization or x-api-key among
    them would replace or join the key. Which credential goes where must not depend on the
    environment. No public option drops them (copy() reads the environment again), so the client's
    own headers become just NO_SYSTEM_INFO through the SDK's private _custom_headers; the key goes
    in the SDK's own auth headers, in whatever form the SDK uses. NO_SYSTEM_INFO goes in the SDK's
    public default_headers too, where its `omit` values remove the headers that describe this
    machine. Tests pin both, so an SDK that moves them fails loudly.
    """
    client = anthropic.Anthropic(
        api_key=api_key, base_url=API_BASE_URL, default_headers=NO_SYSTEM_INFO
    )
    client._custom_headers = dict(NO_SYSTEM_INFO)
    return client


def build_params(model: str, req: AIRequest, *, effort: str) -> dict:
    """The keyword arguments for `messages.stream` (or `beta.messages.stream`, when they ask
    for the server-side fallback)."""
    params: dict[str, Any] = {
        "model": model,
        "max_tokens": req.max_tokens,
        "system": req.system,
        "messages": _messages(req),
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": effort},
    }
    if req.web_search:
        params["tools"] = [dict(WEB_SEARCH_TOOL), dict(WEB_FETCH_TOOL)]
    if model in FALLBACK_MODELS:
        params["betas"] = [FALLBACK_BETA]
        params["fallbacks"] = "default"
    return params


def _messages(req: AIRequest) -> list[dict[str, Any]]:
    """Each message as text blocks; the attachments go first in the last user message."""
    last_user = max(
        (i for i, message in enumerate(req.messages) if message.role == "user"), default=None
    )
    messages = []
    for i, message in enumerate(req.messages):
        content = [_attachment_block(a) for a in req.attachments] if i == last_user else []
        content.append({"type": "text", "text": message.text})
        messages.append({"role": message.role, "content": content})
    return messages


def _attachment_block(attachment: Attachment) -> dict[str, Any]:
    data = attachment.base64()
    if attachment.kind == "pdf":
        source = {"type": "base64", "media_type": "application/pdf", "data": data}
        return {"type": "document", "source": source}
    source = {"type": "base64", "media_type": attachment.media_type, "data": data}
    return {"type": "image", "source": source}


def _continued(params: dict[str, Any], paused: _Reply) -> dict[str, Any]:
    """The request that resumes a paused turn: the paused content goes back unchanged as the
    assistant's message, and the web search's container is kept so its work isn't lost."""
    resumed = {
        **params,
        "messages": [*params["messages"], {"role": "assistant", "content": paused.content}],
    }
    if paused.container is not None:
        resumed["container"] = paused.container.id
    return resumed


def _texts(message: _Reply) -> list[str]:
    """The text blocks; thinking, tool and fallback blocks aren't for the learner."""
    return [block.text for block in message.content if block.type == "text"]


def _sources(message: _Reply) -> list[Citation]:
    """In the order they appear: the web-search results the text cites, and the pages web
    fetch read (a fetch that failed read nothing)."""
    sources = []
    for block in message.content:
        if block.type == "text":
            sources += [
                Citation(citation.url, citation.title)
                for citation in block.citations or ()
                if citation.type == "web_search_result_location"
            ]
        elif block.type == "web_fetch_tool_result" and block.content.type == "web_fetch_result":
            sources.append(Citation(block.content.url, block.content.content.title))
    return sources


def _add_usage(total: Usage, usage: ClaudeUsage | BetaUsage) -> Usage:
    """Tokens in and out, and web searches when the usage reports them."""
    searches = usage.server_tool_use.web_search_requests if usage.server_tool_use else 0
    return Usage(
        input_tokens=total.input_tokens + usage.input_tokens,
        output_tokens=total.output_tokens + usage.output_tokens,
        web_searches=total.web_searches + searches,
    )


def _mapped(error: anthropic.AnthropicError, model: str) -> AIError:
    """The SDK's error as one of ours, with nothing unredacted from the provider in it."""
    if isinstance(error, anthropic.AuthenticationError):
        return AuthError("Claude rejected the key.", hint="Run `practice setup`.")
    if isinstance(error, anthropic.APIStatusError) and _NEEDS_RETENTION in str(error):
        name = "Claude Opus 5.6" if model == "claude-opus-5-6" else model
        return AIError(
            f"{name} needs 30-day data retention on your Anthropic organization or workspace.",
            hint=(
                "Turn it on there, or choose another model with `practice setup`, such as"
                " claude-opus-5-5 or claude-sonnet-5-6."
            ),
        )
    # The monthly spend cap is a 429 as well, but waiting a minute won't lift it: it keeps its
    # own message, below. An error event inside a stream raises the general class, with the
    # error's type.
    if not isinstance(error, anthropic.EnforcedSpendLimitReachedError) and (
        isinstance(error, anthropic.RateLimitError)
        or (isinstance(error, anthropic.APIStatusError) and error.type == "rate_limit_error")
    ):
        return RateLimitError("Claude is rate-limiting requests; try again in a minute.")
    if isinstance(error, anthropic.APIConnectionError):
        return ConnectionFailed("Couldn't reach Claude.")
    return AIError(redact(str(error)))
