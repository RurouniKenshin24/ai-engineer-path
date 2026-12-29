# Deep dive: delivering through CDNs

## Two tiers in front of the store

```text
 viewers ─60%─► CDN A edges ─misses─► shield A ─misses─┐
    │                                                  ├──► object store,
    └──40%────► CDN B edges ─misses─► shield B ─misses─┘    home region
                                                                │
 200 Gbit/s     70% of bytes hit      2/3 of misses hit         │ if lost
 asked for      60 Gbit/s go on       20 Gbit/s go on           ▼
                                                     copy in a second region
```

The diagram shows each CDN's edge misses going to its shield, and only
the shield's misses reaching the store or, if lost, its copy.

A match watched by forty people across a country rarely hits: each edge
sees each segment once or twice, as topic 1, Estimates and scaling
basics, warns. Clips hit often. Say matches are a third of the hours
watched and hit 20% of the time, and clips hit 95%: about 70%. A shield
gathers the scattered misses: CloudFront says requests are "consolidated
with other requests for the same object", but a shield "may not be a
good fit" for "content that is infrequently requested" (as of December
2026), so measure it. With both assumed ratios the store serves 20
Gbit/s, 1.35 PB a month, at 5,000 requests a second.

Segments and playlists never change (a new version gets a new path),
so they go out with `Cache-Control: public, max-age=31536000,
immutable`; RFC 8246 says clients "SHOULD NOT issue a conditional
request" while such a response is fresh. The cache key is the path
alone, so query strings never split the cache.

The viral clip is easy: 300,000 views an hour fetch about 10 Gbit/s,
and request collapsing turns hundreds of requests for a new segment
into one at each edge.

## When a CDN fails

Each CDN's contract covers the whole 200 Gbit/s, not its share. With
Apple's HLS Content Steering (a preliminary specification, as of
December 2026), the multivariant playlist names a steering manifest and
lists each rung once per CDN, each copy tagged with a pathway. When all
of a pathway's variants fail with a network error, the player marks it
"penalized" and moves to the other. Other players get both URLs from the
API and switch after two failed segments. The API also sends new
sessions to the healthy CDN.

B's edges already hold the popular videos, so A's 120 Gbit/s miss there
about as often, but shield B has never seen A's long tail:

```text
A's viewers on B   120 Gbit/s x 30% missed, none hit at shield B = 36
B's own viewers    80 Gbit/s x 30% x 1/3                         = 8
the store                                     44 Gbit/s, 2.2 x normal
```

The store is planned for 2.5 times normal egress and requests.

## When a region fails

Each CDN's origin fails over to the copy. CloudFront's origin groups
wait 30 seconds by default (three attempts of 10 seconds); we set one
attempt of 2 seconds, inside a player's buffer. CloudFront still tries
the primary first on every request, so starts are slower until the
region is declared lost and the copy becomes the primary.

Failed-over requests go "through the secondary origin's Origin Shield"
(as of December 2026), which starts cold, so the copy can see every edge
miss: 60 Gbit/s and 15,000 requests a second, 3 times normal, and is
planned for that. Over 16 hash prefixes that's about 940 a prefix, under
the 11,000 GETs a second S3 handles per partitioned prefix (as of
December 2026).

Videos from the region's last 15 minutes can be missing in the copy
until page 4's reconciler rebuilds them. Take a Saturday peak: 670
matches with 10 plays a day, rebuilt within a day, and clips at 3 times
their average rate, rebuilt first, within an hour, with 100 plays each
in it:

```text
match plays, a month  40,000 x 4.3 weeks x 40 viewers  = about 7 M
clip plays, a month   10 M hours x 60                  = 600 M
allowed to fail       607 M x 0.05%                    = about 300,000
matches lost          670 x 10 plays a day x 1 day     = 6,700
clips lost            3 x 150,000 / 672 = 670, x 100   = 67,000
in all                                                 = about 74,000
```

So the budget holds unless a viral clip is in the window: that one clip
would fail about 300,000 plays in its first hour, a month's allowance.

## Staff-level follow-ups

- **Members-only videos:** signed cookies checked at the edge, kept out
  of the cache key, so every member shares one cached copy.
- **Caches inside ISPs:** Netflix's Open Connect appliances "can be
  embedded in your ISP network" (as of December 2026). At 200 Gbit/s,
  two CDNs are simpler.

Sources: [CloudFront Origin Shield](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html),
[RFC 8246, immutable](https://www.rfc-editor.org/rfc/rfc8246.html),
[Fastly request collapsing](https://www.fastly.com/documentation/guides/concepts/edge-state/cache/request-collapsing/),
[Fastly shielding](https://www.fastly.com/documentation/guides/concepts/shielding/),
[Apple HLS Content Steering](https://developer.apple.com/streaming/HLSContentSteeringSpecification.pdf),
[CloudFront origin failover](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/high_availability_origin_failover.html),
[Amazon S3 performance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html),
[Netflix Open Connect](https://openconnect.netflix.com/en/).
