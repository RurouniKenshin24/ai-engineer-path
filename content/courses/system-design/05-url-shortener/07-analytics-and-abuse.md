# Analytics and abuse

## Counting clicks

The log hands each click to the aggregator at least once, so one can
arrive twice. The aggregator adds clicks to hourly rows per link, one for
each combination of country, device and referrer, in its own database. It
records each click ID in the same transaction as the counts and skips IDs
already recorded, keeping them as long as the log keeps events, so no
retry or replay slips past (topic 3, Caching and queues). Each minute it
copies every hourly row changed since the last copy to the dashboard's
analytics store, such as a cloud warehouse, replacing the old version.

Unique visitors don't add up across hours, so a HyperLogLog sketch
estimates them in fixed memory (Redis's takes up to 12 KB per key, with a
standard error of 0.81%, as of December 2026); sketches merge, so hours
roll up into days. Feed it the event's keyed visitor hash, with the key
kept only as long as sketches must merge. Previews and scanners are
reported apart (page 4).

## Abuse

Defend the free tier, which invites phishing and malware, in layers:

- **At creation:** page 4's checks of the scheme, the domain and threat
  lists; free accounts wait for them.
- **Rate limits** on creation per account and per IP address, low for new
  free accounts (topic 4, Consistency and reliability).
- **Later scans:** a clean page can turn bad, so rescan new links after an
  hour and active ones daily. Hence no editing of targets, or a link could
  pass every check, then switch to phishing.
- **A separate domain for free links:** a filter that lists a domain breaks
  every link on it.
- **Enumeration:** rate-limit 404s per client.

A confirmed block must stop the link everywhere within 5 minutes:

```text
 1  reviewer ──► links API        block k7Rt2Qa                     t = 0
 2  links API ──► links store     blocked, added to recent blocks   < 1 s
 3  replicas in other regions     apply the change                  seconds
 4  each region ──► its cache     delete twice, after step 3        seconds
 5  every redirect server         fetch new blocks from home        ≤ 30 s
 6  links API ──► edge network    purge, if it caches redirects     seconds
 7  browsers                      cached 302s expire                ≤ 60 s
```

The sequence lists a block's steps, each with its bound. Deletes alone
can't promise the 5 minutes: a reader that stalled past both deletes, or
a promoted cache replica that missed them, puts the unblocked row back for
a day (topic 3). So step 2 also adds the code to a small table of recent
blocks, keyed by time (page 3); a lift on appeal is an entry too. Every 30
seconds, each redirect server fetches new entries from the home region,
not a replica, re-reading the last minute so a late commit isn't missed.
It keeps two days of blocks, longer than any cache entry lives, and checks
them before answering from any cache. Only takedowns go on the list.

The bound is that fetch plus the longest copy outside our servers: 60
seconds in browsers, or an edge's `s-maxage`, kept to 2 minutes, if a
purge is lost or lands before the fetch. That is 90 seconds, or 2.5
minutes with an edge.

A partition is the exception, topic 4's choice between availability and
consistency. A server that can't reach the home region keeps its last list
and serves on, with an alert: refusing would break every link in the
region to stop the few blocked during the cut, and page 1 puts redirects
first. Those few work until the cut heals or traffic moves. A new server
that can't reach home loads the list from its replica and serves too, so
readiness never waits on the home region (topic 4).

## Staff-level follow-ups

- **Deletion:** when a customer leaves, delete their click events; their
  links keep working unless they ask otherwise. Never reissue codes.
- **Cost:** raw click events grow 25 times faster than links: roll up
  early.
- **Multi-region:** aggregate in each region and merge counts and sketches
  centrally; a slow region delays its reports, never its redirects.

Sources: [Redis, HyperLogLog](https://redis.io/docs/latest/develop/data-types/probabilistic/hyperloglogs/).
