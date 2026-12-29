# Deep dive: cursor pagination

## Why not offsets

Offset pagination asks for "20 posts after the first 40". If 3 posts
arrive at the top while page 2 is on screen, page 3 repeats 3; a
deletion above the reader skips one. Deep pages cost more too:
PostgreSQL's documentation notes, as of December 2026, that rows skipped
by an offset are still computed inside the server. A cursor names a
position instead; Slack's 2017 post on its API weighs the same
trade-off.

## Latest: a keyset cursor

Timeline entries are ordered by arrival time, then post ID: a unique
pair. The cursor holds the last entry's pair; the next page is the 20
entries strictly older. New arrivals sort above it and can't shift a
page; a deleted post is absent.

```text
 cursor, decoded  {"v": 1, "mode": "latest", "viewer": "42",
                   "t": 1798455600123, "id": "2137503827358646273",
                   "exp": 1798459200}, then an HMAC over it
 next page        WHERE viewer = 42 AND (arrived, post_id) < (:t, :id)
                  ORDER BY arrived DESC, post_id DESC LIMIT 20
```

The block shows a cursor's contents and the query, for a timeline table
indexed on (viewer, arrived, post_id).

Why arrival time? A post can reach a timeline late, after a fan-out
retry. Ordered by post time, it would land below the reader, unseen this
session; by arrival, it lands at the top, where the new-posts count
offers it. Pulled posts take the time their region's log copy appended
them, the same on every feed server; rebuilt entries, their post time.

Each source covers a span: the timeline its 300 entries, the pulled
lists 3 days. Past a span, the page reads that source from the post
store: the 20 or so pulled authors' partitions after 3 days, every
followed author's past the 300 entries. Hedged, with a deadline (page
6), that takes about 50 ms at the 99th percentile (assumed), within a
later page's 100 ms; a source that misses the deadline is left out, a
skip page 2 allows. The app drops repeats at that seam, as in every mode.

## Ranked: a session snapshot

Scores change between pages as kudos arrive and posts age, so a cursor
of "score below 0.83" would repeat posts whose score fell and skip those
whose score rose. Instead, the first page ranks the 400 or so candidates
once and saves the ranked IDs as a session snapshot, 3.2 KB, kept 30
minutes after the last page.

```text
 app                          feed service                    caches
  │── GET feed ──────────────────►│── timeline, pulled posts ─────►│
  │                               │   rank 400 candidates          │
  │                               │── save snapshot s7, 400 IDs ──►│
  │◄── page 1, cursor (s7, 20) ───│                                │
  │── GET feed, cursor (s7, 20) ─►│── read s7, IDs 21 to 40 ──────►│
  │◄── page 2, cursor (s7, 40) ───│   fill in, drop hidden posts   │
  │── GET new, since s7 ─────────►│── count arrivals after s7 ────►│
  │◄── {"count": 3} ──────────────│                                │
```

The sequence shows snapshot s7 saved, paged through and counted
against.

- **Hidden posts:** filling in drops posts hidden since the snapshot,
  topping the page up from the next IDs.
- **New posts:** the snapshot records the newest arrival it saw. Tapping
  "3 new posts" starts a new session at the top.
- **Past its 400 IDs,** about 20 pages, the feed goes on as Latest, its
  cursor holding a pair per source, so each resumes below its own: the
  timeline's oldest candidate, and 3 days ago for pulled authors. The
  app drops repeats.
- **A lost snapshot,** after a cache failover or 30 idle minutes: the
  app still drops IDs it has shown this session, so nothing shows twice.
  The server ranks afresh, and a post may be skipped, as page 2 allows.

**Alternatives.** The app can hold the ranking: the first response
returns all 400 IDs, and later calls ask for posts by ID; nothing on the
server to lose, but old apps pin the format. Or rank each page afresh,
excluding IDs shown: fresher, for three times the scoring at 3 pages
an open.

## What a staff-level interviewer adds

- *"Jump to last Sunday?"* Latest can: its cursor is a time. Ranked
  can't.
- *"After a region failover?"* Snapshots live in the home region: the
  app starts a new session and keeps dropping repeats.
- *"What do snapshots cost?"* 27 GB (page 6); keeping the top 200 IDs
  halves it, and few read past 10 pages.

Sources: [PostgreSQL, LIMIT and OFFSET](https://www.postgresql.org/docs/current/queries-limit.html),
[Slack Engineering, Evolving API Pagination at Slack](https://slack.engineering/evolving-api-pagination-at-slack/).
