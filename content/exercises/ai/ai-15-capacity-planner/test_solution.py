import dataclasses

import pytest
from solution import (
    DAYS_PER_MONTH,
    MINUTES_PER_DAY,
    Limits,
    Plan,
    Prices,
    Traffic,
    monthly_cost,
    peak_load,
    plan,
)

# No model and no network: the planner is arithmetic on numbers you would gather before a
# launch. The prices below are made up, with round numbers, and belong to no provider.

SUPPORT_BOT = Traffic(
    requests_per_day=20_000, peak_multiplier=4.0, input_tokens=3_000, output_tokens=300
)
PRICES = Prices(input=1.00, cached_input=0.10, output=5.00)


def test_constants_are_as_given():
    assert MINUTES_PER_DAY == 1_440, "keep the starter's MINUTES_PER_DAY: the tests use 1,440"
    assert DAYS_PER_MONTH == 30, "keep the starter's DAYS_PER_MONTH: the tests use 30"


# monthly_cost


def test_monthly_cost_without_caching():
    # 600,000 requests a month, each 3,000 x $1 + 300 x $5 per million tokens = $0.0045
    assert monthly_cost(SUPPORT_BOT, PRICES, 0.0) == 2_700.00


def test_cached_input_is_billed_at_the_cached_price():
    # each request: 1,200 uncached input tokens at $1, 1,800 cached at $0.10, 300 output at $5
    assert monthly_cost(SUPPORT_BOT, PRICES, 0.6) == 1_728.00, (
        "a hit rate of 0.6 bills 60% of the input tokens at the cached price"
    )


def test_a_full_hit_rate_bills_all_input_at_the_cached_price():
    # 3,000 x $0.10 + 300 x $5 per million = $0.0018 a request
    assert monthly_cost(SUPPORT_BOT, PRICES, 1.0) == 1_080.00


def test_output_is_never_cached():
    talker = Traffic(
        requests_per_day=1_000, peak_multiplier=1.0, input_tokens=0, output_tokens=2_000
    )
    assert monthly_cost(talker, PRICES, 0.0) == monthly_cost(talker, PRICES, 1.0) == 300.00, (
        "the cache hit rate applies to input tokens only: output is always billed in full"
    )


def test_the_month_has_thirty_days():
    daily = Traffic(
        requests_per_day=1_000, peak_multiplier=1.0, input_tokens=1_000, output_tokens=0
    )
    # 1,000 requests x 1,000 tokens x $1 per million = $1 a day
    assert monthly_cost(daily, PRICES, 0.0) == 30.00


def test_the_monthly_cost_is_rounded_to_the_cent():
    traffic = Traffic(
        requests_per_day=1_234, peak_multiplier=1.0, input_tokens=567, output_tokens=89
    )
    prices = Prices(input=0.25, cached_input=0.025, output=1.25)
    # 1,234 x 30 x (567 x 0.25 + 89 x 1.25) / 1,000,000 = 9.36606 dollars
    assert monthly_cost(traffic, prices, 0.0) == 9.37, (
        "round the dollars to the nearest cent: 9.36606 becomes 9.37"
    )
    # with 70% of the input cached: 6.06008145 dollars
    assert monthly_cost(traffic, prices, 0.7) == 6.06, (
        "round the dollars to the nearest cent: 6.06008145 becomes 6.06"
    )


def test_the_cached_share_of_the_tokens_is_not_rounded():
    odd = Traffic(requests_per_day=20_000, peak_multiplier=1.0, input_tokens=1_001, output_tokens=0)
    prices = Prices(input=3.00, cached_input=0.30, output=5.00)
    # half of 1,001 tokens is 500.5 cached and 500.5 uncached: $0.00165165 a request
    assert monthly_cost(odd, prices, 0.5) == 990.99, (
        "the cached share is an average, so 500.5 tokens is fine: don't round it to 500 or 501"
    )


def test_rounds_only_the_monthly_total():
    tiny = Traffic(requests_per_day=50_000, peak_multiplier=1.0, input_tokens=40, output_tokens=2)
    # each request costs $0.00005, far below a cent; the month costs $75.00
    assert monthly_cost(tiny, PRICES, 0.0) == 75.00, (
        "don't round each request's cost: round once, at the end"
    )


@pytest.mark.parametrize("rate", [-0.01, 1.01, 60.0])
def test_a_hit_rate_outside_zero_to_one_is_refused(rate):
    with pytest.raises(ValueError):
        monthly_cost(SUPPORT_BOT, PRICES, rate)


# peak_load


def test_peak_requests_are_rounded_up_and_tokens_use_the_rounded_rate():
    # 20,000 / 1,440 x 4 = 55.56 requests a minute: 56. Then 56 x 3,300 tokens.
    assert peak_load(SUPPORT_BOT) == (56, 184_800), (
        "round the peak requests up to a whole request, then multiply that whole number by "
        "the tokens per request (183,333 would come from the unrounded rate)"
    )


