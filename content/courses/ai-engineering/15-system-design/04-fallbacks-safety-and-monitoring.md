# Fallbacks, safety and monitoring

## Fallbacks

Retries (topic 2, Calling LLM APIs) get past a brief error. A fallback
covers the rest: an outage, a model that stays overloaded, a limit you
can't raise in time. List the options in order:

1. The same model in another region or deployment.
2. Another model from the same provider.
3. A model from another provider.
4. A reduced service: a cached answer, search results without a written
   answer, "we'll email you when it's done", or a person.

Switching is never free, and the same model elsewhere avoids only the
first of these costs:

- **Another model needs its own prompt.** A prompt tuned for one model
  can behave differently on another, tool-call and structured-output
  formats differ (topic 4, Structured output and tool use), and so do
  token counts (topic 1, LLM fundamentals). Keep a prompt per model
  behind one interface, and run your evaluation set on every fallback
  before you need it (topic 14, Evals and LLMOps).
- **The cache starts cold,** so the first requests after a switch cost
  more and start answering later.
- **The data rules must allow it:** each fallback's terms and region
  need the same review as the first option's.

Decide when to switch with a circuit breaker: after too many failures in
a short window, stop calling that option for a while, then let a trial
request through to test it. Gateways do part of this: as of December
2026, LiteLLM's proxy and OpenRouter both try a list of models in order
when a call fails, and LiteLLM can rest a failing deployment for a set
time.

```python
def first_answer(request, options, retryable):
    """Try each healthy option in order; return the first reply."""
    errors = []
    for option in options:
        if not option.healthy():  # its circuit is open: skip it
            continue
        try:
            reply = option.call(request)
        except Exception as error:
            if not retryable(error):
                raise  # a bad request: fix it, don't fail over
            option.record_failure(error)
            errors.append(error)
        else:
            option.record_success()  # a half-open circuit closes
            return reply
    raise RuntimeError(f"no option answered: {errors or 'none healthy'}")
```

## Safety and privacy

- **Treat all text the model reads or writes as untrusted.** Documents,
  emails and tool results can carry instructions (topic 3, Prompt
  engineering), so limit what a fooled model can do: give tools the
  least access they need, take the user and tenant from the session,
  never from the model (topic 9, Vector databases), and ask a person
  before anything that sends, pays or deletes (topic 12, Agent
  harnesses). The 2026 OWASP Top 10 for LLM Applications puts prompt
  injection, sensitive information disclosure and excessive agency at
  the top.
- **Send and keep less data.** Redact personal data before it reaches
  the model, and know each provider's retention and training terms
  (topic 5, Multimodal input). For data that must stay in a region: as
  of December 2026, Anthropic's API can keep inference in the US on
  Claude 4.6 and later models for 1.1 times the price, and OpenAI offers
  data residency in several regions to eligible projects, for 10% more
  on models released on or after March 5, 2026.
- **Cap consumption.** Per-user quotas, output limits and an agent's
  step budget stop one user, or one looping run, spending the month's
  budget.

## Monitoring

Give each request a trace ID that runs through every step (topic 14),
and watch:

- **Latency:** time to first token and total time, at the median and
  95th percentile, per step.
- **Errors by kind:** 429s, 5xx errors, timeouts, fallbacks taken,
  refusals and replies that fail validation.
- **Tokens and cost** per request, feature and tenant, and the cache hit
  rate.
- **Quality:** ratings, hand-offs to people, answers without citations,
  and a sample of live traffic scored with your evals.

Alert on cost per hour, error rates and a falling cache hit rate. Logs
hold prompts and replies: redact them, limit access and delete them on a
schedule.

Sources: [LiteLLM reliability](https://docs.litellm.ai/docs/proxy/reliability),
[OpenRouter model fallbacks](https://openrouter.ai/docs/guides/routing/model-fallbacks),
[Fowler, Circuit breaker](https://martinfowler.com/bliki/CircuitBreaker.html),
[OWASP Top 10 for LLMs 2026](https://genai.owasp.org/top-10-for-llm-applications-2026/),
[Anthropic data residency](https://platform.claude.com/docs/en/manage-claude/data-residency),
[OpenAI data residency](https://developers.openai.com/api/docs/guides/data-residency).
