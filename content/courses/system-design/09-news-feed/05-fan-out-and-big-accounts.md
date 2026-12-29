# Deep dive: fan-out and big accounts

Fan-out on write, or push, copies a post's ID into every follower's
timeline when it is posted. Fan-out on read, or pull, stores each post
once, in its author's list, and merges the lists of everyone the viewer
follows at each open.

## The costs

Assume followers are as active as accounts in general, so 56% of
follows (28 of 50 million) lead to someone active this week, and only
they get entries.

```text
                     inserts a day           at the peak   each feed open
 push everything     2.65 B x 0.56 = 1.5 B   69,000 a s    1 timeline
 pull everything     none                    none          150 lists
 push, but pull the  650 M x 0.56 = 364 M    17,000 a s    1 timeline and
 5,000 big accounts                                        20 lists
```

The table compares inserts and reads per open.

Pure push breaks on big accounts. Assume the fan-out tier can make
200,000 insert calls a second beyond its normal load: one post from the
largest account means 12 million calls, 6.7 million of them inserts,
taking 60 seconds of the 10 allowed. Big accounts would also fill three
quarters of entries, crowding friends out of capped timelines. Pure pull
breaks the other way: 4,600 opens x 150 = 690,000 list reads a second at
the peak, each waiting for the slowest of up to 150 (topic 1, Estimates
and scaling basics, page 2).

## The hybrid

- **Pulled accounts.** Accounts with 100,000 followers or more are not
  fanned out. Every feed server keeps their IDs and last 3 days of
  posts, read from the post log within about a second: 5,000 x 6 posts x
  16 bytes, under 1 MB.
- **The merge.** A feed open takes the viewer's pulled follows, 20 on
  average, merges their posts with the timeline and drops repeated IDs.
- **The largest push** is now 100,000 calls, 56,000 of them inserts:
  0.5 s.
- **Crossing the line.** An account becomes pulled at 100,000 and pushed
  only below 80,000, so it doesn't flip daily. Once pulled, its pushed
  entries age out and the merge drops the overlap. Once pushed, readers
  keep merging it for 3 days, so posts made while pulled stay visible.

## The pipeline, and its failures

```text
 post log          fan-out worker            follow store    timeline cache
    │── post p by a ──►│                           │                │
    │                  │── a's followers here ────►│                │
    │                  │◄── 5,000 IDs ─────────────│                │
    │                  │── add p where a timeline exists ──────────►│
    │                  │   (batched by shard), then the next 5,000  │
    │◄─ commit offset ─│                                            │
```

In the sequence, a worker pages through the author's followers here,
adds the post to each existing timeline (page 6), and only then
commits its offset.

- **A crash before the commit** re-runs the post (at-least-once, topic
  3, Caching and queues). The insert adds only absent members (in Redis,
  `ZADD` with `NX`), so a re-run neither duplicates an entry nor moves it
  up.
- **Big fan-outs are split** into messages of 5,000 followers, so a
  crash repeats at most 5,000 inserts.
- **A cache shard down:** workers retry with backoff, then park the
  task. After an hour, it is dropped and that shard's timelines deleted
  once it answers; the next opens rebuild them, post included (page 6).
- **Late posts spend page 2's freshness budget,** so alert on the oldest
  unprocessed post's age.

**Alternatives.** Pull everything wins when storage dominates:
LinkedIn's 2016 FollowFeed post describes feeds built at read time on
index nodes that score in parallel, and cites precomputed feeds' data,
62 times bigger, as one reason. Facebook's 2015 Multifeed post describes
aggregators reading friends' recent actions from in-memory leaf servers
per request. Push everything wins when no account is big, as with capped
friend lists. Topic 7, Chat app like WhatsApp, splits groups by size
likewise.

## What a staff-level interviewer adds

- *"Why count only followers?"* Pushing costs followers times posts:
  90,000 followers and 30 posts a day cost more than 200,000 and one.
  Pull by that product, with a follower cap.
- *"Two regions?"* Each fans out to its own followers from its copy of
  the log; a broken link delays only the other region's posts, about 58 x
  3,600 = 209,000 an hour, from the same budget.
- *"Bots follow one account?"* Rate-limit follows (topic 6, Rate
  limiter as a service); past 100,000 it is pulled anyway.

Sources: [LinkedIn, FollowFeed](https://www.linkedin.com/blog/engineering/feed/followfeed-linkedin-s-feed-made-faster-and-smarter),
[Facebook, Serving Multifeed](https://engineering.fb.com/2015/03/10/production-engineering/serving-facebook-multifeed-efficiency-performance-gains-through-redesign/),
[Redis ZADD](https://redis.io/docs/latest/commands/zadd/).
