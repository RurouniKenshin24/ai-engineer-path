# Deep dive: caching timelines

## What is cached

```text
 cache              holds                          size, assumed
 timelines          300 IDs for each weekly user   28 M x 300 x 80 B = 672 GB
 post cache         posts from the last 3 days     15 M x 1 KB = 15 GB
 following lists    each daily user's follows      20 M x 1.2 KB = 24 GB
 session snapshots  ranked IDs, 30 minutes idle    8.3 M x 3.2 KB = 27 GB
 counters           kudos and comments per post    15 M x 2 x 64 B = 2 GB
 pulled authors     in each feed server's memory   under 1 MB

 80 B an entry: about 50 B in Redis's compact listpack encoding, its
   128-entry limit (as of December 2026) raised to 300, plus headroom;
   the default skiplist, about 130 B, would need 1.1 TB (estimates)
 8.3 M sessions: 4,600 opens a second x 1,800 s
 300 entries: 130 ordinary follows x 0.1 posts a day = 13 a day,
   so about three weeks
```

The table lists each cache and its size. Two limits keep timelines, most
of the memory, small: 300 entries, with deeper scrolling read from the
post store (page 7); and timelines only for weekly users, each expiring
7 days after its owner's last open.

```text
 nodes        North America 403 GB / 64 GB a node (assumed) = 7 primaries
              Europe 269 GB / 64 GB                         = 5 primaries
              each with a replica in another zone            = 24 nodes
 per primary  30,000 insert calls / 12 = 2,500 a second at the peak,
              4,600 opens / 12         = 383 timeline reads a second
```

Memory, not load, sizes this tier.

```text
 add(viewer, post, author, arrived)        one script, atomic on its shard
   if timeline:{viewer} doesn't exist: stop          no timeline, no entry
   ZADD timeline:{viewer} NX arrived "post:author"   only if absent
   ZREMRANGEBYRANK timeline:{viewer} 0 -301          keep the newest 300
```

Fan-out calls this script for every follower, 1.8 times the inserts
(17,000 / 0.56).

## A missing timeline

After a week away, or a lost shard, the feed service rebuilds the
timeline from each followed ordinary author's recent posts in the post
store, newest 300 kept. It first creates the timeline with a marker, so
fan-out inserts during the rebuild still land. Its 130 partition reads
are the fan-in page 5 warns of, so it hedges slow ones to another
replica (topic 1, Estimates and scaling basics, page 2) and stops at 30
ms with what has arrived, inside page 4's 75 ms margin. Readers who find
the marker wait (single flight, topic 3, Caching and queues, page 3); a
marker older than 2 seconds counts as abandoned, and the next reader
starts again.

A failed primary's replica takes over in seconds, but it may lack
inserts the old primary acknowledged: Redis replicates asynchronously,
and its cluster specification says such writes can be lost. So the
fan-out consumers, retry queue and new-follow backfill included, rewind
to the log offsets they had committed a minute before the failover and
replay for that shard's viewers; `NX` makes the repeat harmless. That
assumes the replica was under a minute behind, as its monitored
replication offset shows; if it was further behind, or no one can tell,
delete the shard's timelines and let the next opens rebuild them.

Losing both copies loses a twelfth of timelines, 2.3 million users: at
the peak, 383 rebuilds a second of 130 reads each, 50,000 reads a second
(page 3 sizes the post store). Cap rebuilds per server too; past the
cap, a rebuild reads only the 30 most active followed authors.

## Deleted, private and blocked within 60 seconds

Each page fills in its posts from the post cache and drops those
deleted, made "only me" or blocked either way, and authors no longer
followed. Every change deletes the cached post (topic 3, page 2), but a
delete can be lost, so the bound rests on mechanisms that don't need it:

- Cached posts and block lists expire after 20 seconds, and a feed
  server's own copies of hot posts after 2. A failed refill hides the
  post.
- Refills read the primary for authors in the viewer's region, and the
  region's asynchronous copy for the other region's.
- **The cut-off:** every shard of the post and block stores writes a
  heartbeat row each second, and its copy in the other region replays
  changes in commit order (page 3). While a shard's copy is over 30
  seconds behind, that region stops refilling from it and hides its
  authors' posts.

```text
 the worst case, for a change made in the other region
   the copy's lag, at most, before the cut-off trips     30 s
   heartbeats each second, checked each second         +  2 s
   a cached post filled from it just before that       + 20 s
   a feed server's own copy of a hot post              +  2 s
   total                                                 54 s, under 60
 within one region: 20 + 2                               22 s
```

During a long cut between regions, Europeans see only European authors:
a CAP choice (topic 4, Consistency and reliability), privacy over
completeness.

## What a staff-level interviewer adds

- *"A region fails at its peak?"* North America's users have no
  timelines in Europe: 2,760 rebuilds a second, 359,000 reads, or 83,000
  capped at 30 authors. Copying timelines to both regions avoids it, at
  twice the memory and inserts.
- *"Cut the memory bill?"* Keep 200 entries, or keep timelines in a
  wide-column store on SSD, sorted by arrival: far cheaper per gigabyte,
  nothing to rebuild, a few milliseconds a read.
- *"A new follow?"* A follow-log consumer copies the author's last 10
  posts in.

Sources: [Redis ZADD](https://redis.io/docs/latest/commands/zadd/),
[Redis ZREMRANGEBYRANK](https://redis.io/docs/latest/commands/zremrangebyrank/),
[Redis memory optimization](https://redis.io/docs/latest/operate/oss_and_stack/management/optimization/memory-optimization/),
[Redis Cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/).
