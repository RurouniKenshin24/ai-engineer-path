# Deep dive: robots.txt and traps

## Reading robots.txt

Each origin's robots.txt is fetched about once a day: 40 million fetches, 8%
of the total. The first 500 KiB, the least RFC 9309 lets a parser stop at,
is parsed into rules on the host's row. The group for this crawler's product
token is chosen ignoring case, or else `*`; the longest matching path wins,
and the RFC says an allow should win over an equivalent disallow.

```text
 User-agent: *
 Disallow: /search
 Allow: /search/help
 Crawl-delay: 10

 /search?q=lamps    disallowed: /search matches, 7 octets
 /search/help       allowed: /search/help matches, 12 octets, longer
 /searches          disallowed: a rule matches by prefix
```

In the example, each URL follows the longest rule its path starts with.

```text
 robots.txt answer     RFC 9309                    this crawler
 2xx                   follow the rules            the same
 3xx                   follow at least 5 hops      5 hops, then as a 4xx
 4xx                   may crawl everything        crawls, checks daily
 429                   a 4xx like the others       as a 5xx, as Google
 5xx, network error    assume complete disallow    fetches nothing more,
                                                   retries with backoff
 still failing at      may treat it as a 4xx, or   still nothing; an
 30 days               keep using a cached copy    operator decides
```

The table sets RFC 9309's rule for each answer beside this crawler's.
Treating 429 as a 4xx would let a host that asked for less be crawled
freely. As of December 2026, after a 5xx or 429 Google stops crawling a site
for 12 hours, then uses its last good copy for up to 30 days; this crawler
is stricter, trading freshness for constraint 1.

Constraint 1 holds because the check happens in the lease (page 5), which
needs a copy with over 60 seconds of its 24 hours left. The copy is
refreshed at 23 hours in the urgent lane, ahead of every other URL of its
host, and a failed refresh marks the host unreachable, so its leases match
no rows. A new Disallow applies from the next lease, to queued URLs too, and
rules are replicated rows, so a lost zone loses none.

Crawl-delay isn't in RFC 9309. As of December 2026, Google's documentation
says Google doesn't support it; Bing's webmaster blog described it in 2012
as a window in which Bingbot fetches once. This crawler treats it as a
minimum gap.

## What robots.txt isn't

RFC 9309 says its rules "are not a form of access authorization". Obeying
them doesn't make crawling lawful: terms of service may forbid automated
access, and whether they bind varies by country, so the operators take legal
advice. The crawler never signs in, submits forms, or gets past paywalls or
bot checks. In August 2023, twelve data protection authorities stated that
publicly accessible personal information is still covered by privacy laws in
most jurisdictions, so the crawler keeps only what the index needs and
honours removal requests. It names itself, with a product token and a link
in its user agent, and publishes its IP ranges, as Google does for its
crawlers (as of December 2026).

## Traps

Calendars that link to the next month for ever, session IDs, every
combination of a shop's filters, repeating relative links, servers that
answer 200 to any path, and spam domain farms.

- **A daily budget per site:** the recrawls due for its indexed pages, plus
  an allowance for new URLs that grows with the number of other domains
  linking to it. Domains cost spammers money and pages don't, the idea
  IRLbot used against spam. A site nobody links to gets 200 fetches.
- **Yield:** if under 10% of a site's last 1,000 fetches brought new content
  (page 7), its allowance halves daily, down to that floor.
- **Shapes:** URLs over 1,000 characters, over 12 path segments deep, or
  repeating a segment 3 times are never queued.
- **New sites** together get at most 10% of a day's fetches.

Constraint 6 holds by the lease's budget check. A trap at the floor wastes
200 fetches a day; 100,000 traps, 20 million, 4% of the day.

## What a staff-level interviewer adds

- **"A large site's robots.txt fails for a week."** No fetches; the index
  keeps its last copies, marked stale, and operators call the site.
- **"Others fake our user agent."** Sites check the published ranges, or
  look up the address's reverse DNS name and confirm it with a forward
  lookup.

Sources: [RFC 9309, Robots Exclusion Protocol](https://www.rfc-editor.org/rfc/rfc9309.html),
[How Google interprets robots.txt](https://developers.google.com/search/docs/crawling-indexing/robots/robots_txt),
[Bing, to crawl or not to crawl (2012)](https://blogs.bing.com/webmaster/2012/05/03/to-crawl-or-not-to-crawl-that-is-bingbots-question/),
[Joint statement on data scraping (August 2023)](https://www.edoeb.admin.ch/dam/en/sd-web/TvfoxgaTWHUl/Data%20Scraping%20-Joint%20Statement%20-%20August%2024%202023.pdf),
[Verifying Googlebot](https://developers.google.com/search/docs/crawling-indexing/verifying-googlebot),
[Lee et al., IRLbot (WWW 2008)](https://archives.iw3c2.org/www2008/papers/pdf/p427-leeA.pdf).
