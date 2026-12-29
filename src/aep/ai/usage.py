"""What a run's requests used, and what that costs at list prices (aep.ai.capabilities)."""

from collections.abc import Generator
from contextlib import closing
from dataclasses import dataclass

from aep.ai.base import AIRequest, Done, Provider, StreamEvent, Usage
from aep.ai.capabilities import (
    SEARCH_FEES_PER_1K,
    SEARCHES_MAY_RUN_LOW,
    Capabilities,
    model_prices,
)


class UsageRecorder:
    """A provider that passes every request to another and keeps each reply's Usage, so the
    total covers every call made, retries included. `practice prep` and the evals use it."""

    def __init__(self, provider: Provider, usages: list[Usage] | None = None) -> None:
        self._provider = provider
        self.usages = [] if usages is None else usages
        self.requests = 0  # every stream started, whether or not its reply came back
        self.name = provider.name
        self.model = provider.model

    def capabilities(self) -> Capabilities:
        return self._provider.capabilities()

    def stream(self, req: AIRequest) -> Generator[StreamEvent, None, None]:
        self.requests += 1
        # closing: a caller that closes this stream early closes the provider's too.
        with closing(self._provider.stream(req)) as events:
            for event in events:
                if isinstance(event, Done):
                    self.usages.append(event.response.usage)
                yield event


@dataclass(frozen=True)
class RunCost:
    """A run's usage summed over its requests, and its cost at list prices."""

    usage: Usage
    dollars: float | None  # None when the model's price isn't known
    complete: bool  # False when a request's usage is unknown, so these are lower bounds
    searches_complete: bool = True  # False when the provider may bill more searches than this


def run_cost(provider: str, model: str, recorder: UsageRecorder) -> RunCost:
    """What the recorded requests used and cost. A request whose reply never came back, or
    came back with no input tokens counted (every request has some), has unknown usage. A
    provider in SEARCHES_MAY_RUN_LOW may bill more searches than its replies list, so when it
    searched, the searches and the cost are lower bounds."""
    usages = recorder.usages
    total = Usage(
        sum(usage.input_tokens for usage in usages),
        sum(usage.output_tokens for usage in usages),
        sum(usage.web_searches for usage in usages),
    )
    complete = recorder.requests == len(usages) and all(u.input_tokens > 0 for u in usages)
    searches_complete = not (provider in SEARCHES_MAY_RUN_LOW and total.web_searches)
    return RunCost(total, dollars(provider, model, total), complete, searches_complete)


def dollars(provider: str, model: str, usage: Usage) -> float | None:
    """The usage's cost in US dollars at the model's list prices and the provider's search
    fee, or None if either isn't known (a search fee is needed only when it searched)."""
    prices = model_prices(provider, model)
    fee = SEARCH_FEES_PER_1K.get(provider)
    if prices is None or (fee is None and usage.web_searches):
        return None
    input_price, output_price = prices
    tokens = (usage.input_tokens * input_price + usage.output_tokens * output_price) / 1e6
    return tokens + usage.web_searches * (fee or 0.0) / 1_000
