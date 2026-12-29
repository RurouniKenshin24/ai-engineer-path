# The high-level design

Two paths share one store. Creation is rare, about 93 a second on average,
and may take tens of milliseconds. Redirects are 50 times as frequent and
must be fast and almost never fail. So each path gets its own stateless
service behind load balancers (topic 1, Estimates and scaling basics): a
burst of campaign creations can't slow redirects, and each service scales
on its own.

```text
 customer ──► links API ──────► URL checker ──► threat lists
                │  │
                │  └──────────► code allocator
                ▼
        ┌─────────────────────────────┐
        │  links store, key = code    │   partitioned and replicated
        └─────────────────────────────┘
                ▲ on a miss
                │
 recipient ──► redirect service ──► redirect cache
                │
                ▼ after replying
            click log ──► aggregator ──► analytics store
                                               ▲
 customer's dashboard ──► links API ───────────┘
```

The diagram shows the write path at the top: the links API checks the
target against threat lists, gets a code from the allocator and writes the
link to the store. Below it is the read path: the redirect service answers
from its cache, reads the store on a miss, and after replying sends a
click event to a log, which an aggregator turns into counts for the
dashboard.

## Walking through a creation

```text
 1  customer ──► links API         POST /v1/links, with an Idempotency-Key
 2  links API                      http or https? length? not our domain?
 3  links API ──► URL checker      on a threat list? no
 4  links API                      make a code (page 5)
 5  links API ──► links store      insert only if the code is absent
 6  links API ──► redirect cache   store the new link, if it will be shared
 7  links API ──► customer         201, with the code and the short URL
```

The steps run in this order: validate, check against threat lists, make a
code, insert it only if it is absent, warm the cache, reply. Step 2 accepts
only http and https, never `javascript:` or `data:`, and refuses our own
domain and other shorteners, which build chains and loops. Step 3 asks a
threat-list service such as Google's Web Risk (its Safe Browsing API is for
non-commercial use only, as of December 2026). Free accounts always wait
for it; paying customers' bulk campaigns may go live seconds before their
check finishes. Step 5 is a conditional write, such as PostgreSQL's
`INSERT … ON CONFLICT DO NOTHING` or a DynamoDB put with an
`attribute_not_exists` condition: if the code exists, nothing is written
and the caller is told, so a link that someone may already have in a
message is never overwritten.

## Walking through a redirect

```text
 1  phone ──► redirect service    GET /k7Rt2Qa
 2  redirect service              in-process cache: miss
 3  redirect service ──► cache    miss
 4  redirect service ──► store    the row: target, status, expiry
 5  redirect service ──► cache    keep the row for a day
 6  redirect service ──► phone    302, Location: the target
 7  redirect service ──► log      click event, sent after the reply
```

This is the worst case, a miss in both caches: look in the server's own
memory, then the redirect cache, such as Redis or Memcached, then the store;
check the status, the expiry and the recent blocks (page 7); reply; and
only then hand the click to the log, such as Kafka, Pulsar or a cloud
stream. Most redirects are answered from one of the two caches.

The click event holds a click ID, the code, the time, the device type, the
referring domain, the country looked up from the IP address, a keyed hash
(an HMAC) of the address and user agent, and a flag for likely non-human
requests; the address itself is then discarded. Not every request is a
person: chat apps fetch links to draw previews (Slack documents its link
expander's user agent), and some email security services check links
before or after delivery (Microsoft's Safe Links, for example, as of
December 2026). The server sets the flag from the user agent and known
scanner networks, so reports can show clicks and likely human clicks side
by side.

Events leave in batches. If the log is down and the server's buffer fills,
it drops events and counts the drops: a lost count beats a lost redirect.
Because events go out after the reply, analytics can fall behind or stop
without breaking a single link.

## Where the state lives

- **The links store** is the truth: partitioned by code, written in its
  home region with copies in several zones, and read by redirects from a
  replica in every region.
- **The redirect cache** is only a copy. Losing it costs load on the store,
  not data (page 6 sizes both).
- **The code allocator,** if codes come from a counter, is one small record
  updated atomically and durably (page 5).
- **The click log and the analytics store** hold no links; if they fail,
  counts arrive late.

Sources: [PostgreSQL, INSERT](https://www.postgresql.org/docs/current/sql-insert.html),
[DynamoDB condition expressions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Expressions.ConditionExpressions.html),
[Google Web Risk](https://docs.cloud.google.com/web-risk/docs/overview),
[Google Safe Browsing](https://developers.google.com/safe-browsing),
[Slack robots](https://api.slack.com/robots),
[Microsoft Defender, Safe Links](https://learn.microsoft.com/en-us/defender-office-365/safe-links-about).
