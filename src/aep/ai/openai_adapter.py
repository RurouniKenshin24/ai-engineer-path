"""OpenAI, OpenRouter and a LiteLLM proxy, through the official `openai` SDK (an optional extra).

OpenAI goes through the Responses API. OpenRouter and a LiteLLM proxy speak Chat
Completions, so one adapter serves both, at the base URL it is given. Every request streams;
only the reply's text reaches the learner. A refusal is an AIError; a reply cut short by the
token limit is still a reply, even an empty one, marked truncated.
"""

from collections.abc import Callable, Generator
from typing import Any, Literal
from urllib.parse import urlsplit

import openai
from openai.types.chat.chat_completion_chunk import Choice as ChunkChoice
from openai.types.completion_usage import CompletionUsage
from openai.types.responses import Response

from aep.ai.base import (
    DECLINED,
    SYSTEM_INFO_HEADERS,
    AIError,
    AIRequest,
    AIResponse,
    Attachment,
    AuthError,
    CapabilityError,
    Citation,
    ConnectionFailed,
    Done,
    RateLimitError,
    StreamEvent,
    TextDelta,
    Usage,
)
from aep.ai.capabilities import Capabilities, capabilities_for
from aep.ai.redact import redact, register_secret
from aep.config import RUNTIME_LABELS, is_this_machine

# Pinned, at the SDK's own default: with no base_url the SDK would follow OPENAI_BASE_URL and
# send the key to whatever host that names.
OPENAI_API_BASE_URL = "https://api.openai.com/v1"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
WEB_SEARCH_TOOL = {"type": "web_search"}
# OpenRouter's web search server tool (beta), on the Exa engine: OpenRouter ignores max_results
# with a model's native search, and Exa honours it. At most 5 results, in line with Claude's 5
# searches. OpenRouter's docs (openrouter.ai/docs/guides/features/server-tools/web-search,
# read 2026-12-25) price Exa at $0.007 a request, up to 10 results.
OPENROUTER_WEB_SEARCH = "openrouter:web_search"
OPENROUTER_SEARCH_ENGINE = "exa"
OPENROUTER_MAX_RESULTS = 5

# Each header that describes this machine, as the SDK's `omit`: the client leaves it out.
NO_SYSTEM_INFO: dict[str, Any] = dict.fromkeys(SYSTEM_INFO_HEADERS, openai.omit)

_ENDED_EARLY = "The model's reply ended early."
# Where images are unknown, the request is the probe: these statuses, on a
# request with an image, mean the model didn't take it.
_IMAGE_REFUSED = {
    "litellm": ("The model behind your LiteLLM proxy didn't accept the image.", (400, 422)),
    "openrouter": ("The model you chose on OpenRouter didn't accept the image.", (400, 404, 422)),
}
_IMAGE_HINT = "Choose a vision-capable model with `practice setup`, or paste the text instead."


class OpenAIResponsesProvider:
    name = "openai"

    def __init__(self, model: str, api_key: str, *, client: Any | None = None) -> None:
        register_secret(api_key)
        self.model = model
        if client is None:
            client = _sdk_client(api_key, OPENAI_API_BASE_URL)
        self._client = client

    def capabilities(self) -> Capabilities:
        return capabilities_for(self.name, self.model)

    def stream(self, req: AIRequest) -> Generator[StreamEvent, None, None]:
        params = build_responses_params(self.model, req)
        final: Response | None = None
        try:
            # Leaving the `with`, by any way out, closes the HTTP stream.
            with self._client.responses.create(**params) as events:
                for event in events:
                    if event.type == "response.output_text.delta":
                        yield TextDelta(event.delta)
                    elif event.type in ("response.completed", "response.incomplete"):
                        final = event.response  # incomplete: out of tokens, say; still a reply
                    elif event.type == "response.failed":
                        error = event.response.error
                        if error is None:
                            raise AIError(_ENDED_EARLY)
                        raise _reported(self.name, code=error.code, message=error.message)
                    elif event.type == "error":
                        raise _reported(self.name, code=event.code, message=event.message)
        except openai.OpenAIError as error:
            # Its text could carry a key: none of it rides along.
            raise _mapped(error, self.name) from None
        if final is None:
            raise AIError(_ENDED_EARLY)
        incomplete = final.incomplete_details
        if _refused(final) or (incomplete is not None and incomplete.reason == "content_filter"):
            raise AIError(DECLINED)
        truncated = incomplete is not None and incomplete.reason == "max_output_tokens"
        usage = _response_usage(final)
        yield Done(AIResponse(final.output_text, _sources(final), usage=usage, truncated=truncated))


