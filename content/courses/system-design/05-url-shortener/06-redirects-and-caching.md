# Redirects and caching

## 301, 302, 307 or 308

RFC 9110 names four status codes for a resource that may be at another
URI. 301 (Moved Permanently) and 308 (Permanent Redirect) say it has a new
permanent URI; 302 (Found) and 307 (Temporary Redirect) say it is
elsewhere for now, so clients keep using the short URL. 307 and 308 also
forbid turning a POST into a GET, moot for clicks, which are GETs. Caching
is not:

- **301 and 308 are heuristically cacheable.** With no caching headers, any
  cache, the browser's included, may keep them as long as its own rules
  allow. A browser holding a bare 301 skips you on repeat clicks, few for
  a personal link but many for an offer people reopen, and a block or an
  expiry doesn't reach it until its copy expires, perhaps much later.
- **302 and 307 are stored only if their headers allow it,** so by default
  every click comes back.

Headers matter more than the code. `Cache-Control: private, max-age=60`
lets the browser, but no shared cache (a proxy or CDN), reuse a redirect
for a minute, so its copy outlives a block by a minute at most; `no-store`
sends every click to you. In search, Google shows a 301 or 308's target
and a 302 or 307's source, as of December 2026.

This brief needs counts and takedowns: 302 with `private, max-age=60`.
A long-cached 301 wins when nobody needs clicks and the target never
changes, such as moved documentation. Decide before launch: no later
header reaches a browser holding a 301.

## Caching 40,000 redirects a second

The redirect cache, a cluster read cache-aside (topic 3, Caching and
queues), holds the week's hot links in about 22 GB, with replicas for
failover.

- **Entries live a day.** A status or expiry change deletes the key;
  expiry is checked on every read.
- **Warm only shared links.** The API caches shared campaign links at
  creation. Personal links are opened about once: 2 million would fill
  800 MB for few hits.
- **Hot links.** 20,000 clicks a second on one key land on one cache node
  (hot keys: topic 2, Data). An in-process cache on each redirect
  server, say 100,000 entries for 30 seconds, absorbs them.
- **Unknown codes** from scanners and typos reach the store. Cache "not
  found" for a minute once the home region (page 4) confirms it, and
  delete it in every region when a link takes the code. Give 404 and 410 a
  short `max-age`: like 301, both are heuristically cacheable.

An edge network can cache redirects too (drop `private`, add `s-maxage`),
with counts from its logs and a purge on each block; it wins when distant
users' latency matters most.

## When it fails

- **The redirect cache fails:** store reads at the design peak jump from
  about 4,000 to 40,000 a second. Size the store for that, or shield it with
  in-process caches and request coalescing (topic 3).
- **A region fails:** DNS or anycast moves its clicks to another region;
  redirects only read. Losing the home region also stops creation and new
  blocks until it returns or another region is promoted. A promoted
  asynchronous replica lacks the last writes (topic 2), so creations and
  blocks are confirmed only once a second region holds them, at a
  cross-region round trip.

## Staff-level follow-ups

- **Multi-region:** a link opened in Asia a second after its creation in
  Europe may not have replicated yet: on a local miss, ask the home region
  before a 404.
- **Operating:** alert on the hit ratio, the 99th percentile, the 404 rate
  (a jump means scanning or a broken campaign) and the time from block to
  last redirect.

Sources: [RFC 9110, sections 15.1 and 15.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4),
[RFC 9111, HTTP Caching](https://www.rfc-editor.org/rfc/rfc9111.html),
[MDN, Redirections in HTTP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Redirections),
[Google Search Central, Redirects](https://developers.google.com/search/docs/crawling-indexing/301-redirects).
