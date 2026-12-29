# The high-level design

```text
 apps
  │ post
  ▼
 ┌──────────────┐ post + outbox ┌────────────┐ relay ┌──────────┐
 │ post service ├──────────────►│ post store ├──────►│ post log │
 └──────────────┘  one commit   └────────────┘       └──┬────┬──┘
                                                         │    │
                                                         │    │
                                                         │    │
                    ┌──── big authors' posts ────────────┘    ▼
                    ▼                               ┌──────────────┐
 apps ─ feed ─►┌──────────────┐ reads ┌──────────┐  │ fan-out      │
               │ feed service ├──────►│ timeline │◄─┤ workers      │
               │ and ranker   │       │ cache    │  └──────┬───────┘
               └──────┬───────┘       └──────────┘         │ reads followers
                      ▼                                    ▼
          post cache, counters,                      follow store
          session snapshots
```

The diagram shows one region; the other is the same, and the post log is
copied between them. Ordinary authors' posts are fanned out into their
followers' timelines; big authors' posts skip fan-out, and every feed
server merges them in when a feed is read.

## A post, step by step

1. The post service stores the post and an outbox row in one
   transaction, then answers 201, and the author's app shows the post.
2. A relay publishes the row to the post log, keyed by author, so one
   author's events stay in order (topic 3, Caching and queues, page 5).
3. If the author is one of the 5,000 or so pulled accounts, feed servers
   add the post to lists they keep in memory. Otherwise fan-out workers
   read the author's followers in this region and add the post's ID to
   each one's timeline (page 5).
4. The log is copied to the other region, where its fan-out workers and
   feed servers do the same for their own users.

```text
 time to reach feeds, p99 (assumed)        this region   the other region
 relay, from the outbox to the log           0.1 s          0.1 s
 copy of the log to the other region           -            1 s
 fan-out, at most 100,000 calls (page 5)     0.5 s          0.5 s
   or feed servers read a pulled post        1 s            1 s
 total, at most                              1.1 s          2.1 s, of 10
```

The block sums a post's path to its followers' feeds; the rest of the 10
seconds absorbs queues at the peak, and failures spend it (page 2).

## A feed open, step by step

```text
 step                                         p99 budget (assumed)
 1  authenticate, find the viewer's session     5 ms
 2  timeline (300 IDs) and following list       5 ms    in parallel
 3  pulled authors' posts, the viewer's own     5 ms
 4  features for about 400 candidates          20 ms
 5  score, apply rules, save the snapshot      70 ms
 6  fill in 20 posts, drop hidden ones         20 ms
    total                                     125 ms    of the 200 ms
```

The budget lists a first page's six steps. Adding 99th percentiles
usually overstates the total, so the budget is safe, and it leaves 75 ms
for a timeline that must be rebuilt (page 6). Pulled authors' posts come
from the feed server's memory; the viewer's own recent posts come from
their region's primary copy, so authors see their new post at once. If that
read fails, the page loads without them. A later page reads the next 20 IDs
from the session snapshot and fills them in: about 30 ms of its 100.

## Ranking

Ranking is a product and machine-learning problem as much as a systems
one; in an interview, give the pipeline's shape and budget:

- **Candidates:** the 300 timeline entries, pulled authors' posts from
  the last 3 days and the viewer's own: about 400.
- **Features:** each post's age, kudos and comments so far, activity
  type, whether the viewer saw it before, and the viewer's affinity with
  its author (kudos given in 90 days, recomputed hourly).
- **Score:** start with a formula, such as affinity times engagement
  times a decay with age. Later, a model predicts the chance of kudos, a
  comment or opening the activity, and a weighted sum combines them.
  Meta's 2021 post on Facebook's feed describes such a weighted sum of
  predicted actions, after a lightweight pass keeps about 500 posts.
- **Rules:** at most two posts in a row from one author, and posts from
  the last hour kept near the top.

At the peak that is 4,600 x 400 = 1.84 million candidates scored a
second, so the scoring fleet is sized for it. A first page waits at most
70 ms for scores, then falls back to newest first: a slow ranker costs
relevance, not requests. With thousands of candidates, add a cheap first
stage, as YouTube's 2016 paper does by splitting candidate generation
from ranking. X's For You code, released in January 2026, keeps recent
posts in memory as they are published and, as of December 2026, ranks
candidates with one transformer model, combining its predicted actions
in a weighted sum. Changes ship behind A/B tests that watch engagement
and long-term retention, and the "Latest" switch stays.

## Losing a zone

Each region runs every tier in three zones, sized so that two carry the
peak, and keeps each store's replicas and each cache's replica in zones
other than its primary's (page 3).

```text
 constraint  normal case                    one zone lost
 fast        125 ms of 200                  two zones carry the peak
 fresh       2.1 s of 10                    log consumers and cache primaries
                                            move in ~10 s: 230 x 10 = 2,300
                                            posts late; post-store primaries
                                            in 30 s (assumed): 230 x 30 / 3
                                            = 2,300 more
 private     22 s, or 54 s across regions   a failed refill hides the post;
             (page 6)                       expiry still bounds every copy
 stable      one snapshot a session         one lost in a failover: no
                                            repeats, a skip page 2 allows
 available   9 million failures allowed     ~93,000 fail (below)
```

The table checks page 1's constraints; 4,600 late posts are a sliver of
page 2's 1.5 million. A month has 300 million x 30 = 9 billion page
loads, so 0.1% allows 9 million failures. Losing a zone fails a third of
requests for about 10 seconds (assumed) while load balancers stop
sending to it, and 10 more while a third of cache primaries fail over:
13,900 x 20 / 3 = 93,000. A slow ranker or a missing timeline fails
nothing: the page falls back to newest first or is rebuilt.

Sources: [Meta, How machine learning powers Facebook's News Feed ranking algorithm](https://engineering.fb.com/2021/01/26/core-infra/news-feed-ranking/),
[X For You feed algorithm (GitHub)](https://github.com/xai-org/x-algorithm),
[Deep Neural Networks for YouTube Recommendations](https://research.google/pubs/deep-neural-networks-for-youtube-recommendations/).