class OpenAICompatProvider:
    """OpenRouter, or a LiteLLM proxy, through Chat Completions."""

    def __init__(
        self,
        name: Literal["openrouter", "litellm"],
        model: str,
        api_key: str,
        *,
        base_url: str,
        client: Any | None = None,
    ) -> None:
        register_secret(api_key)
        self.name = name
        self.model = model
        # A proxy's address is the learner's own: a failure to reach it names its host.
        self._host = _host(base_url) if name == "litellm" else None
        if client is None:
            client = _sdk_client(api_key, base_url)
        self._client = client

    def capabilities(self) -> Capabilities:
        return capabilities_for(self.name, self.model)

    def stream(self, req: AIRequest) -> Generator[StreamEvent, None, None]:
        params = build_chat_params(self.name, self.model, req)
        label = RUNTIME_LABELS.get(self.name, self.name)
        texts: list[str] = []
        refused = truncated = False
        citations: dict[str, Citation] = {}  # by URL, in the order first seen
        usage = Usage()
        try:
            with self._client.chat.completions.create(**params) as chunks:
                for chunk in chunks:
                    if chunk.usage is not None:  # in whichever chunk carries it
                        usage = _chat_usage(chunk.usage)
                    # OpenRouter's usage chunk repeats the finish_reason: not a second end.
                    for choice in chunk.choices:
                        if choice.delta.content:
                            texts.append(choice.delta.content)
                            yield TextDelta(choice.delta.content)
                        refused = refused or bool(choice.delta.refusal)
                        for citation in _chunk_citations(choice):
                            citations.setdefault(citation.url, citation)
                        if choice.finish_reason == "error":
                            raise AIError(f"{label} stopped the reply with an error.")
                        # A filter stopped it part way: what came isn't the whole reply.
                        refused = refused or choice.finish_reason == "content_filter"
                        truncated = truncated or choice.finish_reason == "length"
        except openai.OpenAIError as error:
            has_image = any(a.kind == "image" for a in req.attachments)
            raise _mapped(error, self.name, host=self._host, has_image=has_image) from None
        if refused:
            raise AIError(DECLINED)
        reply = "".join(texts)
        sources = tuple(citations.values())
        yield Done(AIResponse(reply, sources, usage=usage, truncated=truncated))


def _sdk_client(api_key: str, base_url: str) -> openai.OpenAI:
    """An SDK client that sends the learner's key to base_url, and nothing from the environment
    or about this machine.

    The SDK adds OPENAI_CUSTOM_HEADERS, OPENAI_ORG_ID and OPENAI_PROJECT_ID to every request,
    whatever the host, and an Authorization among the custom headers replaces the key. Which
    credential goes where must not depend on the environment:
    - An explicit Authorization makes the SDK drop the environment's.
    - Organization and project set to None are left out. The admin key, never sent to these
      endpoints, isn't kept either.
    - No public option drops the other custom headers (copy() reads the environment again), so
      the client's own headers become just the Authorization and NO_SYSTEM_INFO, through the
      SDK's private _custom_headers. A test pins it, so an SDK that moves them fails loudly.
    NO_SYSTEM_INFO's `omit` values, in the public default_headers, remove the headers that
    describe this machine.

    A proxy on this machine is reached directly. httpx2 sends plain http through HTTP_PROXY
    and the like, with no exception for localhost, so the key and the learner's code would
    cross the network in clear text. Its client for such an address reads no settings from
    the environment (trust_env=False): no proxy variables, and no SSL_CERT_FILE or .netrc.
    """
    headers = {"Authorization": f"Bearer {api_key}", **NO_SYSTEM_INFO}
    local: dict[str, Any] = {}
    if is_this_machine(base_url):
        local["http_client"] = openai.DefaultHttpxClient(trust_env=False)
    client = openai.OpenAI(api_key=api_key, base_url=base_url, default_headers=headers, **local)
    client.organization = None
    client.project = None
    client.admin_api_key = None
    client._custom_headers = dict(headers)
    return client


