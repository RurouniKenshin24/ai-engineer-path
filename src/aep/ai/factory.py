"""Build the configured provider, and ask it through the app context.

A provider's SDK and adapter are imported only when it is used, so the SDKs can stay
optional extras. The key goes only to the adapter for the provider it was found for.
"""

from __future__ import annotations

import importlib
import os
from collections.abc import Iterator, Mapping
from contextlib import closing
from dataclasses import replace
from types import ModuleType
from typing import TYPE_CHECKING

from aep.ai.base import (
    AIRequest,
    AIResponse,
    Done,
    MissingExtraError,
    Provider,
    StreamEvent,
    drain,
)
from aep.ai.fallbacks import apply_fallbacks
from aep.ai.keys import KEY_ENV_VARS, find_key
from aep.config import RUNTIME_LABELS, AppConfig
from aep.errors import NotConfiguredError

if TYPE_CHECKING:
    from aep.app import AppContext

# provider: (SDK module, the package it comes in, adapter module, extra)
_OPENAI = ("openai", "openai", "aep.ai.openai_adapter", "openai")
_ADAPTERS = {
    "anthropic": ("anthropic", "anthropic", "aep.ai.anthropic_adapter", "anthropic"),
    "openai": _OPENAI,
    "openrouter": _OPENAI,
    "gemini": ("google.genai", "google-genai", "aep.ai.gemini_adapter", "gemini"),
    "litellm": _OPENAI,
}


def get_provider(cfg: AppConfig | None, *, env: Mapping[str, str] = os.environ) -> Provider:
    """The provider the config names, holding its key.

    Raises NotConfiguredError without a config, a known provider or a key, and
    MissingExtraError when the provider's library can't be imported.
    """
    if cfg is None:
        raise NotConfiguredError("AI isn't set up yet.", hint="Run `practice setup`.")
    name = cfg.provider
    if name not in _ADAPTERS:
        raise NotConfiguredError(f"Unknown provider {name!r}.", hint="Run `practice setup`.")
    # With no base URL the OpenAI SDK would send the proxy's key to api.openai.com.
    if name == "litellm" and not cfg.base_url:
        raise NotConfiguredError(
            "No base URL is set for the litellm provider.",
            hint="Run `practice setup`, or set AEP_BASE_URL.",
        )
    found = find_key(name, env=env)
    if found is None:
        raise NotConfiguredError(
            f"No {RUNTIME_LABELS[name]} key found.",
            hint=f"Run `practice setup`, or set {KEY_ENV_VARS[name]}.",
        )
    return _build(cfg, found[0], _adapter(name))


def build_provider(ctx: AppContext) -> Provider:
    """The provider ctx.config names (ctx.provider_factory builds it, in tests).

    Building it first lets a caller fail on a missing setup before it asks or runs anything.
    """
    return (ctx.provider_factory or get_provider)(ctx.config)


def ask_provider(
    ctx: AppContext, req: AIRequest, *, provider: Provider | None = None
) -> Iterator[StreamEvent]:
    """Stream the configured provider's answer, with fallbacks for what it can't take.

    The notes on those fallbacks come first in the Done response's notes. Pass the provider
    if build_provider has already built it.
    """
    provider = provider or build_provider(ctx)
    label = RUNTIME_LABELS.get(provider.name, provider.name)
    req, notes = apply_fallbacks(req, provider.capabilities(), label=label)
    with closing(provider.stream(req)) as events:
        for event in events:
            if isinstance(event, Done):
                event = Done(replace(event.response, notes=notes + event.response.notes))
            yield event


def ask_complete(
    ctx: AppContext, req: AIRequest, *, provider: Provider | None = None
) -> AIResponse:
    return drain(ask_provider(ctx, req, provider=provider))


def _adapter(name: str) -> ModuleType:
    sdk, package, adapter, extra = _ADAPTERS[name]
    try:
        # The SDK by name first: an adapter imported earlier wouldn't notice it is missing.
        importlib.import_module(sdk)
        return importlib.import_module(adapter)
    except ModuleNotFoundError as error:
        if not _is_missing_extra(error.name, sdk, adapter):
            raise  # a bug in the adapter's own imports shows as itself
        raise MissingExtraError(
            f"The {package} library isn't installed.", hint=f"Run: uv sync --extra {extra}"
        ) from error


def _is_missing_extra(missing: str | None, sdk: str, adapter: str) -> bool:
    """The module that wasn't found is the SDK, a package it is in (google for google.genai),
    a module in it, or the adapter."""
    if missing is None:
        return False
    holds_the_sdk = sdk.startswith(missing + ".")  # google, for google.genai
    in_the_sdk = missing.startswith(sdk + ".")  # anthropic.types, say
    return missing in (sdk, adapter) or holds_the_sdk or in_the_sdk


def _build(cfg: AppConfig, key: str, adapter: ModuleType) -> Provider:
    match cfg.provider:
        case "anthropic":
            return adapter.AnthropicProvider(cfg.model, key)
        case "openai":
            return adapter.OpenAIResponsesProvider(cfg.model, key)
        case "openrouter":
            return adapter.OpenAICompatProvider(
                "openrouter", cfg.model, key, base_url=adapter.OPENROUTER_BASE_URL
            )
        case "litellm":
            return adapter.OpenAICompatProvider("litellm", cfg.model, key, base_url=cfg.base_url)
        case "gemini":
            return adapter.GeminiProvider(cfg.model, key)
        case _:  # a provider in _ADAPTERS that isn't built here: a bug, so it fails loudly
            raise ValueError(f"No adapter is built for the provider {cfg.provider!r}.")
