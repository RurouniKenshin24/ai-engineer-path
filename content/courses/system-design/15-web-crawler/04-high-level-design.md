# The high-level design

```text
  seeds, sitemaps,             site owners'
  new URLs (step 6)            settings
        │                          │
        ▼                          ▼
 ┌─────────────────────────────────────────────┐
 │ frontier: 64 shards by site, 3 zones each:  │
 │ sites, hosts, urls, address buckets; leases │
 │ are decided here                            │
 └──────┬───────────────────────────▲──────────┘
        │ 1 lease                   │ 3 report
        ▼                           │
 ┌──────────────────────────────────┴──────────┐  2 GET   ┌─────────────┐
 │ fetchers in 3 zones, with their own DNS     │─────────►│ web servers │
 │ resolvers                                   │◄─────────│             │
 └──────┬──────────────────────────────────────┘          └─────────────┘
        │ 4 responses, in WARC files in object storage
        ▼
 ┌─────────────────────────────────────────────┐ 5 links  ┌─────────────┐
 │ parsers: main text, links, content hash,    │─────────►│ link log,   │
 │ simhash                                     │          │ by site     │
 └──────┬──────────────────────────────────────┘          └──────┬──────┘
        │ 7 hashes                                 6 new URLs ◄──┘
        ▼
 ┌─────────────────────────────────────────────┐ 8 page events
 │ dedup service: content table, simhash tables│───────────────► index team
 └─────────────────────────────────────────────┘
```

The diagram shows URLs leased from the frontier to fetchers, which fetch
from web servers and report back. Responses go to WARC files; parsers send
links through a log back to the frontier, and hashes to a dedup service that
tells the index team which copy to index.

## A URL's path

1. **Lease.** When a fetcher asks, a shard's dispatcher takes a due host,
   urgent lane first, takes a token from its address's bucket and leases one
   URL in a transaction (page 5).
2. **Fetch.** The fetcher sends a GET with the crawler's user agent and, for
   a page fetched before, its ETag and Last-Modified date, so an unchanged
   page can answer 304 with no body. It stops at 10 MB, abandons the request
   50 seconds after asking for the lease, and follows no redirect: the
   target is queued as a new URL.
3. **Report.** It writes the response to a WARC file and reports; the shard
   ends the lease, adjusts the host's pace and sets the URL's next due time
   in one transaction.
4. **Parse.** Parsers extract the main text and links from new records.
5. **Links** are normalised (page 7) and appended to a log keyed by site,
   such as Kafka or Pulsar, with a partition per shard.
6. **New URLs.** Each shard reads its partition in batches and inserts
   unknown URLs, prioritised by the index team's scores, conditional on the
   key, so a replayed batch adds nothing twice (topic 3, Caching and
   queues).
7. **Duplicates.** Parsers send each page's hashes to the dedup service.
8. **Events** tell the index team what to index.

## Shared dependencies, sized

- **DNS:** up to 5,500 lookups a second, uncached. As of December 2026,
  Google Public DNS allows a client address 1,500 queries a second by
  default, so the crawler runs its own recursive resolvers.
- **Link log:** 250,000 links a second at about 100 bytes: 25 MB a second,
  replicated across zones.
- **Each shard:** about 86 leases, 86 reports and 86 bucket takes a second,
  3,900 link lookups in batches and 18 new URL rows.
- **Fetchers:** in three zones, each able to carry 60% of the average, so
  120% remains when a zone is lost.

## Freshness: when to fetch again

Cho and Garcia-Molina proved that when pages change as Poisson processes,
one fetch rate for every page keeps copies fresher on average than rates in
proportion to change, and that the best allocation gives pages that change
too often fewer still: they are stale soon after any fetch. This crawler
uses that allocation. Each page's change rate is estimated from its row's
`fetches` and `changes` since `first_fetch`; every night a job finds, from a
histogram of those rates, the one constant that spends the day's recrawl
budget within 1 to 30 days, and reports read next intervals from the result.

```text
 page 2's 290 M recrawls a day, spent three ways
 pages that change     count   in proportion   uniform     this crawler
 about daily            80 M   every day       13.8 days   30 days
 about weekly          720 M   7 days          13.8 days   9.5 days
 more slowly         3,200 M   30 days         13.8 days   15 days
 average freshness             0.63            0.72        0.73
```

The table spends one budget three ways, counting the slower pages as
changing monthly. Without constraint 4's 30-day limit, daily changers would
get no fetches at all.

Sitemaps' `lastmod` dates and IndexNow pings mark a page due at once, within
its site's budget (as of December 2026, Google uses `lastmod` only when
consistently accurate, and ignores `changefreq`).

News, constraint 4: front pages stay at 15 minutes, in the urgent lane.
Assume 25 front pages, at most 40 new articles per site in 15 minutes, and
up to 2 seconds from lease to answer. The table gives a new article's wait
until it is fetched: the first two rows are bounds by arithmetic, the rest
the worst seen in 400 simulated runs that fetch due pages in due order,
not a bound.

```text
 case                                                           worst
 found within 15 min, then behind 64 fetches of 5 s + 2 s each  23 min
 a zone lost: add the reaper's 70 s and a leader election       24 min
 simulated, 40 articles at once every 15 min, 2 s answers       16 min
 simulated, one 429 without Retry-After: a minute's pause,
   then 30 s, 10 s and 5 s, a step per 5 quiet minutes after
   the pause (page 5)                                           24 min
 simulated, the same but a step per quiet hour                  67 min
```

Sources: [Cho and Garcia-Molina, Synchronizing a database to improve freshness](https://doi.org/10.1145/342009.335391),
[Google Public DNS for ISPs](https://developers.google.com/speed/public-dns/docs/isp),
[Google, build a sitemap](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap),
[Sitemaps protocol](https://www.sitemaps.org/protocol.html),
[IndexNow documentation](https://www.indexnow.org/documentation),
[MDN, conditional requests](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Conditional_requests).
