# The API and the data model

## The API

The calls, with a sample response:

```text
 GET /v1/feed?mode=ranked&limit=20&cursor=<opaque>
 -> 200 {"posts": [20 posts, each with author, stats, photo URLs,
                   kudos and comment counts, and the viewer's kudos],
         "next_cursor": "<opaque cursor>",
         "newest": "<opaque marker>"}

 GET /v1/feed/new?since=<newest>      -> 200 {"count": 7}

 POST /v1/posts                        Idempotency-Key: <a UUID per post>
      {"activity_id": "...", "caption": "...", "visibility": "followers"}
 -> 201 {"post_id": "2137503827358646273"}

 PATCH  /v1/posts/{id}  {"visibility": "only_me"}
 DELETE /v1/posts/{id}
 PUT    /v1/follows/{account_id}     DELETE /v1/follows/{account_id}
 PUT    /v1/blocks/{account_id}
```

- `mode` is `ranked` or `latest`. There are no page numbers. The cursor
  is opaque and signed with an HMAC: the server can change what is
  inside, and no one can forge another viewer's. A ranked cursor holds
  the session, position, viewer and expiry; page 7 shows a Latest one.
- `newest` marks where this session's feed starts; while the feed is on
  screen, the app polls the `new` call with it once a minute to show "7
  new posts".
- Creating a post takes an idempotency key (topic 3, Caching and
  queues), so a retry on one bar of signal at the finish line doesn't
  post twice.
- `PUT` makes following idempotent: following twice is still one follow.
- IDs travel as strings. They are 64-bit integers, and JavaScript numbers
  are exact only up to 2^53 - 1.

## The data model

```text
 posts               post store, partitioned by author_id
   author_id         bigint     partition key
   post_id           bigint     sort key, newest first
   visibility        everyone | followers | only_me
   deleted_at        timestamp, null while the post is live
   activity, caption, photo keys                  about 1 KB

 followers           follow store, partitioned by (author_id, region)
   author_id, follower_region, follower_id, created_at
 following           partitioned by viewer_id
   viewer_id, author_id, created_at
 blocks              one row each way, partitioned by account_id

 timeline:{viewer}   timeline cache: a sorted set
   member            post_id:author_id
   score             when the entry arrived, in milliseconds
   kept              the newest 300; the key expires 7 days after
                     the viewer last opened the feed

 snapshot:{viewer}:{session}   ranked post IDs, 30 minutes idle
 pulled authors      about 5,000 account IDs, in every feed server
```

The schema lists each store, its keys and what a record holds.

**Post IDs** are time-ordered. Snowflake's layout, as Twitter published
it in 2010, packs 41 bits of milliseconds, 10 bits of machine and 12
bits of sequence into 64 bits; machines need no coordination, and its
README promises order only within about a second. UUIDv7 (RFC 9562) does
the same in 128 bits. With the ID as the sort key, an author's recent
posts are one partition read, newest first: the profile page, the
rebuilds on page 6 and the pulled authors on page 5 all use it.

**Followers are stored twice:** by author, with the follower's region in
the key, so each region's fan-out reads only its own followers; and by
viewer, for the read path. The largest account's 12 million followers
would make one huge partition: add a bucket number to its key, the split
topic 2, Data, uses for hot keys. Fan-out never reads it, since big
accounts are pulled (page 5).

**Timelines hold IDs, not posts.** Each post has one copy to change or
delete, and every page re-reads it (page 6). The score is the arrival
time rather than the post ID: sorted-set scores are doubles, exact only
up to 2^53, as of December 2026 in Redis's documentation, and arrival
order also catches posts that reach a timeline late (page 7).

**Which stores?** Posts and follows are read by key and by range within
one partition, at high rates. Follows can live in a wide-column store,
such as Cassandra, ScyllaDB or DynamoDB, or in sharded PostgreSQL or
MySQL. Posts and blocks need more: page 6's privacy bound needs each
region's copy of a shard to replay its changes in commit order, with a
heartbeat row per shard. Sharded PostgreSQL or MySQL replicas do that.
The wide-column stores copy each item on its own, so a fresh heartbeat
proves nothing about a delete still in flight. Every store acknowledges
a write once either of two replicas in other zones has it (page 4).

At the peak the post store serves about 210,000 refills a second (page
2), from the last 3 days' 15 GB. After a cache shard is lost, rebuilds
add 50,000 reads a second (page 6) that reach back as far as a timeline
does, about three weeks: 115 GB before copies. Keep those three weeks in
memory, about 7 GB on each of 16 shards (assumed), each then serving
16,000 of the 260,000 reads a second.

The timeline cache can be Redis or Valkey; page 6 weighs a store on SSD
instead. Kudos and comment counts are separate counters, read when a
page is filled in.

Sources: [Snowflake README, 2010](https://github.com/twitter-archive/snowflake/tree/snowflake-2010),
[RFC 9562, UUIDs](https://www.rfc-editor.org/rfc/rfc9562.html),
[MDN, Number.MAX_SAFE_INTEGER](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Number/MAX_SAFE_INTEGER),
[Redis ZADD](https://redis.io/docs/latest/commands/zadd/).
