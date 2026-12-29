# Requirements and estimates

## Functional requirements

- Fetch pages over HTTP and HTTPS, starting from seed lists, sitemaps and
  the links found in fetched pages.
- Obey robots.txt; pace every host and server; honour 429, 503,
  Retry-After and site owners' settings.
- Store every response, and hand each page to the index team with the
  group of duplicates it belongs to.
- Fetch pages again on a schedule that follows how often each changes.
- Let site owners and operators slow or stop the crawl of a site.

## Non-functional requirements

- **Throughput:** about 5,500 fetches a second on average, with room to
  catch up after an outage.
- **Durability:** a URL once learned, and a fetch once its file is
  uploaded, survive the loss of any one server or zone; a fetch lost
  before that is repeated (page 3).
- **Availability:** the site owners' page accepts 99.9% of valid requests
  in each 30 days, counted by requests.

Relaxations, each with its reason:

- **Pace (constraint 2):** a fetcher process frozen for over 40 seconds
  between its last check and sending a request can overlap one request
  with the next one to that host (page 5). Nothing can recall a request
  already on the wire.
- **Freshness (constraint 4):** at the highest pace, 10 requests a second, a
  host gets at most 10 x 86,400 x 30, about 26 million fetches in 30 days; a
  host with more indexed pages, or a slow Crawl-delay, gets fetched less
  often. A host's Crawl-delay, Retry-After, repeated 429s or robots.txt
  failure can hold back its news pages too. Politeness wins.
- **Regions (constraint 7):** one region across three zones, and a standby
  region copying asynchronously, seconds behind. Taking over is assumed to
  take 30 minutes, and freshness waits. Stops from site owners are written
  to both regions before they are acknowledged, so none is lost. Robots
  copies on the standby may be a few seconds older, but each is checked
  against its own 24 hours before use. The crawl restarts over 30 minutes
  after the loss, so no lease from before is still running, with every host
  at the slowest step, a request a minute on one connection, back at the
  default about 15 minutes later (page 5). A Retry-After recorded in the
  last seconds may be lost; the host's next 429 or 503 brings it back.
  Fetches recorded in those seconds happen again, once, and a site may
  overrun its budget by them; a page whose content row was lost may be
  indexed twice until the weekly batch (page 7).

```text
 where each constraint from page 1 is shown to hold
 constraint         normal     server or zone lost     region lost
 1 robots.txt       page 6     page 5                  above
 2 pace             page 5     page 5                  above, relaxed
 3 opt-out          page 3     page 3                  above
 4 freshness        page 4     page 4                  relaxed
 5 duplicates       page 7     page 5                  above
 6 traps            page 6     page 6                  above, relaxed
```

## Scope cuts

- **The index and ranking.** The crawler hands pages over; the index team
  scores each URL's importance, which sets its priority here.
- **Running JavaScript** to render pages, and fetching images and video.
- **Pages behind sign-ins, forms or paywalls:** never fetched.

## Estimates

```text
recrawls       4 B pages within 30 days, at least  = 133 M a day
               budget (assumed), spent by page 4   = 290 M a day
news fronts    20,000 sites x 25 pages x 96 a day  =  48 M a day
new URLs                                           = 100 M a day
robots.txt     40 M hosts, once a day each         =  40 M a day
all fetches    290 + 48 + 100 + 40                 = 478 M a day
average        478,000,000 / 86,400 s              = about 5,500 a second
in flight      5,500 x 1.5 s per fetch (assumed)   = about 8,300 at once
download       478 M x 40 KB = 19 TB a day         = at most 1.8 Gbit/s
links found    438 M pages x 50 = 21.9 B a day     = about 250,000 a second
URL records    30 B x about 200 bytes              = 6 TB; 18 TB in 3 copies
latest pages   4 B x 30 KB, recompressed (assumed) = 120 TB
archive        19 TB a day x 30 days               = 570 TB
```

What the numbers decide:

- **5,500 fetches a second is modest.** Bandwidth and servers are cheap
  here; the hard part is spreading those fetches over 40 million hosts so
  that each sees only a trickle: 12 requests a day on average.
- **290 million recrawls a day** is a budget, over twice the 133 million
  that constraint 4 needs; page 4 spends it where freshness gains most,
  and no rule can make the crawl outgrow it.
- **250,000 links a second** must each be checked against 30 billion known
  URLs, so that check is batched and partitioned (page 7).
- **30 billion URL records** don't fit one machine, so the frontier is
  partitioned by site (page 3).
- **The largest sites** need more than the default pace: at 1 request in 5
  seconds a host gets at most 17,280 fetches a day, about 518,000 in 30
  days.
