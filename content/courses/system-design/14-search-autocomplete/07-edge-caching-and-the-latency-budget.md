# Deep dive: edge caching and the latency budget

## The budget

The 100 ms, about where Nielsen's guidance puts a reaction that feels
instant, runs from keystroke to screen, so the network counts. Each step
gets a budget at a percentile:

```text
 step                            budget   met by
 1  phone to edge and back        50 ms   95% (assumed)
 2  edge finds the key             2 ms   99%
 3  edge to origin and back       25 ms   99%   misses only
 4  suggest service                5 ms   99%   misses only
 5  app parses and draws          10 ms   99%
    a hit: 50 + 2 + 10 = 62 ms    a miss: 62 + 25 + 5 = 92 ms
    a region down: step 3 about 40 ms (assumed), a miss 107 ms
    the edge down: straight to a region, 50 + 25 + 5 + 10 = 90 ms
```

Step 1 assumes an open connection: measure it. Step 3 is the nearer region
over the CDN's warm connections; topic 1, Estimates and scaling basics,
quotes a median of 11 ms from UK South to West Europe, and the budget
needs a 99th percentile.

Why the sum covers 90%: a request slower than 92 ms overran some budget,
and at most 5% + 4 x 1% = 9% of requests overrun any, whether or not the
steps are independent. So at least 91% finish within 92 ms, misses
included. A region down stays within page 2's 110 ms; the edge down,
within 100 once clients reconnect.

The app sends each keystroke at once (a 50 ms debounce would spend half
the budget) and connects when the box is tapped: a new connection costs
two more round trips with TCP and TLS 1.3, one with QUIC.

## The cache key and the headers

The edge keys a list on host, path, `m` and `q` only: no cookies, no
`Accept-Language`, no app version. Each extra part multiplies the keys
and divides the hits, so an experiment gets its own path with few arms.

`s-maxage=300` keeps a list at the edge for 5 minutes, the trending
cadence and short enough for page 4's removal bound; `max-age=60` lets a
browser reuse one when a letter is deleted (topic 3, Caching and queues).
Stale copies are the CDN's alone, as RFC 5861 lets browsers use
`stale-if-error` too: send none, and set the CDN's maximum TTL to 420
seconds. As of December 2026, CloudFront, given no `stale-if-error`,
returns a stale copy it holds when the origin fails, and none after the
maximum TTL. It also collapses simultaneous misses for one key into one
origin request.

## Hits, and the origin's size

Assume 60% of requests hit: a country's thousand or so keys of up to two
letters are asked often at every edge location, while from the fifth
letter most keys are too rare to come twice in 5 minutes. Measure it. A
mid-tier cache, such as CloudFront's Origin Shield, raises it for a hop on
misses, if each tier counts a copy's age (page 4).

```text
origin, edge working       60,000 x 0.4                  24,000 a second
origin, edge empty         every request                 60,000 a second
servers a region needs     60,000 / 5,000 (assumed)      12
  with one zone of 3 down  12 x 3 / 2                    18
servers in all             2 regions x 18                36
```

Each region carries everything alone, so an empty edge or a lost region
needs nothing more. Suggestions get a CDN distribution of their own: 60,000
a second against CloudFront's default quota of 250,000 (as of December
2026).

## Alternatives

- **No CDN:** cheaper, but every request pays step 3, and an advert's
  burst lands on the origin.
- **The index at the edge:** no miss leaves the edge, but every location
  needs each day's 1.4 GB, beyond some runtimes: CloudFront Functions
  allows 2 MB of memory (as of December 2026).
- **Lists on the device** for prefixes of up to two letters, about 200 KB
  a country (200 bytes each, assumed), save round trips, not bytes: a
  refresh costs 200 KB, a search's seven requests 4 KB. They must expire
  after 60 s, like any list, or they break the removal and surge limits.

## What a staff-level interviewer adds

- **"What does the edge cost?"** At CloudFront's December 2026
  pay-as-you-go prices for Europe, 25.2 billion requests a month at
  $0.0120 per 10,000 cost about $30,000, and their 15 TB at $0.085 per GB
  at most $1,300. Requests dominate: is 30 ms off 60% of keystrokes worth
  it?
- **"Random prefixes flood the origin."** Limit each address's requests
  at the edge (topic 6, Rate limiter as a service).

Sources: [Nielsen, Response times: the 3 important limits](https://www.nngroup.com/articles/response-times-3-important-limits/),
[CloudFront, serving stale content](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Expiration.html),
[CloudFront, request collapsing](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RequestAndResponseBehaviorCustomOrigin.html#request-custom-traffic-spikes),
[CloudFront Origin Shield](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html),
[CloudFront quotas](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cloudfront-limits.html),
[CloudFront pay-as-you-go pricing](https://aws.amazon.com/cloudfront/pricing/pay-as-you-go/),
[RFC 5861, stale-if-error](https://www.rfc-editor.org/rfc/rfc5861.html).
