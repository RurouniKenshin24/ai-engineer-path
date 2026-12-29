# The high-level design

Two paths meet in the suggest service. The read path answers up to 60,000
requests a second from caches near shoppers and from an index in memory.
The write path turns the search log into new index files, daily and every
5 minutes.

```text
 app or site ──► edge cache ──miss──► suggest service, regions A and B
                   (CDN)                │                  │
                                        │ loads files      │ polls 15 s
                                        ▼                  ▼
                                   index store        control store
                                        ▲               ▲        ▲
                                        │ files         │ live   │ blocks
                                        │               │        │
                                   daily builder ───────┤   safety tool
                                   trending job ────────┘
                                        ▲
 app or site ──► search service ──► search log
      │
      └──────► history service ──► history store   (no shared cache)
```

The diagram shows the read path at the top: the app asks the edge cache,
and on a miss the edge asks the suggest service, which answers from files
loaded from the index store and rows polled from the control store. At the
bottom, searches flow through the search service into the search log. The
daily builder and the trending job read the log, write files to the index
store and publish them in the control store, where the safety tool writes
blocks. A signed-in shopper's recent searches come from the history
service, past every shared cache (page 3).

## A keystroke

```text
 1  app                         "lau" becomes "lauf": show the last
                                list, filtered to "lauf", at once
 2  app ──► edge                GET /v1/suggest?m=de&q=lauf
 3  edge                        key m=de, q=lauf: a miss
 4  edge ──► suggest service    the same request, nearer region
 5  suggest service             walk the tree to "lauf": 12 best
 6  suggest service             add trending entries, drop blocked
                                ones, keep 8
 7  suggest service ──► edge    200, with the headers from page 3
 8  edge ──► app                keep the list 5 minutes, and reply
 9  app                         text still "lauf"? draw the list
```

The steps run in this order: show something at once, ask the edge, and on
a miss walk the tree, merge, filter and reply. Most requests end at step 3
with a hit (page 7). Step 9 matters because replies can arrive out of
order, and a slow reply for `lau` must not replace the list for `lauf`.

## A removal

```text
 1  analyst ──► safety tool         block "acme kettle scam" in de
 2  safety tool ──► control store   insert; confirmed once on 2 sites
 3  suggest service                 reads it within 15 s, and filters
                                    every reply from then on
 4  safety tool ──► edge            30 s later, purge its 16 prefixes
                                    and the tap list (q=)
 5  edge                            any copy left expires in 5 + 2 min
 6  browser                         its copy expires within 1 minute
```

A removal takes effect in that order: the block is saved, servers read it
and filter, the edge is purged, and caches expire. The purge waits for
the servers' poll, or they would refill the edge, and it misses some keys,
such as typo spellings. So the 10-minute bound rests on expiry, as in
topic 5, URL shortener:

```text
servers   poll every 15 s; one that can't read the blocks
          for 90 s fails its health check, out 10 s later        100 s
CDN       300 s fresh, then 120 s stale while the origin fails   420 s
browser   max-age=60                                              60 s
bound     20 s under 10 minutes                                  580 s
```

This assumes every CDN tier counts the age a copy already had, from the
`Age` header RFC 9111 has caches send; check it for your CDN and its
mid-tiers. If some restart the clock, divide both `s-maxage` and the
maximum TTL by the number of tiers that restart it, counting the one that
fetches from the origin: with two, 150 and 210 give 100 + 210 + 210 + 60 =
580 s again.

## Where the state lives, and what fails

```text
suggest servers  copies only, in 3 zones per region; each region alone
                 carries the design peak with the edge empty and a zone
                 down (page 7); a starting server reads the blocks
                 before it joins
index store      every file in both regions; servers also keep the
                 previous version on disk
control store    PostgreSQL primary in A, standbys in B and in a small
                 third location C; a commit returns once either standby
                 has applied it (ANY 1 with remote_apply)
search log       3 copies in A, mirrored to B asynchronously; while A
                 is down, the search service writes to B
history store    recent searches, both regions, never behind a cache
```

The control store is the one copy that matters. Every confirmed write is
on two sites, so losing any one region loses none, and losing B or C stops
nothing. Servers read only the primary. Losing A stops reads and writes
until failover tooling (Patroni, for example, with its own consensus store
in all three places) promotes the standby further ahead, within 45 seconds
(assumed). A server's last read may then be 15 s old, and its next comes
within 15 s of the promotion: 75 s, 15 under the 90 that fails it.
Meanwhile new blocks wait as pending; the 10-minute clock starts at
confirmation. Two regions alone can't keep both: with one standby in B,
losing B stalls every commit, as topic 2, Data, warns, and without it
losing A loses confirmed blocks. The third site is the cheap way out; etcd
in three places is another.

Against page 2's 25.2 million failed requests a month, at the design peak
(times assumed):

```text
zone lost       a third of a region's 12,000 misses a
                second fail for 20 s until health checks       80,000
region lost     its 12,000 misses a second time out for
                a minute until routing moves them         720,000 (3%)
edge lost       every request fails for 3 minutes until
                DNS sends clients to the regions      10.8 million (43%)
control store   unreadable for 90 s: suggestions go dark   3.6 million
                                                             a minute
```

Edge retries don't save a region's misses: CloudFront's origin failover
waits at least a 1-second connection timeout (as of December 2026). The
edge failing is the one to rehearse. Going dark is the price of never
showing a removed suggestion, and a shared fault such as expired
credentials triggers it too: seven minutes spends the month. The
alternative: the safety tool also writes each block to the index store in
both regions before confirming it, skipping a region out of rotation,
whose copy catches up before it returns; servers go dark only if both
sources fail.

Sources: [RFC 9111, HTTP Caching, sections 4 and 5.1](https://www.rfc-editor.org/rfc/rfc9111.html#section-4),
[PostgreSQL, synchronous_standby_names](https://www.postgresql.org/docs/current/runtime-config-replication.html#GUC-SYNCHRONOUS-STANDBY-NAMES),
[PostgreSQL, synchronous replication](https://www.postgresql.org/docs/current/warm-standby.html#SYNCHRONOUS-REPLICATION),
[CloudFront origin failover](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/high_availability_origin_failover.html).
