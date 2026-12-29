# Deep dive: the frontier and politeness

Links cluster by site, so one queue of URLs would send a site's URLs in
bursts. Each host has its own queue instead, and the frontier schedules
hosts: a host is due when its pace allows another request.

## Leasing a host

```text
 -- 0. a token from the host's address bucket (page 3): refill and take
 --    in one statement, from the row's own values, so takers queue on
 --    the row and each sees the last one's result. A hot address (a
 --    CDN's) is split into parts, each with a share of the rate of at
 --    least 1 a second (a bucket holds at most rate tokens); a take
 --    names one part. Most addresses have only part 0.
 UPDATE ips SET tokens = least(rate, tokens + rate * greatest(0,
                  extract(epoch FROM now() - refilled_at))) - 1,
                refilled_at = greatest(refilled_at, now())
  WHERE ip = '203.0.113.7' AND part = 0
    AND least(rate, tokens + rate * greatest(0,
          extract(epoch FROM now() - refilled_at))) >= 1;
 -- 0 rows: no token yet; try another host.

 -- 1. lease, when a fetcher asks, for a host that is due. Every
 --    transaction locks urls, then hosts, then sites, so none deadlock;
 --    one aborted anyway is retried.
 BEGIN;
 UPDATE urls SET lease_id = 'L-9041',
                 lease_until = now() + interval '60 seconds'
  WHERE origin = 'https://shop.example:443' AND url_fp = 'u-88'
    AND lease_id IS NULL AND due_at <= now();
 UPDATE hosts SET in_flight = in_flight + 1,
                  next_start_at = now() + pace_ms * interval '1 ms'
  WHERE origin = 'https://shop.example:443'
    AND in_flight < max_conn AND next_start_at <= now()
    AND backoff_until <= now() AND robots IN ('ok', 'none')
    AND robots_until > now() + interval '60 seconds';
 UPDATE sites SET budget_left = CASE WHEN budget_day = current_date
                    THEN budget_left - 1 ELSE budget - 1 END,
                  budget_day = current_date
  WHERE site = 'shop.example' AND NOT stopped
    AND (budget_day < current_date OR budget_left > 0);
 COMMIT;  -- if any statement matched 0 rows: roll back, try another host

 -- 2. report, by the fetcher, quoting the pace and pause its lease saw
 BEGIN;
 UPDATE urls SET lease_id = NULL, attempts = 0, due_at = :next,
                 status = 200, last_fetch = now()
  WHERE origin = 'https://shop.example:443' AND url_fp = 'u-88'
    AND lease_id = 'L-9041';
 -- 1 row: the hosts update below also sets in_flight - 1 and
 --        next_start_at = greatest(next_start_at, now() + pace).
 -- 0 rows: the reaper took the lease back and set those two itself.
 UPDATE hosts               -- these five only after a 429, 503 or timeout
    SET pace_ms = greatest(pace_ms, :slower),  -- 429, 503: 2 steps
        max_conn = least(max_conn, :slower_conn), -- :slower's, below
        pause_ms = least(21600000, greatest(pause_ms, 60000, 2 * :pause)),
        backoff_until = greatest(backoff_until, :until),
        slowed_at = greatest(slowed_at, now())
  WHERE origin = 'https://shop.example:443';
 -- :until is now() + Retry-After, or else + the new pause, with jitter.
 -- With greatest(), a late or repeated report can only slow the host,
 -- never lose a Retry-After. in_flight may exceed a lowered max_conn;
 -- leases wait until it falls below.
 COMMIT;

 -- 3. reaper, every 10 seconds
 UPDATE urls SET lease_id = NULL, attempts = attempts + 1,
                 due_at = now() + :backoff
  WHERE origin = 'https://shop.example:443' AND url_fp = 'u-88'
    AND lease_id = 'L-9041' AND lease_until < now();
 -- 1 row: in_flight - 1 and next_start_at as in 2. 0 rows: reported.
 -- After 3 failed attempts: status failed, due again in 7 days.

 -- 4. raiser, each minute, for hosts slowed or due a step: :seen is
 --    the pace it read; :faster and :faster_conn are one step faster
 UPDATE hosts SET pace_ms = :faster, max_conn = :faster_conn,
                  raised_at = now()
  WHERE origin = 'https://shop.example:443' AND pace_ms = :seen
    AND greatest(slowed_at, backoff_until) < now() - :quiet
    AND raised_at < now() - :quiet;
 -- Quiet time counts from the end of the last pause or Retry-After,
 -- never during one. :quiet is 5 minutes up to the default, whatever
 -- the demand; above it, an hour, and only for a host with more due
 -- URLs than its pace fetches in a day. :faster never passes
 -- Crawl-delay or max_rate.
 -- 0 rows: a 429, 503, timeout or raise came meanwhile; skip this time.
 UPDATE hosts SET pause_ms = 0                    -- any quiet host
  WHERE origin = 'https://shop.example:443' AND pause_ms > 0
    AND greatest(slowed_at, backoff_until) < now() - interval '1 hour';
```

