# The brief

A European search engine has so far shown results bought from a larger
engine. It now wants its own index, in about 30 languages, and a crawler to
fill it. A prototype taught two lessons: a small shop's server went down
when it fetched 40 pages a second, and a third of its fetches were pages it
already had under other addresses, or endless calendar pages.

## Who uses it

- **The index team** reads every fetched page to build the index. It wants 4
  billion pages worth indexing, each recent enough to trust.
- **The news team** wants new articles in search within half an hour.
- **Site owners,** from a bakery with five pages on shared hosting to a
  marketplace with 40 million, pay for every request the crawler sends. They
  speak to it through robots.txt, status codes such as 429 and 503, and a
  page where they can slow it down or stop it.
- **The crawl operators** run it and answer complaints.

## The scale (assumptions)

- The crawler knows about 30 billion URLs on about 150 million hosts, and
  learns 100 million more URLs a day. Most aren't worth fetching.
- It fetches from about 40 million hosts on a given day, including the 100
  million most promising new URLs.
- Of the 4 billion indexed pages, 2% change at least daily, 18% about weekly
  and the rest more slowly.
- About 20,000 news sites each have about 25 front and section pages.
- An average page is 40 KB as sent (compressed) and links to 50 others.
- The largest sites hold tens of millions of pages each.

## The hard constraints

1. **Robots.txt.** No page is fetched that its host's robots.txt disallows
   for this crawler, judged by a copy fetched in the last 24 hours. While
   robots.txt can't be read because the server fails, nothing else is
   fetched from that host.
2. **Pace.** By default, one request at a time per host, starting at least 5
   seconds apart, or further apart if its Crawl-delay asks. A 429 or 503
   slows the host at once, and nothing goes to it before its Retry-After has
   passed. Hosts that share one server share a limit too.
3. **Opt-out.** A site owner who proves control of a site can slow or stop
   the crawler there, and a stop applies within 5 minutes.
4. **Freshness.** News front pages are fetched at least every 15 minutes,
   and an article linked from one within 30 minutes of appearing there.
   Every indexed page is fetched again within 30 days, where its host's pace
   allows.
5. **Duplicates.** A page found at several URLs, or copied with small
   changes, is indexed once. No URL is fetched before it is due, except once
   after a crash.
6. **Traps.** No site gets more than its daily budget of fetches, whatever
   it links to.
7. **Failures.** Losing a server or a zone doesn't stop the crawl or break
   constraints 1 to 3. Losing the region stops it until a standby region
   takes over, still without breaking them.

## Before you read on

Write your own design first, above all the queue of URLs and how it keeps
the crawler polite, and how it spots duplicate URLs and pages. Give it about
45 minutes, as in an interview (topic 1, Estimates and scaling basics, page
5). "Write a design" below starts a file with this brief and a heading for
each point a good answer covers.

The next pages give one good answer, not the only one. They build on topic
2, Data; topic 3, Caching and queues; topic 4, Consistency and reliability;
and topic 6, Rate limiter as a service.