def test_an_exact_peak_is_not_rounded_up():
    traffic = Traffic(
        requests_per_day=14_400, peak_multiplier=2.5, input_tokens=1_000, output_tokens=200
    )
    # 14,400 / 1,440 = 10 a minute on average; x 2.5 = 25 exactly
    assert peak_load(traffic) == (25, 30_000)


def test_even_a_quiet_service_needs_one_request_a_minute():
    quiet = Traffic(requests_per_day=100, peak_multiplier=1.0, input_tokens=500, output_tokens=100)
    # 100 / 1,440 = 0.07 a minute, rounded up to 1
    assert peak_load(quiet) == (1, 600)


def test_cached_tokens_still_count_towards_the_peak():
    rpm, tpm = peak_load(SUPPORT_BOT)
    assert tpm == rpm * (SUPPORT_BOT.input_tokens + SUPPORT_BOT.output_tokens), (
        "peak tokens count every input and output token, cached or not"
    )


# plan


def test_plan_for_traffic_that_fits():
    limits = Limits(requests_per_minute=500, tokens_per_minute=200_000)
    assert plan(SUPPORT_BOT, PRICES, limits, 0.6) == Plan(
        monthly_cost=1_728.00,
        peak_requests_per_minute=56,
        peak_tokens_per_minute=184_800,
        fits=True,
        limit_multiple=1,
    )


def test_plan_returns_a_plan():
    limits = Limits(requests_per_minute=500, tokens_per_minute=200_000)
    result = plan(SUPPORT_BOT, PRICES, limits, 0.6)
    assert isinstance(result, Plan), "return the starter's Plan dataclass"
    assert dataclasses.is_dataclass(result)


def test_a_peak_exactly_at_the_limits_fits():
    limits = Limits(requests_per_minute=56, tokens_per_minute=184_800)
    result = plan(SUPPORT_BOT, PRICES, limits, 0.6)
    assert (result.fits, result.limit_multiple) == (True, 1), "a peak equal to a limit fits"


def test_one_token_over_does_not_fit():
    limits = Limits(requests_per_minute=56, tokens_per_minute=184_799)
    result = plan(SUPPORT_BOT, PRICES, limits, 0.6)
    assert (result.fits, result.limit_multiple) == (False, 2), (
        "184,800 tokens a minute is over a limit of 184,799: twice the limits would cover it"
    )


def test_tokens_can_break_the_limits_while_requests_fit():
    limits = Limits(requests_per_minute=500, tokens_per_minute=80_000)
    result = plan(SUPPORT_BOT, PRICES, limits, 0.6)
    assert result.fits is False
    assert result.limit_multiple == 3, (
        "184,800 / 80,000 = 2.31 times the token limit: round up to 3"
    )


def test_requests_can_break_the_limits_while_tokens_fit():
    limits = Limits(requests_per_minute=50, tokens_per_minute=200_000)
    result = plan(SUPPORT_BOT, PRICES, limits, 0.6)
    assert result.fits is False, "56 requests a minute is over a limit of 50, so it doesn't fit"
    assert result.limit_multiple == 2, "56 / 50 = 1.12 times the request limit: round up to 2"


def test_the_limit_multiple_covers_both_limits():
    limits = Limits(requests_per_minute=20, tokens_per_minute=150_000)
    result = plan(SUPPORT_BOT, PRICES, limits, 0.6)
    # requests: 56 / 20 = 2.8, so 3 times; tokens: 184,800 / 150,000 = 1.23, so 2 times
    assert (result.fits, result.limit_multiple) == (False, 3), (
        "take the larger of the two multiples, each rounded up"
    )


def test_the_limit_multiple_can_come_from_tokens_when_both_are_over():
    limits = Limits(requests_per_minute=50, tokens_per_minute=60_000)
    result = plan(SUPPORT_BOT, PRICES, limits, 0.6)
    # requests: 56 / 50 = 1.12, so 2 times; tokens: 184,800 / 60,000 = 3.08, so 4 times
    assert (result.fits, result.limit_multiple) == (False, 4), (
        "take the larger of the two multiples, each rounded up, even when requests are over too"
    )


def test_the_cache_lowers_the_cost_but_not_the_peak():
    limits = Limits(requests_per_minute=500, tokens_per_minute=200_000)
    cold = plan(SUPPORT_BOT, PRICES, limits, 0.0)
    warm = plan(SUPPORT_BOT, PRICES, limits, 0.9)
    assert warm.monthly_cost < cold.monthly_cost
    assert (warm.peak_requests_per_minute, warm.peak_tokens_per_minute) == (
        cold.peak_requests_per_minute,
        cold.peak_tokens_per_minute,
    ), "the planner counts cached input towards the token limit"


def test_plan_refuses_a_hit_rate_outside_zero_to_one():
    limits = Limits(requests_per_minute=500, tokens_per_minute=200_000)
    with pytest.raises(ValueError):
        plan(SUPPORT_BOT, PRICES, limits, 40.0)
