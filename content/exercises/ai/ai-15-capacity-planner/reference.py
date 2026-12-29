import math
from dataclasses import dataclass

# Given: the calendar the planner uses, and the shapes of its inputs and its answer. Keep them
# as they are: the tests build these same dataclasses.

MINUTES_PER_DAY = 1_440
DAYS_PER_MONTH = 30  # a planning month, whatever the calendar says


@dataclass(frozen=True)
class Traffic:
    """What one feature sends to a model, on average.

    requests_per_day: model calls on an ordinary day.
    peak_multiplier: the busiest minute's rate divided by the day's average rate per minute
        (1.0 for traffic spread evenly over the day).
    input_tokens: tokens sent with each request: instructions, history, retrieved text and
        the user's message.
    output_tokens: tokens each reply takes, reasoning tokens included.
    """

    requests_per_day: int
    peak_multiplier: float
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class Prices:
    """Dollars per million tokens: input, input read from the provider's cache, output."""

    input: float
    cached_input: float
    output: float


@dataclass(frozen=True)
class Limits:
    """The rate limits the requests share: requests, and input plus output tokens, a minute."""

    requests_per_minute: int
    tokens_per_minute: int


@dataclass(frozen=True)
class Plan:
    """What the planner found.

    monthly_cost: dollars a month, rounded to the nearest cent.
    peak_requests_per_minute, peak_tokens_per_minute: as peak_load returns them.
    fits: whether both peaks are within their limits (a peak equal to its limit fits).
    limit_multiple: how many times the current limits the peaks need, as a whole number:
        1 when they fit.
    """

    monthly_cost: float
    peak_requests_per_minute: int
    peak_tokens_per_minute: int
    fits: bool
    limit_multiple: int


def monthly_cost(traffic: Traffic, prices: Prices, cache_hit_rate: float) -> float:
    """Return what the traffic costs in a DAYS_PER_MONTH month, in dollars.

    cache_hit_rate is the share of each request's input tokens read from the cache, from 0.0
    to 1.0: those tokens cost prices.cached_input, and the rest of the input costs
    prices.input. The cached share is an average, so don't round it to whole tokens. Output
    tokens always cost prices.output. Prices are per million tokens. Round the monthly
    total, and only the total, to the nearest cent with round(cost, 2).

    Raise ValueError if cache_hit_rate is below 0.0 or above 1.0.
    """
    if not 0.0 <= cache_hit_rate <= 1.0:
        raise ValueError(f"cache_hit_rate must be from 0.0 to 1.0, not {cache_hit_rate}")
    cached = traffic.input_tokens * cache_hit_rate
    uncached = traffic.input_tokens - cached
    per_request = (
        uncached * prices.input
        + cached * prices.cached_input
        + traffic.output_tokens * prices.output
    ) / 1_000_000
    return round(per_request * traffic.requests_per_day * DAYS_PER_MONTH, 2)


def peak_load(traffic: Traffic) -> tuple[int, int]:
    """Return (peak requests per minute, peak tokens per minute).

    Peak requests: requests_per_day / MINUTES_PER_DAY * peak_multiplier, rounded up to a
    whole request (math.ceil). Peak tokens: that whole number of requests times input_tokens
    plus output_tokens. Cached input tokens count too.
    """
    requests = math.ceil(traffic.requests_per_day / MINUTES_PER_DAY * traffic.peak_multiplier)
    return requests, requests * (traffic.input_tokens + traffic.output_tokens)


def plan(traffic: Traffic, prices: Prices, limits: Limits, cache_hit_rate: float) -> Plan:
    """Return the Plan for the traffic: its monthly cost, its peaks, and how they meet limits.

    limit_multiple is the larger of peak requests / limits.requests_per_minute and peak
    tokens / limits.tokens_per_minute, each rounded up to a whole number. fits is True when
    both peaks are at or below their limits.

    Raise ValueError as monthly_cost does.
    """
    cost = monthly_cost(traffic, prices, cache_hit_rate)
    requests, tokens = peak_load(traffic)
    multiple = max(
        math.ceil(requests / limits.requests_per_minute),
        math.ceil(tokens / limits.tokens_per_minute),
    )
    return Plan(
        monthly_cost=cost,
        peak_requests_per_minute=requests,
        peak_tokens_per_minute=tokens,
        fits=requests <= limits.requests_per_minute and tokens <= limits.tokens_per_minute,
        limit_multiple=multiple,
    )
