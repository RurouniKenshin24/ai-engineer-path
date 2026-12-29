"""What an eval run costs: an estimate before it runs, and the measured cost after."""

from collections.abc import Iterable

from aep.ai.base import Usage
from aep.ai.capabilities import MODEL_PICKS, OTHER_MODEL_PRICES, SEARCH_FEES_PER_1K
from aep.errors import AEPError

# US dollars per million tokens, (input, output): the app's prices for the Claude models setup
# offers and for Opus 5.5 (aep.ai.capabilities, checked 2026-12-22 on
# https://platform.claude.com/docs/en/about-claude/pricing).
# Thinking tokens bill as output tokens. No long-context surcharge applies to these models,
# except Haiku 5.5, whose price here is for prompts up to 100,000 tokens (ours are far smaller).
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    pick.model: (pick.input_price, pick.output_price) for pick in MODEL_PICKS["anthropic"]
} | OTHER_MODEL_PRICES["anthropic"]
# Dollars per 1,000 web searches, on top of the tokens: the app's fee for Claude.
WEB_SEARCH_PER_1K = SEARCH_FEES_PER_1K["anthropic"]


def estimate(
    cases: int, *, avg_in: int, avg_out: int, judge_calls_per_case: int, model: str
) -> float:
    """Dollars for `cases` cases at the model's prices.

    Each case makes one tutor call and judge_calls_per_case judge calls; every call averages
    avg_in input tokens and avg_out output tokens.
    """
    input_price, output_price = _prices(model)
    calls = cases * (1 + judge_calls_per_case)
    return calls * (avg_in * input_price + avg_out * output_price) / 1_000_000


def measured_cost(usages: Iterable[Usage], model: str) -> float:
    """Dollars for the calls that reported these usages, at the model's prices."""
    input_price, output_price = _prices(model)
    total = 0.0
    for usage in usages:
        total += (usage.input_tokens * input_price + usage.output_tokens * output_price) / 1e6
        total += usage.web_searches * WEB_SEARCH_PER_1K / 1_000
    return total


def _prices(model: str) -> tuple[float, float]:
    try:
        return PRICES_PER_MTOK[model]
    except KeyError:
        raise AEPError(
            f"No price is known for {model}, so the cost can't be estimated.",
            hint="Add its prices to PRICES_PER_MTOK in evals/cost.py, or use a model listed there.",
        ) from None
