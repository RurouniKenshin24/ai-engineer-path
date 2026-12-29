# Timeouts, retries and circuit breakers

A dependency that refuses connections fails fast; a slow one is worse.
Requests waiting on it hold threads and connections, and when those run
out the caller fails too, then its callers. The AI engineering course's
topic 2, Calling LLM APIs, applies this page's tools to model providers.

## Timeouts

- **Every network call needs one.** As of December 2026, Python's
  Requests library and gRPC can both wait forever by default, and
  Requests' read timeout limits the gap between bytes, not the whole
  response.
- **Choose it from measurements.** Pick the share of healthy calls you
  can afford to cut off, say 1 in 500, and set the timeout near that
  percentile of the dependency's latency (p99.8), plus a margin.
- **Pass a deadline down.** Give the user's request a budget, say a
  second, and pass the time left to each call, so nobody works on a
  request its caller has abandoned. As of December 2026, gRPC can
  propagate deadlines so.
- **Use client and server timeouts together.** The client's bounds the
  wait; the server's, such as a handler deadline or PostgreSQL's
  `statement_timeout`, bounds the work. With only the first, the server
  works on for nobody; with only the second, a lost reply leaves the
  client hanging. Make the server's slightly shorter, so it gives up
  first and can say so.

Hedge idempotent reads with a long tail: if no reply has come by the
usual 95th percentile, ask another replica and take the first answer.
Only about 5% of requests get a second copy.

## Retries with backoff and jitter

- **Retry only what may succeed later,** such as timeouts, 503 and 429,
  and only idempotent operations (topic 3, Caching and queues). A
  timed-out payment may have gone through; an idempotency key the server
  remembers makes a resend safe.
- **Back off:** retry n waits up to a ceiling of the base wait times
  2^n, capped.
- **Add jitter,** or clients that failed together retry together. Full
  jitter waits a random time between 0 and the ceiling. Equal jitter
  waits half the ceiling plus a random time up to the other half. In an
  AWS simulation, full jitter did slightly less work and finished much
  sooner. Equal jitter keeps at least half of each wait, which suits a
  dependency where an instant retry is sure to fail, such as one that is
  restarting.
- **Budget retries:** a few attempts per request (Google's SRE book
  says up to three), and retries under 10% of each client's requests, so
  an outage adds about a tenth more load instead of multiplying it.

```python
import random


def full_jitter(attempt, base=0.1, cap=10.0, rng=random):
    """Seconds to wait before retry number `attempt` (0, 1, 2, ...)."""
    return rng.uniform(0, min(cap, base * 2**attempt))


def equal_jitter(attempt, base=0.1, cap=10.0, rng=random):
    """The same, but never less than half the ceiling."""
    ceiling = min(cap, base * 2**attempt)
    return ceiling / 2 + rng.uniform(0, ceiling / 2)
```

## Circuit breakers

A breaker wraps calls to one dependency. Closed, it passes calls and
counts failures. When recent failures pass a threshold, it opens: calls
fail at once, and the caller serves a fallback, such as a cached
value. After a cool-down, a trial call tests the dependency.

```text
         failures pass the threshold          cool-down ends
 closed ────────────────────────────► open ──────────────────► half-open
   ▲                                   ▲                           │
   │                                   └──────── trial fails ──────┤
   └──────────────────────── trial succeeds ───────────────────────┘
```

In the diagram, a closed breaker opens when failures pass the
threshold, turns half-open after the cool-down, then closes if the trial
succeeds or opens again if it fails.

Alternatives:

- **Adaptive throttling:** each client refuses some of its own requests
  once they run above about twice what the backend accepts (Google's SRE
  book). It sheds load in proportion, not all at once, so it wins against
  a dependency that is overloaded rather than dead.
- **Bulkheads:** a separate, bounded pool of connections per dependency,
  so one slow dependency exhausts only its own. They win when a service
  calls many.

The AI engineering course's topic 15, System design for LLM apps, shows
a breaker choosing between model providers.

Sources: [Requests, timeouts](https://requests.readthedocs.io/en/latest/user/advanced/#timeouts),
[gRPC deadlines](https://grpc.io/docs/guides/deadlines/),
[PostgreSQL, client connection defaults](https://www.postgresql.org/docs/current/runtime-config-client.html),
[The Tail at Scale](https://research.google/pubs/the-tail-at-scale/),
[Exponential backoff and jitter](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/),
[Timeouts, retries and backoff with jitter](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter),
[Google SRE, handling overload](https://sre.google/sre-book/handling-overload/),
[Fowler, Circuit breaker](https://martinfowler.com/bliki/CircuitBreaker.html).