def build_responses_params(model: str, req: AIRequest) -> dict:
    """The keyword arguments for `responses.create`: a streamed request OpenAI doesn't store."""
    params: dict[str, Any] = {
        "model": model,
        "instructions": req.system,
        "input": _messages(req, _responses_part, "input_text"),
        "max_output_tokens": req.max_tokens,
        "store": False,
        "stream": True,
    }
    if req.web_search:
        params["tools"] = [dict(WEB_SEARCH_TOOL)]
    return params


def build_chat_params(name: str, model: str, req: AIRequest) -> dict:
    """The keyword arguments for `chat.completions.create`, streamed.

    OpenRouter sends usage in the stream unasked and has deprecated stream_options; a LiteLLM
    proxy is asked for it the way OpenAI's API is. A LiteLLM proxy never gets web search:
    whether the model behind it has any isn't known.
    """
    system = {"role": "system", "content": req.system}
    params: dict[str, Any] = {
        "model": model,
        "messages": [system, *_messages(req, _chat_part, "text")],
        "max_completion_tokens": req.max_tokens,
        "stream": True,
    }
    if name == "litellm":
        params["stream_options"] = {"include_usage": True}
    if req.web_search and name == "openrouter":
        tool = {
            "type": OPENROUTER_WEB_SEARCH,
            "parameters": {
                "engine": OPENROUTER_SEARCH_ENGINE,
                "max_results": OPENROUTER_MAX_RESULTS,
            },
        }
        params["tools"] = [tool]
    return params


def _messages(
    req: AIRequest, part: Callable[[Attachment], dict[str, Any]], text_type: str
) -> list[dict[str, Any]]:
    """Each message with its text as a string. The last user message, when attachments ride on
    it, is a list of parts instead, the attachments first."""
    last_user = max(
        (i for i, message in enumerate(req.messages) if message.role == "user"), default=None
    )
    messages = []
    for i, message in enumerate(req.messages):
        content: str | list[dict[str, Any]] = message.text
        if i == last_user and req.attachments:
            text = {"type": text_type, "text": message.text}
            content = [*(part(a) for a in req.attachments), text]
        messages.append({"role": message.role, "content": content})
    return messages


def _responses_part(attachment: Attachment) -> dict[str, Any]:
    if attachment.kind == "pdf":
        name = attachment.path.name
        return {"type": "input_file", "filename": name, "file_data": _data_url(attachment)}
    return {"type": "input_image", "image_url": _data_url(attachment), "detail": "auto"}


def _chat_part(attachment: Attachment) -> dict[str, Any]:
    if attachment.kind == "pdf":
        file = {"filename": attachment.path.name, "file_data": _data_url(attachment)}
        return {"type": "file", "file": file}
    return {"type": "image_url", "image_url": {"url": _data_url(attachment)}}


def _data_url(attachment: Attachment) -> str:
    return f"data:{attachment.media_type};base64,{attachment.base64()}"


# --- Reading a Responses API reply ---------------------------------------------------------


def _refused(response: Response) -> bool:
    return any(
        part.type == "refusal"
        for item in response.output
        if item.type == "message"
        for part in item.content
    )


def _sources(response: Response) -> tuple[Citation, ...]:
    """The pages the text cites, by URL, in the order first seen."""
    citations: dict[str, Citation] = {}
    for item in response.output:
        if item.type != "message":
            continue
        for part in item.content:
            if part.type != "output_text":
                continue
            for annotation in part.annotations:
                if annotation.type == "url_citation":
                    citation = Citation(annotation.url, annotation.title or None)
                    citations.setdefault(citation.url, citation)
    return tuple(citations.values())


def _response_usage(response: Response) -> Usage:
    """Tokens in and out, and web searches: the billable ones when the reply reports them,
    else its search calls (opening a page isn't a search)."""
    if response.tool_usage is not None:
        searches = response.tool_usage.web_search.num_requests
    else:
        searches = sum(
            1
            for item in response.output
            if item.type == "web_search_call" and item.action.type == "search"
        )
    usage = response.usage
    if usage is None:
        return Usage(web_searches=searches)
    return Usage(usage.input_tokens, usage.output_tokens, searches)


