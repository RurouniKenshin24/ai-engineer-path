# Capacity planner

Your team is about to launch a support assistant. Before anyone signs off, two questions need
numbers: what will it cost each month, and will the busiest minute of the day fit inside the
provider's rate limits? Both come from a little arithmetic on things you can estimate before
launch: requests a day, how bursty they are, tokens per request, the price list and the share
of input the provider's prompt cache will serve. In a system design interview you are expected
to do this arithmetic out loud; in a real launch, getting it wrong means a surprise bill or a
wall of 429 errors on the first Monday morning.

## Task

The starter gives you `MINUTES_PER_DAY` (1,440), `DAYS_PER_MONTH` (30) and four frozen
dataclasses. Use them as they are: the tests build the same ones.

- `Traffic(requests_per_day, peak_multiplier, input_tokens, output_tokens)`. The token counts
  are averages per request; output includes any reasoning tokens. `peak_multiplier` is the
  busiest minute's rate divided by the day's average rate per minute. 1.0 means traffic spread
  evenly over 24 hours. Traffic spread evenly over eight office hours would give 3.0, and real
  traffic peaks higher than that.
- `Prices(input, cached_input, output)`: dollars per million tokens.
- `Limits(requests_per_minute, tokens_per_minute)`: the limits the requests share, with input
  and output tokens counted together.
- `Plan(monthly_cost, peak_requests_per_minute, peak_tokens_per_minute, fits,
  limit_multiple)`: the answer.

Write these three functions:

- `monthly_cost(traffic, prices, cache_hit_rate)` returns the cost of a 30-day month in
  dollars.
  - `cache_hit_rate` is the share of each request's input tokens read from the cache, from
    0.0 to 1.0. Those tokens cost `cached_input`; the rest of the input costs `input`. Output
    is never cached and always costs `output`. The cached share of an average need not be a
    whole number of tokens: don't round it.
  - Round the monthly total to the nearest cent with `round(cost, 2)`. Round only the total,
    never a single request's cost, which is often far below a cent.
  - If `cache_hit_rate` is below 0.0 or above 1.0, raise `ValueError`. A caller who passes
    `60` for 60% should find out at once.
- `peak_load(traffic)` returns `(peak requests per minute, peak tokens per minute)`.
  - Peak requests: `requests_per_day / MINUTES_PER_DAY * peak_multiplier`, rounded up to a
    whole request with `math.ceil`. A value that is already whole stays as it is.
  - Peak tokens: that whole number of requests times `input_tokens + output_tokens`. Cached
    input counts too.
- `plan(traffic, prices, limits, cache_hit_rate)` returns a `Plan`:
  - `monthly_cost` and the two peaks, from the functions above.
  - `fits` is `True` when both peaks are at or below their limits. A peak equal to its limit
    fits.
  - `limit_multiple` is how many times the current limits the peaks need: the larger of
    peak requests / `requests_per_minute` and peak tokens / `tokens_per_minute`, each rounded
    up to a whole number. It is 1 when the traffic fits.
  - It raises `ValueError` for a bad `cache_hit_rate`, as `monthly_cost` does.

## Examples

All the prices here are made up, with round numbers.

```python
bot = Traffic(requests_per_day=20_000, peak_multiplier=4.0,
              input_tokens=3_000, output_tokens=300)
prices = Prices(input=1.00, cached_input=0.10, output=5.00)

monthly_cost(bot, prices, 0.0)  # 2700.0: 600,000 requests x $0.0045
monthly_cost(bot, prices, 0.6)  # 1728.0: 1,200 input at $1, 1,800 at $0.10, 300 at $5
monthly_cost(bot, prices, 60)   # raises ValueError

peak_load(bot)  # (56, 184800): 20,000 / 1,440 x 4 = 55.6, so 56; 56 x 3,300 tokens

plan(bot, prices, Limits(500, 200_000), 0.6)
# Plan(monthly_cost=1728.0, peak_requests_per_minute=56,
#      peak_tokens_per_minute=184800, fits=True, limit_multiple=1)
plan(bot, prices, Limits(500, 80_000), 0.6)
# fits=False, limit_multiple=3: 184,800 tokens is 2.31 times 80,000
```

## What the planner leaves out

A real plan checks each provider's own rules. As of December 2026, for example:

- The planner's one combined token limit, counting every token, matches no provider exactly.
  Anthropic counts input and output tokens against separate limits and leaves out input read
  from its cache. The Gemini API's tokens-per-minute limit counts input tokens only, cached
  ones included. Check each real limit against the tokens it counts.
- Some providers charge extra to write a cache entry: Anthropic charges 1.25 times the input
  price for a five-minute entry. This planner ignores that.
- A limit is shared by everything in an organisation or project, so more API keys don't
  raise it: OpenAI applies its model limits to organisations and projects, Anthropic to the
  organisation, and Google's Gemini API to the project. To get a `limit_multiple` of 3 you
  need a higher usage tier or a limit increase, capacity you reserve and pay for, a queue that
  spreads the peak out, or a second provider to take the overflow.
- Limits can be enforced over less than a minute: Anthropic says 60 requests a minute may be
  enforced as 1 a second, so a burst can be refused even when the minute's total fits. A
  sudden rise in traffic can be refused below your limits too, as topic 2, Calling LLM APIs,
  explains.

## Constraints

- `requests_per_day` is from 1 to 100,000,000; `peak_multiplier` is from 1.0 to 100.0.
- `input_tokens` and `output_tokens` are from 0 to 2,000,000; prices are 0 or more.
- Both limits are at least 1.
