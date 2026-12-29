# Requirements and estimates

## Functional requirements

- Show a person's home feed: posts from the accounts they follow, and
  their own, ranked best first by default or newest first ("Latest").
- Page through it with a cursor, and show a count of posts that arrived
  since it was opened, with pull to refresh.
- Create a post, choosing who sees it: everyone, followers or only me.
  Edit or delete it later.
- Follow and unfollow; private accounts approve followers first. Block an
  account.
- Show each post's kudos and comment counts, and whether the viewer gave
  kudos.

## Non-functional requirements

- **Latency:** 200 ms for the first page and 100 ms for later ones, at
  the 99th percentile, measured at the server. One limit: after a whole
  region fails, its users' first feeds in the other region can be slow
  or incomplete for a while, as capped rebuilds load the post store
  (page 6).
- **Freshness:** 10 seconds for 99% of posts, counted over a month's
  posts. Failures spend this budget: 1% of 150 million posts is 1.5
  million. A 30-minute fan-out stop at the peak delays 230 x 1,800 =
  414,000 posts, and draining their 54 million insert calls at page 5's
  200,000 a second delays 4.5 minutes' more: about 476,000 a stop. Three
  fit in a month; four don't.
- **No post lost:** a post is stored in two zones before its author sees
  "posted", and fan-out is at-least-once (page 5). One limit: a region
  destroyed for good loses the posts it hadn't yet copied to the other,
  about the last second's.
- **Consistency:** the feed may be seconds stale, as topic 4,
  Consistency and reliability, allows for feeds. Two exceptions: authors
  see their own new post at once, and deletions, "only me" and blocks
  hold within 60 seconds (page 6). That bound covers what servers send:
  a post already on a phone stays until the feed is refreshed.
- **Stability:** never a post twice in one feed session. Skips are
  allowed only when the session's saved ranking or the viewer's timeline
  is lost, or a slow source misses a deep page's deadline (page 7).
- **Availability:** 99.9% of a month's feed page loads, counted by
  requests (page 4). Reading the feed must not depend on the fan-out
  pipeline. The new-posts poll is best effort: a failed one waits for
  the next.

## Scope cuts

- Suggested posts from accounts the viewer doesn't follow, and ads.
- Push notifications about new posts: topic 10, Notification system.
- Storing and resizing photos and maps: an object store behind a CDN
  (topic 1, Estimates and scaling basics).
- Comment threads and kudos counters; counters on hot posts are hot keys
  (topic 2, Data).
- Feeds for clubs and races, search, and content moderation.

## Estimates

Adding the two regions' peaks, which fall at different hours, overstates
the global peak: safe for sizing.

```text
posts            5,000,000 / 86,400             = 58 a second
                 peak x 4                       = about 230 a second
feed opens       20,000,000 x 5                 = 100 million a day
                 / 86,400 x 4                   = about 4,600 a second
page loads       100 million x 3                = 300 million a day
                 / 86,400 x 4                   = about 13,900 a second
new-post polls   one a minute, in sessions of   = 200 million a day
                 about 2 minutes: 100 M x 2       about 9,300 a second
follows          50,000,000 x 150               = 7.5 billion
  to big accounts                                 1 billion
  to the others  6.5 billion / 50 million       = 130 followers each
```

If every post were copied into every follower's timeline:

```text
ordinary posts    about 5,000,000 x 130         = 650 million a day
big accounts      5,000 x 2 posts x 200,000     = 2 billion a day
                  (1 billion followers / 5,000 = 200,000 each)
the largest account's one post                  = 12 million copies
```

Big accounts write 0.2% of posts (10,000 of 5 million) but would cause
75% of the copies (2 of 2.65 billion).

```text
posts        5,000,000 x 1 KB             = 5 GB a day, 1.8 TB a year
             with 3 copies                = about 5.5 TB a year
follow rows  7.5 billion x 2 tables x 50 B = 750 GB before copies
timelines    28 million x 300 x 80 B       = 672 GB of memory (page 6)
```

Assumptions: 1 KB a post without photos, 50 bytes a follow row with its
index, and 80 bytes a timeline entry with the store's overhead (page 6).

```text
at the peak    filling in pages     13,900 x 20     = 278,000 posts a s
               ranking (page 4)     4,600 x 400     = 1.84 M candidates a s
post store     refills of ordinary posts, 300 of
               about 400 candidates: 0.75 x 278,000 = about 210,000 reads a s
               big accounts' posts: 30,000 / 20 s   = 1,500 reads a s
follow store   fan-out, 5,000 followers a read      = a few hundred a s
```

The block sizes the shared stores at the peak. Cached posts expire
after 20 seconds (page 6), and an ordinary post reaches about 73 active
followers over days, so it is rarely shown twice in 20 seconds: nearly
every showing costs a refill.

What the numbers decide: page loads outnumber posts 60 to 1 (13,900 to
230), so do the work when posting, not when reading. But big accounts
multiply that work, which page 5 handles, and timelines, not posts, are
the memory to watch.
