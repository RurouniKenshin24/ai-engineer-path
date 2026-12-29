# The high-level design

Everything on a request's path stays inside its region. Only the rules and
the carrier's quota coordinator span regions.

```text
 API clients
      │
      ▼
 ┌────────────────────┐  one round trip   ┌─────────────────────┐
 │ API gateways       ├──────────────────►│ counter store       │
 │ limiter in process │◄──────────────────┤ 5 shards + replicas │
 └─────────┬──────────┘                   └──────────▲──────────┘
           │ allowed requests                        │
           ▼                                         │
 ┌────────────────────┐  sidecar check    ┌──────────┴──────────┐
 │ API and internal   ├──────────────────►│ limiter service     │
 │ services           │                   │ gRPC, stateless     │
 └─────────┬──────────┘                   └─────────────────────┘
           │ label requests
           ▼
 ┌────────────────────┐  leased share     ┌─────────────────────┐
 │ label service      │◄──────────────────┤ quota coordinator   │
 │ queue to carrier   │                   │ one for all regions │
 └─────────┬──────────┘                   └─────────────────────┘
           ▼
      carrier API
```

The diagram shows US East. Gateways check each public request against the
counter store in one round trip; sidecars check calls between services
through the limiter service; the label service prints within a share of the
carrier cap, leased from one quota coordinator for all regions. Not drawn:
the rules publisher (page 3).

## A public request, step by step

1. The gateway authenticates the API key, finds its plan in a local cache
   and matches the rules snapshot in memory: the business plan applies, and
   a label costs 5.
2. It runs one script on the shard holding the key's counters, in one round
   trip: refill the bucket, check it, take the tokens.
3. If allowed, the request goes on and the response gets the RateLimit
   fields. If refused, the gateway answers 429 itself, so the services never
   see the request.

Internal calls take two hops, sidecar to limiter service to store, within
their looser budget (assume 5 ms). Label requests pass the plan check like
any other; the carrier cap applies later, in the label service.

## One algorithm for each kind of limit

Topic 4, Consistency and reliability, explains each algorithm; here, what
matters is the state each keeps and its atomic step:

- **Token bucket** for the plans: two numbers per key, read, refilled and
  written in one script (page 5).
- **Sliding window counter** for sign-in by IP address: two integers per
  address, this hour's raised by an atomic increment and last hour's only
  read. It weights last hour as if spread evenly, so an attacker who bunches
  attempts at an hour's end gets up to about twice the limit. A log would be
  exact, but hold up to 30 entries per address.
- **Fixed window** for any future daily allowance: one integer, one atomic
  increment.
- **Sliding window log** only for small, strict limits: one entry per
  accepted request, so a 3,000-a-second key would hold 3,000 entries.
- **Leaky bucket as a queue** inside the label service, sending the carrier
  a steady flow.

## Across regions

A counter in one region would add 83 ms or more to EU requests (topic 1,
Estimates and scaling basics), about 40 times the budget. Three choices:

- **Count per region.** Exact for a key that uses one region, as most do,
  but one spread over three regions can get three times its limit.
- **Also exchange totals** every second, for keys seen in several regions.
  Each region charges a key's bucket for its own requests at once and for
  the others' when their totals arrive, letting the bucket go below zero.
  With totals a second late, a Business key sending through two regions
  could pass up to 800 requests in its first second instead of 400; the debt
  then refuses it until its total is back within the limit, about five
  seconds in. It can also refuse early: a full bucket can't bank refill
  earned while unaware, so a second after 300 pass through region B, region
  A drops to 0 where one global bucket would hold 100. Cloudflare counts per
  data centre by default; its global counting, in early access from December
  2026, merges counts periodically, falling back to per-location counts.
- **A home region per key.** Exact, but requests from elsewhere pay the
  cross-region round trip.

The worked answer takes the second: the 10% holds within a region, and
multi-region keys get page 2's looser bound. Fixed regional shares would
avoid the overshoot, but refuse a key under its limit whenever its traffic
moves between regions.

Sources: [Cloudflare rate limiting counters](https://developers.cloudflare.com/waf/rate-limiting-rules/request-rate/),
[Cloudflare global rate limiting](https://blog.cloudflare.com/global-rate-limiting/).