The URL is the host's first due one, checked against its rules in the same
transaction (page 6). Robots.txt is leased alike, without the robots
conditions. The report and the reaper both need the lease's ID, so whichever
commits first matches the row and the other none: `in_flight` drops once per
lease, and `next_start_at` moves a pace past the request's known end. With
one connection, the next request starts at least a pace after the last one
ended; with several, leases start at least a pace apart and at most
`max_conn` run at once.

A lease lasts 60 seconds on the shard's clock. The fetcher keeps its own
deadline from when it asked: it sends within 20 seconds and abandons the
request 50 seconds after asking, at least 10 before the reaper can free the
slot, a margin that also covers replicas' clock skew after a failover. A
fetcher frozen over 40 seconds between its clock check and sending can break
`max_conn`: page 2's relaxation.

## Pace

```text
 gap between starts  60 s  30 s  10 s  5 s  2 s  1 s  0.5 s  0.2 s  0.1 s
 connections          1     1     1    1    1    1    2      3      4
```

Steps run from a request a minute to at most 10 a second; hosts start at 5
seconds. Whatever writes `pace_ms` writes `max_conn` from the table, so a
host at 1 second or slower has one connection.

- **Up** one step per 5 quiet minutes (assumed) after any pause, with no
  429, 503 or timeout, back to the default whatever the demand; above it,
  one per quiet hour, for a host with a day's backlog. A quiet hour resets
  `pause_ms`.
- **Down** two steps on a 429 or 503: a default host drops to 30 seconds. A
  Retry-After is honoured in full. Without one, and after timeouts, the
  pause doubles each time until a quiet hour, from a minute to 6 hours,
  with jitter (topic 4, Consistency and reliability).
- **Limits:** a Crawl-delay is a minimum gap (page 6), and an owner's
  `max_rate` caps each of the site's origins.
- **Shared servers:** every address has a token bucket (topic 4, page 3) of
  2 requests a second (assumed), more for a CDN's or for one whose single
  host was raised. IRLbot's authors found hosting services putting thousands
  of sites on one server, which per-host delays would overload.

```text
      dispatcher       shard: hosts, urls     fetcher 4     shop.example
 1    lease L-9041 ──► in_flight 1
 2                     L-9041 ──────────────► GET /p/88 ───► 503,
                                                             Retry-After 120
 3                     report ◄────────────── 503, 120 s
 4                     in_flight 0; 2 steps slower, 30 s;
                       backoff_until and u-88 due in 120 s
 5    every lease of the host matches 0 rows for 120 s
```

In the sequence, a 503's Retry-After of 120 seconds, written to the host's
row, blocks its leases for 2 minutes.

## Failures

- **A fetcher dies:** the reaper frees its lease within 70 seconds, and the
  URL may be fetched twice, the once constraint 5 allows.
- **A shard's leader or a zone is lost:** every take, lease and report was
  acknowledged by two of three replicas, so the new leader, elected in
  seconds, sees them all. Repeated reports can only slow the host.
- **An address's bucket can't be read:** its hosts wait.

## Alternatives

- **One machine:** per-host queues in memory and a heap of hosts by next
  contact time. Fastest, but it can't share hosts across zones.
- **A log partitioned by host,** such as Kafka: a consumer can't wait 5
  seconds for one host without stalling its whole partition.
- **Leases in a replicated database,** as here: wins when many fetchers must
  agree on every host, at a write per lease.

## What a staff-level interviewer adds

- **"Fetch from other continents?"** Fetchers nearer the sites cut latency;
  leases still come from each site's shard.
- **"Prove it's polite."** Graph 429s, 503s and requests per address against
  limits, and replay fetch logs against robots copies and paces.

Sources: [Lee et al., IRLbot (WWW 2008)](https://archives.iw3c2.org/www2008/papers/pdf/p427-leeA.pdf),
[Google, reduce the Googlebot crawl rate](https://developers.google.com/search/docs/crawling-indexing/reduce-crawl-rate),
[RFC 9110, Retry-After](https://www.rfc-editor.org/rfc/rfc9110.html#name-retry-after),
[RFC 6585, 429 Too Many Requests](https://www.rfc-editor.org/rfc/rfc6585.html).
