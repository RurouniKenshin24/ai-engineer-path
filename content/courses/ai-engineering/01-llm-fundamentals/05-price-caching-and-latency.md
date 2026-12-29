# Price, caching and latency

## How you are billed

Hosted models are priced per million tokens, with one price for input and
a higher one for output, which is generated a token at a time. In December
2026 price lists, output commonly costs about five times as much as input
per token, though the ratio varies by model. Example list prices as of
December 2026, in dollars per million tokens, input then output:

- **Anthropic:** Claude Haiku 5.5, 0.10 and 0.50 (prompts up to 100,000
  tokens); Claude Fable 5.2, 8 and 40.
- **OpenAI:** gpt-6-luna, 0.10 and 0.50; gpt-6.3-astra, 8 and 40 (standard
  tier, inputs up to 272,000 tokens).
- **Google:** Gemini 3.5 Flash-Lite, 0.30 and 2.50; Gemini Carbon, 4 and
  20.

Within one provider the gap between the smallest and the largest model is
often ten times or more, which is why choosing the tier matters so much.

The cost of one request is its input tokens times the input price plus its
output tokens times the output price, divided by a million. Watch for the
tokens you do not see: the system prompt and tool definitions on every
request, the whole conversation history, retrieved documents, images, and
reasoning tokens, which are billed as output even when they are hidden.
Work that nobody is waiting for can often go through a batch API at about
half the price.

## Prompt caching

Requests often share a long, unchanging start: instructions, tool
definitions, a document, the earlier turns of a chat. Prompt caching lets
the provider reuse the work it did on that prefix, so a later request that
begins with exactly the same tokens costs less and usually starts answering
sooner. The model sees the same prompt either way. The details differ by
provider; as of December 2026:

- OpenAI and Google cache eligible prompts automatically; Anthropic's API
  caches when the request asks it to.
- On their current models, cached input costs a tenth of the normal input
  price or less. Some charge extra to write an entry, for example 1.25
  times the input price.
- Entries expire after minutes or hours without use. Only prompts above a
  minimum length are cached: from about 500 to about 4,000 tokens,
  depending on the provider and the model.

To get hits, put stable content first and anything that changes, such as
the user's question, a timestamp or retrieved results, after it. A single
changed token early in the prompt turns everything after it into a miss.
The usage field of each response reports cached tokens, so you can check.

## Latency

The time a request takes has two parts:

- **Time to first token (TTFT):** the network, any queueing, and the
  prefill, in which the model processes the whole input. It grows with the
  input, and caching cuts it.
- **Generation time:** output tokens arrive one after another, at a rate
  measured in tokens per second. It grows with the output, reasoning tokens
  included.

```python
def total_seconds(ttft_s, output_tokens, tokens_per_s):
    """Rough time until the whole reply has arrived."""
    return ttft_s + output_tokens / tokens_per_s
```

With made-up numbers, half a second to the first token and 50 tokens a
second, a 600-token answer takes 12.5 seconds, nearly all of it spent
writing. So the biggest levers are usually fewer output tokens, a faster
model or tier, lower reasoning effort, and fewer calls made one after
another. Shorter or cached input helps TTFT. Streaming shows tokens as they
arrive: the wait feels shorter, but the total stays the same. Measure TTFT
and total time at the median and at the 95th percentile, because the slow
tail is what users remember.

Prices: [Anthropic](https://platform.claude.com/docs/en/about-claude/pricing),
[OpenAI](https://developers.openai.com/api/docs/pricing),
[Google](https://aistudio.google.com/docs/pricing).
Caching: [Anthropic](https://platform.claude.com/docs/en/build-with-claude/prompt-caching),
[OpenAI](https://developers.openai.com/api/docs/guides/prompt-caching),
[Google](https://aistudio.google.com/docs/caching).
