# Rate-limiting algorithms

A rate limiter decides, request by request, whether a key has used up its
share. The key is whatever you limit: a user, an API key or an IP
address. Limits guard a service against overload and abuse. This page
compares the algorithms in one process; topic 6, Rate limiter as a
service, shares them across servers, places the limiter and plans for
its store failing.

## Fixed window counter

One counter per key per calendar window, reset at each boundary: the
cheapest design. Its flaw is the boundary.

```text
 limit: 100 requests a minute, counted per calendar minute

  12:00:00            12:00:50    12:01:00    12:01:10            12:02:00
     ├─── window 1 ──────┼───────────┼───────────┼──── window 2 ─────┤
                         └─ 100 sent ┴─ 100 sent ┘
                          200 pass in 20 seconds
```

The timeline, not to scale, shows two one-minute windows. A client sends
100 requests in the last 10 seconds of the first and 100 in the first 10
seconds of the second: each window stays within its limit, yet 200 pass
in 20 seconds.

## Sliding window log

Keep the time of every accepted request. On each request, drop the times
older than the window, and accept if fewer than the limit remain. It is
exact: no stretch of the window's length holds more than the limit.
Memory grows with the limit. At 1,000 requests an hour, a busy key holds
1,000 timestamps, 8 KB at 8 bytes each, and a million busy keys hold 8 GB
before any overhead.

## Sliding window counter

Keep two counts per key, for the current and the previous fixed window,
and weight the previous count by the share of that window still inside
the sliding one. With a limit of 100 a minute, 90 requests last minute
and 20 so far, 12 seconds into this minute, 48 of the previous minute's
60 seconds still count:

```text
 estimate = 90 x 48/60 + 20 = 72 + 20 = 92     under 100: allow
```

It assumes the previous minute's requests were spread evenly: an
approximation, at a fixed window's cost.

## Token bucket

Each key has a bucket of up to a set capacity of tokens, refilled at a
steady rate. A request takes a token, or several for a costly call, and
an empty bucket refuses. Capacity sets the biggest burst, and rate the
long-run average. The state is two numbers per key, the tokens and when
they were counted: each request works out the refill since then, with no
timer. As of December 2026, Amazon API Gateway documents its throttling
as a token bucket.

## Leaky bucket

Two designs share the name. As a queue, requests wait in a bounded queue
that drains at a fixed rate: the backend sees a steady flow, and clients
see delay, or a refusal when the queue is full. As a meter, a level
rises with each request and drains at the rate, and a request that would
overflow it is refused: a token bucket upside down. As of December 2026,
NGINX's request limiter calls itself a leaky bucket: given a burst size,
it delays up to that many excess requests and rejects the rest.

## Choosing one

- **Token bucket:** most API limits, where bursts are fine but the
  average must hold.
- **Sliding window counter:** near-exact limits on heavy traffic.
- **Sliding window log:** exact limits on small numbers, such as 5
  sign-in attempts in 15 minutes.
- **Fixed window:** simple quotas, such as 10,000 calls a day, where a
  burst at midnight harms no one.
- **Leaky bucket as a queue:** a downstream that needs a steady rate,
  such as an email provider that takes a fixed number a second.

Refuse with `429 Too Many Requests` and a `Retry-After` header. Should
refused requests count? Not counting them, as this topic's exercise
does, lets a retrying client in as soon as there is room. Counting them
punishes hammering, but shuts a client out while it retries faster than
the limit.

Sources: [Amazon API Gateway throttling](https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-request-throttling.html),
[NGINX limit_req module](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html),
[429 Too Many Requests, RFC 6585](https://www.rfc-editor.org/rfc/rfc6585.html),
[Leaky bucket (Wikipedia)](https://en.wikipedia.org/wiki/Leaky_bucket).
