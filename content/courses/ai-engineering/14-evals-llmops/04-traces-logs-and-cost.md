# Traces, logs and cost

Evals show how the system does on your cases. Only what you record in
production shows how it does on everyone else's.

## Traces

A trace records one request from end to end as a tree of spans: each model
call, retrieval, tool call and guardrail, with its inputs, outputs, timing
and errors. When an answer is wrong, the trace shows where, such as a
passage never retrieved or a tool error the model ignored (topic 11,
Agents). For each model call, record:

- the model snapshot, its settings, and the prompt's id and version;
- input, cached and output tokens, from the usage the response reports
  (topic 2, Calling LLM APIs);
- time to first token and total time;
- the stop reason, any retries, and which model finally answered;
- the request ID, the feature, and the user or tenant.

OpenTelemetry, the open standard for traces, has semantic conventions for
generative AI: shared names for attributes such as the model and token
counts. As of December 2026 they are marked Development, so expect names
to change. Tracing tools as of December 2026 include Langfuse and Arize
Phoenix, which you can host yourself, and LangSmith, mostly used as a
hosted service.

## Logs are data too

Prompts and replies hold whatever users typed and whatever retrieval
found. OWASP's 2026 Top 10 for LLM applications lists logs and telemetry
among the channels for sensitive information disclosure, and notes that
observability platforms log full prompts and replies by default. Redact
personal data before it leaves your app, limit who can read traces and
how long they are kept, and keep keys out (topic 2).

## Cost

Price each call from its usage and a dated price list (topic 1, LLM
fundamentals), and sum each trace. Map every provider's usage into one
shape first: as of December 2026, OpenAI counts cached tokens inside its
input total, while Anthropic reports cache reads and writes beside its
`input_tokens`.

```python
PRICES = {  # dollars per million tokens: made-up, dated figures
    "input": 1.00, "cache_read": 0.10, "cache_write": 1.25,
    "output": 5.00,
}


def call_cost(tokens, prices=PRICES):
    """Dollars for one call. tokens has the same keys as prices;
    "input" counts only uncached input, and "output" includes
    any reasoning tokens."""
    return sum(n * prices[kind] for kind, n in tokens.items()) / 1e6
```

Group the totals by feature, customer and prompt version: a new version
that doubles the output doubles the bill even if its pass rate holds.
Watch latency the same way, at the median and the 95th percentile (topic
1). Set budgets and alerts per key or project, and cap tokens, steps and
spend per request: OWASP's list includes unbounded consumption, such as
"denial of wallet" attacks on your bill.

## Online evals

Run code graders on every reply and a judge on a sample, and chart the
pass rates per tag over time next to user signals such as thumbs-down,
retries and hand-offs to a person. Read the failures, and turn them into
dataset cases (page 1).

## Caching and fallbacks

- **Prompt caching** (topic 1): track the share of input read from the
  cache. A template edit that moves a changing value earlier can turn hits
  into misses and raise the bill without changing an answer.
- **Response caching** stores whole replies keyed on the request. Put the
  model, prompt version and settings in the key, and never share an entry
  between users whose data differs. A semantic cache matches questions by
  embedding similarity (topic 8, Embeddings and semantic search), so it
  can answer "cancel my order" with the reply stored for "don't cancel my
  order": evaluate it like any other component.
- **Fallbacks** (topic 2, and topic 6, Open models and frameworks): log
  which model answered, run every fallback model through the same evals,
  and alert when the fallback rate jumps.

Sources: [OpenTelemetry GenAI conventions](https://github.com/open-telemetry/semantic-conventions-genai),
[Langfuse](https://langfuse.com/docs),
[Arize Phoenix](https://arize.com/docs/phoenix),
[LangSmith](https://docs.langchain.com/langsmith/observability),
[OWASP LLM02:2026](https://genai.owasp.org/llm2026/llm022026-sensitive-information-disclosure/),
[OWASP LLM06:2026](https://genai.owasp.org/llm2026/llm062026-unbounded-consumption/),
[OpenAI prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching),
[Anthropic prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching).
