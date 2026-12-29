# Requirements and estimates

Turn the brief into checkable requirements, and name what you leave out
so the interviewer can object early.

## Functional requirements

1. For a country and the text typed so far, return up to 8 suggested
   searches, best first, scored by how many different shoppers searched
   each one and how recently.
2. When the box is tapped, before any typing, show the country's top
   searches of the moment.
3. Show signed-in shoppers up to 3 of their own recent searches that
   match, above the rest, and let them clear that history.
4. When few suggestions match exactly, allow for a small typo.
5. Let trust and safety block a suggestion or a word in a country, and
   lift blocks; let anyone report a suggestion.
6. Let the search team change the scoring and try it on a few shoppers.

## Non-functional requirements

- **Latency:** 90% of keystrokes see a list within 100 ms, timed on the
  device (page 7 splits it). While a region is down, the target relaxes to
  110 ms, as misses travel farther. We accept that rather than serve from
  a third region.
- **Availability:** 99.9% of requests each month are answered within a
  second, counting requests, not minutes. A failure means no list: the
  search box never waits for suggestions.
- **Freshness:** lists count searches up to the previous day. A surge
  appears within 30 minutes wherever its score ranks it in the top 8
  (page 6); while region A is lost, within an hour, as the jobs restart
  in B.
- **Removals:** within 10 minutes of a block being confirmed, everywhere
  (page 4). While region A's control store fails over, within 45 seconds,
  new blocks wait as pending.
- **Privacy:** the 20-shopper floor; nothing about the shopper in any
  response a shared cache may store; and a search log that keeps a keyed
  hash (an HMAC) of each shopper's ID, never the ID, for 30 days.
- **Consistency:** none promised: two shoppers typing the same letters may
  see different lists for a few minutes.

## Scope cuts

- **Rich suggestions** with products, prices and pictures: later. Prices
  and stock change too fast for the caching on page 7.
- **Matches inside a query,** such as `case` finding `phone case`: page 5
  says what they would cost.
- **Ranking beyond frequency and recency,** by a model or by what each
  shopper buys (topic 9, News feed, covers ranking).
- The search results themselves, and voice search.

## Estimates

Only the numbers that decide something (topic 1, Estimates and scaling
basics, covers the method):

```text
suggest requests  120,000,000 searches x 7        840 million a day
average           840,000,000 / 86,400            about 9,700 a second
busiest hour      9,700 x 3                       about 29,000 a second
sale days         29,000 x 2                      about 58,000 a second
design target     rounded up                      60,000 a second
in a month        840,000,000 x 30                25.2 billion requests
failures allowed  0.1% of 25.2 billion            25.2 million a month
search log, peak  120,000,000 / 86,400 x 3 x 2    about 8,300 events/s
search log, kept  120,000,000 x 150 B x 30 days   about 540 GB
history writes    half of those 8,300             about 4,200 a second
suggestions       assumed, six countries          8 million
edge traffic      60,000 x 600 bytes              36 MB/s, 290 Mbit/s
```

Assumed: 150 bytes per search event; half the searches by signed-in
shoppers, each written to their history; 8 million suggestions of 22
characters on average, from perhaps 400 million different queries; 600
bytes per response, compressed, with headers.

What each number decides:

- **60,000 requests a second, each due within tens of milliseconds,**
  exclude scanning: a lookup must find its 8 suggestions in memory in
  microseconds, and most requests should be answered near the shopper
  (page 7).
- **8 million suggestions fit in about 1.4 GB** (page 5), so every server
  can hold every country's index and answer any request. No sharding.
- **540 GB of events** is an ordinary daily batch job: rebuild the index
  from 28 days of events each day rather than edit it in place (page 6).
- **25.2 million failures a month:** a total outage at the design peak
  uses 3.6 million a minute, a seventh of the month's budget, so failovers
  must take seconds, a few minutes at most (page 4).
- **290 Mbit/s** is no constraint, but 25 billion requests a month may be,
  where a CDN charges by request (page 7).