# --- Reading a Chat Completions stream -----------------------------------------------------


def _field(obj: object, name: str) -> Any:
    """A field of an SDK model, declared or extra (as OpenRouter's additions arrive), or of a
    dict (what an extra field holds)."""
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _chunk_citations(choice: ChunkChoice) -> list[Citation]:
    """Citations in a chunk's delta or in a message the chunk carries.

    OpenRouter documents them only on a whole message, so both places are read, in its nested
    shape ({"type": "url_citation", "url_citation": {"url", "title"}}) or a flat one.
    """
    annotations = [
        *(_field(choice.delta, "annotations") or ()),
        *(_field(_field(choice, "message"), "annotations") or ()),
    ]
    citations = []
    for annotation in annotations:
        if _field(annotation, "type") != "url_citation":
            continue
        source = _field(annotation, "url_citation") or annotation
        url, title = _field(source, "url"), _field(source, "title")
        if isinstance(url, str) and url:
            citations.append(Citation(url, title if isinstance(title, str) and title else None))
    return citations


def _chat_usage(usage: CompletionUsage) -> Usage:
    """Tokens in and out, and OpenRouter's count of web searches when it gives one.

    Its server-tool page shows usage.server_tool_use_details.web_search_requests; the
    server_tool_use that Anthropic's API uses is read too, in case a reply comes in that shape.
    """
    searches = _field(_field(usage, "server_tool_use_details"), "web_search_requests")
    if not isinstance(searches, int):
        searches = _field(_field(usage, "server_tool_use"), "web_search_requests")
    searches = searches if isinstance(searches, int) else 0
    return Usage(usage.prompt_tokens or 0, usage.completion_tokens or 0, searches)


# --- Errors --------------------------------------------------------------------------------


def _host(url: str) -> str:
    """The URL's host and port, without user info, path or query string."""
    return urlsplit(url).netloc.rpartition("@")[2]


def _mapped(
    error: openai.OpenAIError, provider: str, *, host: str | None = None, has_image: bool = False
) -> AIError:
    """The SDK's error as one of ours, with nothing unredacted from the provider in it."""
    label = RUNTIME_LABELS.get(provider, provider)
    if isinstance(error, openai.APIConnectionError):  # timeouts too
        where = f" at {host}" if host else ""
        return ConnectionFailed(redact(f"Couldn't reach {label}{where}."))
    if not isinstance(error, openai.APIError):
        return AIError(redact(str(error)))
    status = error.status_code if isinstance(error, openai.APIStatusError) else None
    return _reported(
        provider, status=status, code=error.code, message=str(error), has_image=has_image
    )


def _reported(
    provider: str,
    *,
    status: int | None = None,
    code: str | None = None,
    message: str,
    has_image: bool = False,
) -> AIError:
    """An error the provider reported, by its HTTP status or its code.

    An error inside a stream comes with HTTP 200; OpenRouter gives it a code that is the status
    it would have had (402, say), and it is mapped the same way.
    """
    label = RUNTIME_LABELS.get(provider, provider)
    if status is None and code is not None and code.isdigit():
        status = int(code)
    if status == 401:
        return AuthError(f"{label} rejected the key.", hint="Run `practice setup`.")
    if status == 402 and provider == "openrouter":
        return AIError(
            "Your OpenRouter account is out of credits.",
            hint="Add credits at openrouter.ai, then try again.",
        )
    # A spent OpenAI quota is a 429 as well, but waiting a minute won't lift it: it keeps its
    # own message, below.
    if (status == 429 and code != "insufficient_quota") or code == "rate_limit_exceeded":
        return RateLimitError(f"{label} is rate-limiting requests; try again in a minute.")
    image_refused = _IMAGE_REFUSED.get(provider)
    if has_image and image_refused is not None and status in image_refused[1]:
        # The provider's own words too: the cause may be another, such as a context that
        # is too long.
        said = redact(f"{image_refused[0]} {label} said: {message}")
        return CapabilityError(said, hint=_IMAGE_HINT)
    return AIError(redact(message))
