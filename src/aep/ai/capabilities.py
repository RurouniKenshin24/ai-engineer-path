"""What each provider offers: the models setup offers, the one it starts with, the models above
the app's cap, and what a request may hold."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Capabilities:
    images: bool | None  # None = unknown
    pdf: bool | None
    web_search: bool | None


@dataclass(frozen=True)
class ModelPick:
    """A model setup offers, at its price in US dollars per million tokens."""

    tier: str  # "Budget", "Lower cost", "Default" or "Premium"
    model: str
    input_price: float
    output_price: float
    note: str = ""  # what the price or the access depends on, shown beside it in setup


DEFAULT_TIER = "Default"

# The web budget of one request with web search on: the Claude adapter caps its tools at these
# (WEB_SEARCH_TOOL and WEB_FETCH_TOOL, ai/anthropic_adapter.py), and the research prompt
# tells every model them (prep/research.py). Here, not in the adapter, so prep reads them
# without the anthropic SDK. A fetched page's text is billed as input tokens, hence its cap.
WEB_SEARCH_LIMIT = 5
PAGE_READ_LIMIT = 3
PAGE_READ_MAX_TOKENS = 20_000

# The defaults are mid-priced models, cheaper than the premium ones, so the tutor costs less to
# run, with a budget and a premium pick beside each; setup takes any other model typed in. The
# app uses nothing above each provider's Opus level, so OpenAI and OpenRouter have no Premium
# pick and a name above the cap is refused (above_model_cap). Prices checked on 2026-12-22 on
# the providers' own pages:
# - Claude: platform.claude.com/docs/en/about-claude/pricing and /docs/en/models/overview;
#   Opus 5.6's retention rule on /docs/en/manage-claude/api-and-data-retention.
# - OpenAI: developers.openai.com/api/docs/pricing and /api/docs/models/<model>.
# - OpenRouter: openrouter.ai/api/v1/models.
# - Gemini: aistudio.google.com/docs/pricing and /docs/models/<model>.
MODEL_PICKS: dict[str, tuple[ModelPick, ...]] = {
    "anthropic": (
        ModelPick("Budget", "claude-haiku-5-5", 0.10, 0.50, "prompts up to 100K tokens"),
        ModelPick(DEFAULT_TIER, "claude-sonnet-5-6", 2, 10),
        ModelPick(
            "Premium",
            "claude-opus-5-6",
            4,
            20,
            "needs 30-day data retention, which standard accounts have",
        ),
    ),
    "openai": (
        ModelPick("Budget", "gpt-6-luna", 0.10, 0.50),
        ModelPick("Lower cost", "gpt-6.1-terra", 1, 5),
        ModelPick(DEFAULT_TIER, "gpt-6.2-sol", 2, 10),
    ),
    "openrouter": (
        ModelPick("Budget", "openai/gpt-6-luna", 0.10, 0.50),
        ModelPick("Lower cost", "openai/gpt-6.1-terra", 1, 5),
        ModelPick(DEFAULT_TIER, "openai/gpt-6.2-sol", 2, 10),
    ),
    "gemini": (
        ModelPick("Budget", "gemini-3.5-flash-lite", 0.30, 2.50),
        ModelPick(DEFAULT_TIER, "gemini-helium", 1.50, 7.50),
        ModelPick("Premium", "gemini-4-carbon", 4, 20, "paid key only"),
    ),
    "litellm": (),  # the proxy decides which models it serves; setup asks for one
}

# Each provider's Default pick; none for a LiteLLM proxy.
DEFAULT_MODELS: dict[str, str] = {
    provider: next((pick.model for pick in picks if pick.tier == DEFAULT_TIER), "")
    for provider, picks in MODEL_PICKS.items()
}

# US dollars per 1,000 web searches, on top of the tokens, at list price; none known for a
# LiteLLM proxy. Sources, each with the date it was read where one is known:
# - Claude: platform.claude.com/docs/en/about-claude/pricing, 2026-12-22 ($10 per 1,000).
# - OpenAI: developers.openai.com/api/docs/pricing ($10 per 1,000; not checked against the page).
# - OpenRouter: the Exa engine, $0.007 a request, OpenRouter's web search docs, 2026-12-25.
# - Gemini: aistudio.google.com/docs/pricing, 2026-12-22: $14 per 1,000 search queries the model
#   runs, after 5,000 free a month shared by every Gemini 3+ model. The free ones aren't taken
#   off, since the app can't know how many are left.
SEARCH_FEES_PER_1K: dict[str, float] = {
    "anthropic": 10.0,
    "openai": 10.0,
    "openrouter": 7.0,
    "gemini": 14.0,
}
# Providers whose replies may list fewer searches than they bill, so a count of them is a lower
# bound: Gemini, whose grounding metadata lists the queries, though Google says the billed
# queries can be more (aistudio.google.com/docs/pricing, 2026-12-22; ai/gemini_adapter.py).
SEARCHES_MAY_RUN_LOW = frozenset({"gemini"})

# US dollars per million tokens, (input, output), for models setup doesn't offer but whose list
# price the app knows: Claude Opus 5.5, platform.claude.com/docs/en/about-claude/pricing,
# 2026-12-22. The evals price it from here too (evals/cost.py).
OTHER_MODEL_PRICES: dict[str, dict[str, tuple[float, float]]] = {
    "anthropic": {"claude-opus-5-5": (4.0, 20.0)},
}


def model_prices(provider: str, model: str) -> tuple[float, float] | None:
    """The model's (input, output) price in US dollars per million tokens, if setup offers it
    for this provider or OTHER_MODEL_PRICES has it; None for any other model, whose price the
    app doesn't know."""
    for pick in MODEL_PICKS.get(provider, ()):
        if pick.model == model:
            return pick.input_price, pick.output_price
    return OTHER_MODEL_PRICES.get(provider, {}).get(model)


# The model families above every provider's Opus level, which the app refuses: Claude Fable and
# Mythos, and OpenAI's Astra.
ABOVE_THE_CAP = frozenset({"fable", "mythos", "astra"})
_NAME_PARTS = re.compile(r"[^a-z0-9]+")


def above_model_cap(model: str) -> bool:
    """Whether the app refuses this model as above its provider's Opus level, for any provider
    (a LiteLLM proxy's too): its name has "fable", "mythos" or "astra" as a whole part, split at
    every run of characters that aren't letters or digits, in any case. So "claude-fable-5-2",
    "openai/gpt-6.3-astra" and "gpt-6.3-astra@2026-11-01" are refused, and a name that only
    contains one of them, such as "castrapolis", isn't."""
    return not ABOVE_THE_CAP.isdisjoint(_NAME_PARTS.split(model.lower()))


def model_cap_message(model: str) -> str:
    """What the learner is told about a model above_model_cap refuses; each place that refuses
    it says what to do instead."""
    return f"The app supports models up to each provider's Opus level, and {model} is above it."


_CAPABILITIES = {
    "anthropic": Capabilities(images=True, pdf=True, web_search=True),
    "openai": Capabilities(images=True, pdf=True, web_search=True),
    # OpenRouter parses PDFs itself; whether images work depends on the model.
    "openrouter": Capabilities(images=None, pdf=True, web_search=True),
    "gemini": Capabilities(images=True, pdf=True, web_search=True),
    # Behind a proxy it depends on the model, which isn't known.
    "litellm": Capabilities(images=None, pdf=False, web_search=False),
}


def capabilities_for(provider: str, model: str) -> Capabilities:
    """What the provider supports. For now no model changes the answer."""
    return _CAPABILITIES[provider]
