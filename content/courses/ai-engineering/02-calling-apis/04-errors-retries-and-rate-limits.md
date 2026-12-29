# Errors, retries and rate limits

## Which errors to retry

An error response has an HTTP status and a JSON body with a type and a
message. Ask one question: could the same request succeed later?

- **No, so fix it instead:** 400 (an invalid request, such as a prompt too
  long for the context window), 401 (a wrong or revoked key), 403
  (no permission), 404 (a wrong model name or path) and 413 (a body that is
  too large). Sending these again wastes time and quota.
- **Yes, after a wait:** 429 (rate limited), 408 (request timeout), and 500
  and the other 5xx errors, including an overloaded service: 503 at OpenAI
  and Google, 529 at Anthropic. Dropped connections and client timeouts
  belong here too.

The three providers draw the line in about the same place, with two
refinements:

- **Not every 429 clears.** A spend cap or a used-up quota can also return
  429, often with no `Retry-After`, and retrying won't fix it. Some
  providers use 400 or 402 for billing limits instead. Read the error's
  code, and cap retries so that such errors fail fast.
- **Follow the server's hints.** `Retry-After` gives the seconds to wait
  (HTTP also allows a date there), and OpenAI adds `retry-after-ms`. The
  OpenAI and Anthropic SDKs also obey an `x-should-retry` header over the
  status code.

## Backoff with jitter

Retrying at once mostly fails again, adding load to a struggling service.
Wait longer after each failure, doubling up to a cap (exponential backoff),
and pick each wait at random below that cap (jitter). Without jitter,
clients that failed together retry together, in waves; full jitter spreads
them out, as Marc Brooker's AWS article shows.

```python
import random


def backoff(retry, base=0.5, cap=8.0, rng=random):
    """Seconds to wait before retry 1, 2, 3...: full jitter."""
    return rng.random() * min(cap, base * 2 ** (retry - 1))
```

Then bound the whole thing:

- **Limit the attempts,** and for a user who is waiting, set an overall
  deadline, then stop and tell them.
- **Retry in one layer only.** As of December 2026 the official Python SDKs
  already retry by default: OpenAI's and Anthropic's twice, Google's up to
  four times. Wrap one in your own loop of three attempts, inside a job
  queue that runs a failed job three times, and one call can become 27
  requests: attempts multiply across layers, as Google's SRE book warns.
  Turn the SDK's retries off, or don't add your own.

## Rate limits

Providers cap requests and tokens per minute for each organisation or
project. As of December 2026, some split tokens into input and output
(Anthropic's RPM, ITPM and OTPM) or add daily limits (OpenAI's RPD and TPD),
and limits rise with your usage tier. Responses carry headers that show what
is left, such as `x-ratelimit-remaining-tokens` at OpenAI and the
`anthropic-ratelimit-*` family at Anthropic. The details differ: Anthropic
doesn't count input read from its prompt cache towards ITPM, while OpenAI
warns that an output limit set far higher than needed can trigger rate limit
errors.

To stay inside the limits:

- **Throttle on your side.** Cap how many requests run at once and pace
  them, for example with a token bucket, rather than using 429s as a
  brake.
- **Ramp up gently.** A sudden burst can be refused even below your limit:
  Anthropic has ramp limits, and OpenAI returns a "slow down" 429 when
  traffic rises too fast.
- **Move work nobody is waiting for** to a batch API, which has limits
  of its own.
- **Watch the headers,** and slow down before the quota runs out.

Sources: [Anthropic errors](https://platform.claude.com/docs/en/api/errors),
[Anthropic rate limits](https://platform.claude.com/docs/en/api/rate-limits),
[OpenAI error codes](https://developers.openai.com/api/docs/guides/error-codes),
[OpenAI rate limits](https://developers.openai.com/api/docs/guides/rate-limits),
[Gemini troubleshooting](https://aistudio.google.com/docs/troubleshooting),
[Gemini errors](https://aistudio.google.com/docs/api-errors),
[Exponential backoff and jitter](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/),
[Google SRE book on cascading failures](https://sre.google/sre-book/addressing-cascading-failures/).
