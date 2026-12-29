"""What a prep run or a design review used and cost (aep.ai.usage, render.prep_cost and
render.review_cost)."""

import pytest
from fakes import FakeProvider

from aep import render
from aep.ai.base import AIRequest, AIResponse, Done, Message, Usage
from aep.ai.capabilities import MODEL_PICKS, SEARCH_FEES_PER_1K
from aep.ai.usage import RunCost, UsageRecorder, dollars, run_cost

REQUEST = AIRequest(system="s", messages=(Message("user", "hi"),))


class Metered(FakeProvider):
    """Reports these usages, one per reply, in order."""

    def __init__(self, usages):
        super().__init__(["reply"] * len(usages))
        self.usages = list(usages)

    def stream(self, req):
        for event in super().stream(req):
            if isinstance(event, Done):
                event = Done(AIResponse(event.response.text, usage=self.usages.pop(0)))
            yield event


class Failing(FakeProvider):
    """Starts its reply, then fails before it is done."""

    def stream(self, req):
        yield from ()
        raise RuntimeError("the connection dropped")


def recorded(*usages):
    recorder = UsageRecorder(Metered(usages))
    for _ in usages:
        list(recorder.stream(REQUEST))
    return recorder


def test_the_recorder_counts_every_request_and_keeps_each_replys_usage():
    recorder = recorded(Usage(10, 2, 0), Usage(30, 4, 1))

    assert recorder.requests == 2
    assert recorder.usages == [Usage(10, 2, 0), Usage(30, 4, 1)]


def test_a_run_is_summed_and_priced_at_the_models_list_prices():
    recorder = recorded(Usage(40_000, 9_000, 0), Usage(1_200, 800, 5))

    cost = run_cost("anthropic", "claude-sonnet-5-6", recorder)

    assert cost.usage == Usage(41_200, 9_800, 5)
    # $2 and $10 per million tokens, and $10 per 1,000 searches
    assert cost.dollars == pytest.approx(41_200 * 2 / 1e6 + 9_800 * 10 / 1e6 + 5 * 10 / 1_000)
    assert cost.complete


@pytest.mark.parametrize(
    ("provider", "fee"),
    [("anthropic", 0.01), ("openai", 0.01), ("openrouter", 0.007), ("gemini", 0.014)],
)
def test_each_provider_has_its_own_search_fee(provider, fee):
    pick = MODEL_PICKS[provider][0]
    assert dollars(provider, pick.model, Usage(0, 0, 1)) == pytest.approx(fee)
    assert SEARCH_FEES_PER_1K[provider] == pytest.approx(fee * 1_000)


def test_every_pick_is_priced_as_setup_shows_it():
    for provider, picks in MODEL_PICKS.items():
        for pick in picks:
            usage = Usage(1_000_000, 1_000_000, 0)
            assert dollars(provider, pick.model, usage) == pick.input_price + pick.output_price


def test_a_model_setup_doesnt_offer_is_priced_if_the_app_knows_its_price():
    assert dollars("anthropic", "claude-opus-5-5", Usage(1_000_000, 1_000_000, 0)) == 24.0


@pytest.mark.parametrize(
    ("provider", "model"),
    [
        ("anthropic", "claude-opus-4-1"),  # a model whose price the app doesn't know
        ("openai", "claude-sonnet-5-6"),  # another provider's
        ("litellm", "my-proxy-model"),  # a proxy's
    ],
)
def test_a_model_with_no_known_price_has_no_dollar_figure(provider, model):
    assert dollars(provider, model, Usage(1_000, 100, 0)) is None


def test_a_reply_that_never_came_back_makes_the_figures_a_lower_bound():
    recorder = recorded(Usage(1_000, 100, 0))
    recorder._provider = Failing([])
    with pytest.raises(RuntimeError):
        list(recorder.stream(REQUEST))

    cost = run_cost("anthropic", "claude-sonnet-5-6", recorder)
    assert recorder.requests == 2 and cost.usage == Usage(1_000, 100, 0)
    assert not cost.complete


def test_a_reply_with_no_input_tokens_counted_makes_the_figures_a_lower_bound():
    cost = run_cost("gemini", "gemini-helium", recorded(Usage(1_000, 100, 0), Usage(0, 0, 2)))

    assert cost.usage == Usage(1_000, 100, 2) and not cost.complete


def test_geminis_searches_are_a_lower_bound_when_it_searched():
    """Google may bill more search queries than the grounding metadata lists."""
    searched = run_cost("gemini", "gemini-helium", recorded(Usage(1_000, 100, 2)))
    unsearched = run_cost("gemini", "gemini-helium", recorded(Usage(1_000, 100, 0)))
    claude = run_cost("anthropic", "claude-sonnet-5-6", recorded(Usage(1_000, 100, 2)))

    assert searched.complete and not searched.searches_complete
    assert unsearched.searches_complete and claude.searches_complete


# --- The line prep prints ---------------------------------------------------------------------


def line(usage, dollars, complete=True, searches_complete=True):
    return render.prep_cost(RunCost(usage, dollars, complete, searches_complete)).plain


def test_the_line_gives_the_usage_and_the_cost_in_cents():
    assert line(Usage(41_200, 9_800, 5), 0.3104) == (
        "This run used 41,200 tokens in and 9,800 out, and 5 web searches: "
        "about $0.31 at list prices."
    )
    assert line(Usage(900, 80, 1), 0.016) == (
        "This run used 900 tokens in and 80 out, and 1 web search: about $0.02 at list prices."
    )
    assert line(Usage(900, 80, 0), 0.0042) == (
        "This run used 900 tokens in and 80 out, and no web searches: "
        "less than $0.01 at list prices."
    )


def test_a_lower_bound_says_at_least_and_rounds_down():
    assert line(Usage(41_200, 9_800, 5), 0.2899999, complete=False) == (
        "This run used at least 41,200 tokens in and 9,800 out, and 5 web searches: "
        "at least $0.28 at list prices."
    )
    assert "at least $0.29 at" in line(Usage(1, 1, 0), 0.29, complete=False)


def test_searches_that_may_run_low_say_at_least_for_them_and_the_cost():
    assert line(Usage(41_200, 9_800, 5), 0.2899999, searches_complete=False) == (
        "This run used 41,200 tokens in and 9,800 out, and at least 5 web searches: "
        "at least $0.28 at list prices."
    )
    assert line(Usage(41_200, 9_800, 5), 0.29, complete=False, searches_complete=False) == (
        "This run used at least 41,200 tokens in and 9,800 out, and 5 web searches: "
        "at least $0.29 at list prices."
    )


def test_without_a_price_the_line_has_no_dollar_figure():
    assert line(Usage(41_200, 9_800, 5), None) == (
        "This run used 41,200 tokens in and 9,800 out, and 5 web searches. "
        "The app doesn't know this model's price, so there's no estimate."
    )


def test_a_provider_that_reports_no_usage_gets_no_figures():
    assert line(Usage(0, 0, 0), 0.0, complete=False) == (
        "Your provider didn't say what this run used, so there's no cost estimate."
    )


def test_a_reviews_line_names_the_review():
    cost = RunCost(Usage(900, 80, 0), 0.0042, complete=True)
    assert render.review_cost(cost).plain == (
        "This review used 900 tokens in and 80 out, and no web searches: "
        "less than $0.01 at list prices."
    )
    assert render.review_cost(RunCost(Usage(0, 0, 0), 0.0, complete=False)).plain == (
        "Your provider didn't say what this review used, so there's no cost estimate."
    )
    assert render.prep_cost(cost).plain.startswith("This run used 900 tokens")  # unchanged
