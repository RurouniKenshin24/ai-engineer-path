# The API and the data model

## The API

Robots.txt is how most site owners talk to the crawler; this internal API
carries the rest.

```text
 POST /v1/seeds                           the index team: URLs to try
   {"urls": ["https://news.example/"], "priority": "news"}

 GET  /v1/urls?url=https://shop.example/p/88
   {"status": 200, "fetched_at": "2026-12-28T09:14:03Z",
    "copy": "warc-1228-0412 @ 81233", "canonical": "u-51c3"}

 PUT  /v1/sites/shop.example/settings     a site owner, once proven
   {"max_rate": 0.2, "stopped": true}     max_rate caps each origin

 stream crawled-pages                     one event per fetch, keyed by site
   {"url": "...", "status": 200, "copy": "...", "content_hash": "...",
    "simhash": "...", "canonical": "u-51c3"}
```

A site owner proves control by adding a DNS TXT record the page gives them.
A stop sets `stopped` on the site's row, in both regions before the page
confirms it (page 2), and every lease checks that row (page 5). A lease
granted just before the stop ends within 50 seconds, well inside constraint
3's 5 minutes. If the standby region can't be reached, the page refuses the
stop, against its 99.9%, rather than confirm one that a region's loss could
undo. The index team reads the stream; `canonical` names the URL whose copy
of the page is indexed (page 7).

## Partitioned by site

Every record of one site lives on one of 64 shards, picked by a hash of the
site's registrable domain: a public suffix from the Public Suffix List and
the one label before it. So `www.shop.example` and `img.shop.example` belong
to `shop.example`, while `alice.github.io` is a site of its own, because
`github.io` is in the list's private section. A lease then touches one
shard, in one transaction (topic 2, Data, covers partition keys).

Each shard is replicated by Raft across three zones: a write is acknowledged
once two of the three replicas have it. TiKV and CockroachDB do this per
range, a small slice of a table, so there a shard spans many ranges and a
lease is a transaction across a few. A shard holds about 470 million URL
rows, about 94 GB a replica. A site with 40 million pages is 8 GB of one
shard; topic 2's hot-key remedies apply if one grows too big.

## The records

```text
 sites    key: site, such as shop.example
   budget  budget_left  budget_day  in_links  yield  stopped

 hosts    key: origin, such as https://shop.example:443
   site  ip  robots (ok, none, unreachable)  rules  robots_until
   pace_ms  max_conn  in_flight  next_start_at  backoff_until  lane
   pause_ms  slowed_at  raised_at

 urls     key: (origin, url_fp)     the seen set and the schedule
   url_fp  a 64-bit hash of the normalised URL (page 7)
   url  priority  due_at  attempts  lease_id  lease_until
   status  last_fetch  etag  last_modified  copy  content_hash
   simhash  fetches  changes  first_fetch

 indexes  hosts by (lane, next_start_at); urls by (origin, priority,
          due_at)

 content  key: content_hash, on its own shards, by the hash
   url_fp  the URL whose copy is indexed
 copies   key: (content_hash, url_fp), beside content: the other URLs

 ips      key: (address, part), on its own shards, by the address
   rate  tokens  refilled_at       a token bucket per address, or per
                                   part of a busy one (page 5)

 pending  key: (file, origin, url_fp): copies not yet uploaded
```

Robots.txt and pace belong to an origin, a scheme, host and port: RFC 9309
places the file at `scheme:[//authority]/robots.txt`, so the `http` and
`https` sides of a host each have their own. Budgets and stops belong to the
site, and buckets to an address.

Topic 6, Rate limiter as a service, keeps its buckets in a store whose
replicas copy asynchronously, so a failover can forget tokens already taken:
fine for API limits, but here a zone's loss would break constraint 2. So
buckets are rows in this store, and a take, like a lease, is acknowledged
by two of three replicas.

A URL's row is its place in the queue: `due_at` says when it is next
fetched, so no separate queue must be kept in step. A host's queue is a
range of the second index; the first index schedules hosts. A row stays,
re-dated after each fetch, until its URL is dropped as gone or worthless.

## Storing pages

Responses go into WARC files (ISO 28500, the format web archives use) in
object storage such as Amazon S3, and a copy is named by file and offset. A
fetcher uploads its file at 1 GB or after a minute: with about 300 fetcher
processes (assumed), at most 430,000 files a day, five a second. One object
per page would mean 438 million a day, about 5,070 writes a second. As of
December 2026, Amazon S3 supports at least 3,500 writes a second per
partitioned prefix, so keys would be spread over many prefixes, and every
request is billed.

A fetcher that dies loses at most a minute of reported copies. Each report
adds a `pending` row, removed once its file is uploaded; a file still
missing ten minutes after its first report makes its URLs due again
without `etag` or `last_modified`, so none can answer 304: the one repeat
constraint 5 allows.

Sources: [RFC 9309, Robots Exclusion Protocol](https://www.rfc-editor.org/rfc/rfc9309.html),
[Public Suffix List](https://publicsuffix.org/),
[WARC format 1.1 (IIPC)](https://iipc.github.io/warc-specifications/specifications/warc-format/warc-1.1/),
[Amazon S3, optimizing performance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html).
