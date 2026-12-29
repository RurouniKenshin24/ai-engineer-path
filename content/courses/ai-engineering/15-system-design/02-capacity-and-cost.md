# Capacity and cost

Two numbers can sink a design: the monthly bill and the busiest minute.
Estimate both before writing code, with the arithmetic of topic 1, LLM
fundamentals.

## Four steps

1. **Tokens per call.** Everything sent (system prompt, tool
   definitions, conversation so far, retrieved passages, the user's
   message) and the reply, reasoning included. Check guesses against real
   usage.
2. **Calls per day.** Users, times the share active daily, times
   requests per active user. Count model calls, not user actions: an
   agent makes several calls per question.
3. **Cost.** Each call's input and output tokens times their prices
   (topic 1), with the share the prompt cache serves at the cached price,
   times the calls in a month.
4. **The peak against the limits.** Calls per day divided by 1,440 is
   the average per minute. Multiply by how much busier the busiest minute
   is, then by the tokens per call, and compare with your limits on
   requests and tokens per minute, counting only the tokens each limit
   counts (topic 2, Calling LLM APIs).

An example, with made-up prices of $2, $0.20 and $10 per million tokens
for input, cached input and output: a support assistant for 10,000 users,
30% active daily, asking 3 questions each. Every call sends 4,000
tokens, half of them a fixed prefix the cache serves, and gets 400 back.
The busiest minute runs at 5 times the average:

```python
import math

requests_per_day = 10_000 * 0.30 * 3  # 9,000
# input: 2,000 cached at $0.20, 2,000 uncached at $2; output: 400 at $10
per_call = (2_000 * 0.20 + 2_000 * 2.00 + 400 * 10.00) / 1_000_000
monthly = per_call * requests_per_day * 30  # $2,268; $3,240 uncached
peak_rpm = math.ceil(requests_per_day / 1_440 * 5)  # 32
peak_tpm = peak_rpm * (4_000 + 400)  # 140,800
```

This topic's exercise turns these steps into a small planner.

## When the bill is too high

- **A smaller model** for the easy requests, or one fine-tuned for a
  narrow task (topic 7, Fine-tuning). Within one provider, the largest
  model often costs ten times the smallest or more (topic 1).
- **Fewer tokens:** a trimmed history, fewer passages and shorter
  replies, since output usually costs more per token than input.
- **A stable prefix,** so the cache serves more input (page 3).
- **A batch API** for work nobody is waiting for. As of December 2026,
  OpenAI's Batch API, Anthropic's Message Batches API and the Gemini
  Batch API all charge half the standard price, in return for waiting up
  to 24 hours (a target, at Google), though Anthropic says most batches
  finish within an hour.
- **A cheaper, slower tier** for calls that can wait minutes. As of
  December 2026, the Gemini API's Flex tier is priced like batch work. So
  is OpenAI's Flex processing, which OpenAI is winding down and doesn't
  offer on GPT-6.3 Astra or GPT-6.2 Astra and Sol.

## When the peak doesn't fit

More API keys won't help: a limit belongs to the account, not the key.
As of December 2026, OpenAI applies its model limits to organisations
and projects, Anthropic to the organisation, and Google's Gemini API to
the project. What does help:

- **A higher usage tier or a limit increase,** which all three grant as
  spending or usage history grows.
- **Reserved capacity,** paid busy or not: as of December 2026,
  provisioned throughput on Amazon Bedrock or Google Cloud, hourly or for
  a fixed term.
- **A queue** that spreads the peak over the next minutes (page 3), and
  a batch API, with limits of its own at all three, for work that can
  wait hours.
- **A second provider** to take the overflow (page 4).

Serving an open model yourself (topic 6, Open models and frameworks)
swaps rate limits for GPUs you pay for, busy or idle.

Sources: [OpenAI Batch API](https://developers.openai.com/api/docs/guides/batch),
[Anthropic batches](https://platform.claude.com/docs/en/build-with-claude/batch-processing),
[Gemini Batch API](https://aistudio.google.com/docs/batch-api?generate-content=true),
[Gemini Flex](https://aistudio.google.com/docs/flex-inference?generate-content=true),
[OpenAI Flex](https://developers.openai.com/api/docs/guides/flex-processing),
[OpenAI pricing](https://developers.openai.com/api/docs/pricing),
[OpenAI rate limits](https://developers.openai.com/api/docs/guides/rate-limits),
[Anthropic rate limits](https://platform.claude.com/docs/en/api/rate-limits),
[Gemini rate limits](https://aistudio.google.com/docs/rate-limits?generate-content=true),
[Bedrock Provisioned Throughput](https://docs.aws.amazon.com/bedrock/latest/userguide/prov-throughput.html),
[Google Cloud Provisioned Throughput](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/provisioned-throughput/overview).
