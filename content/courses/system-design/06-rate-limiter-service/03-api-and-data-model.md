# The API and the data model

The limiter has two faces: the check that gateways and services call, and
the answer a refused API client sees.

## The check

```text
 check(
   descriptors = [("key", "k_7f3a"), ("plan", "business"),
                  ("endpoint", "POST /labels")],
   cost = 5,
 )
 -> decision     allow | refuse
    rule         business-plan       the tightest rule that matched
    remaining    42                  tokens left under that rule
    retry_after  0.0                 seconds until it would pass
    mode         enforced | shadow | fallback
```

Descriptors are facts the caller already knows. The limiter matches them
against its rules, and a request passes only if every matching rule lets it
through. The `mode` field says whether the decision came from the shared
counters, from a rule still in shadow mode, or from a local fallback (page
7). The gateway calls this as a function; internal services reach the same
code as a gRPC call to a regional limiter service.

## What a refused client sees

`429 Too Many Requests` (RFC 6585), with a `Retry-After` header in seconds
(RFC 9110) and a short JSON body naming the limit. Refusals that aren't the
client's doing, such as backends shedding load, get `503 Service
Unavailable`, also with `Retry-After`: a 429 tells the client to slow down,
a 503 says the service is in trouble. RFC 6585 forbids caches to store a
429.

Every response can also carry the client's limit, so that clients pace
themselves before they are refused. Many APIs use their own headers:
GitHub's REST API, as of December 2026, sends `x-ratelimit-limit`,
`-remaining`, `-used` and `-reset` (in UTC epoch seconds), and answers an
exceeded limit with 403 or 429. An IETF draft standardises two fields; its
revision 12, from November 2026, is still a draft:

```text
 RateLimit-Policy: "business";q=100;w=1
 RateLimit: "business";a=42;w=1
```

`q` is the quota per window of `w` seconds and `a` the quota available now.
When both are sent, the draft gives `Retry-After` precedence. For a token
bucket, `Retry-After` is the missing tokens divided by the refill rate,
rounded up to whole seconds. Abuse limits, such as sign-in by IP address,
send less detail, so as not to show an attacker the threshold.

## Rules

```text
 rule business-plan
   match       plan = business
   limit       100 a second, bursts of up to 300, token bucket
   cost        POST /labels counts 5, everything else 1
   on failure  allow, with a local bucket on each gateway
   mode        enforced
   version     412
```

Endpoint rules, such as at most 20 price quotes a second per key, look the
same. Rules live in a database behind an admin API, and every change is
recorded with who made it and why. The database replicates to each region,
where a publisher polls it every 5 seconds and pushes a new snapshot to
every gateway and limiter instance, which swap it in whole. Each instance
also asks for the latest version every 5 seconds, in case a push is lost.
Gateways cache each key's plan for at most 15 seconds. Assuming about a
second of replication lag, a block reaches every instance within 1 + 5 + 5 =
11 seconds and a plan change within 1 + 15 = 16, inside the 30 allowed.

## Counters

```text
 rl:{k_7f3a}:plan          hash   tokens=42.5 at=1798453265.120  TTL 10 s
 rl:{k_7f3a}:quotes        hash   tokens=18   at=1798453264.870  TTL 10 s
 rl:ip:{9f3c61a2}:signin:2026122810      integer 17              TTL 2 h
```

Each counter is one record in the regional store, named by its subject and
rule. A token bucket keeps two numbers: the tokens, and when they were last
counted. Every write sets its time to live, a charge for other regions' use
(page 4) included: 10 seconds or, if longer, the time to refill to full (3
seconds from empty, more from below zero), plus a second. So an idle key's
record disappears only when the next request would find a full bucket anyway.
Sign-in by IP address uses a sliding window counter (topic 4, Consistency
and reliability): one integer per hour, kept for two hours. IP addresses are
personal data, so the record's name holds an HMAC of the address (shortened
here) instead: an unkeyed hash of an IPv4 address can be reversed by trying
all 4.3 billion. The part in braces, a hash tag, is explained on page 5. No
counter is precious: losing one only resets one key's limit.

Sources: [RFC 6585, 429 Too Many Requests](https://www.rfc-editor.org/rfc/rfc6585.html#section-4),
[RFC 9110, Retry-After](https://www.rfc-editor.org/rfc/rfc9110.html#name-retry-after),
[GitHub REST API rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api),
[RateLimit header fields draft](https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/).
