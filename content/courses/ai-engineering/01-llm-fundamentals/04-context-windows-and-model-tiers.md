# Context windows and model tiers

## The context window

The context window is the largest number of tokens a model can work with in
one request. Everything counts against it: the system prompt, every message,
tool definitions and tool results, images and documents. On most current
models the reply, reasoning tokens included, has to fit in the same window,
and it is also capped by the model's own, much smaller maximum output. Some
models list separate input and output maximums instead. For example, as of
December 2026 Google gives its Gemini 3 and 2.5 models separate input and
output budgets but a single shared window to Gemini 4, so read the model's
own page rather than assume.

Windows have grown quickly. As of December 2026 the current models of
[Anthropic](https://platform.claude.com/docs/en/models/overview),
[OpenAI](https://developers.openai.com/api/docs/models) and
[Google](https://aistudio.google.com/docs/tokens) take about a million
tokens per request. Older models, and models you run on your own hardware,
often take far less, and a local model's usable window is also limited by
memory.

A big window is not a reason to fill it:

- **Cost and speed grow with input.** Each request pays for its whole
  context, and the model has to process all of it before the first output
  token appears.
- **Quality can drop.** Models tend to use information at the start and end
  of a long context better than information in the middle
  ([Liu et al.](https://arxiv.org/abs/2307.03172)), and accuracy generally
  falls as the context grows. Leave out what does not help.
- **Conversations grow every turn.** Chat APIs are usually sent the whole
  history each time, so a long chat pays again for every earlier turn and
  in the end overflows. Apps drop the oldest turns, summarise them, or
  retrieve only the relevant parts. This topic's exercise does the first.

```python
def history_budget(window, max_output, system, new_message):
    """Tokens left for earlier turns once the rest is set aside."""
    return window - max_output - system - new_message
```

## Model tiers

Providers sell their models in families of several sizes. The larger ones
are generally better at hard reasoning, coding and long multi-step tasks.
The smaller ones are faster and far cheaper, and are often good enough for
classification, extraction, routing and short rewrites. The next page shows
examples of the price gap. Many models also let you set how much effort
they spend reasoning, which trades quality against cost and latency within
a single model.

Choose by measurement, not by name or rank on a leaderboard:

1. Build a small set of real cases from your product, each with a way to
   tell a good answer from a bad one.
2. Run a capable model to learn what good looks like.
3. Try smaller tiers and lower reasoning effort, and keep the cheapest
   option that still passes.
4. Compare the cost per completed task, not per token. A cheap model that
   needs retries or human fixes can cost more in the end.
5. Where requests vary, route the easy ones to a small model and the hard
   ones to a larger one.

Tiers shift often: new models arrive, names change and prices move, in
both directions. Keep your test cases, and rerun them when you consider a
switch, rather than trusting what was true last quarter.
