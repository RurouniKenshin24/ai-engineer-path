# The API and the data model

## The API

Apps call a versioned JSON API. Video bytes never pass through it: parts
go straight to the object store, and segments come from a CDN.

```text
POST   /v1/videos                 start an upload (club staff)
       Idempotency-Key: up-2207
       {"club_id": "c-512", "title": "U14 v Riverside", "kind": "match",
        "bytes": 7500000000}
   →   201 {"video_id": "v-81234", "part_bytes": 16777216,
            "parts": [{"n": 1, "url": "…"}, …]}       signed part URLs
POST   /v1/videos/{id}/parts      fresh signed URLs for missing parts
POST   /v1/videos/{id}/complete   {"parts": [{"n": 1, "etag": "…"}, …]}
   →   202 {"state": "processing"}
GET    /v1/videos/{id}            state, playback URLs, views
   →   200 {"state": "playable", "views": 1204, "source_safe": true,
            "hls": "https://v.cdn-a.example/7/v-81234/p1/main.m3u8",
            "dash": "https://v.cdn-a.example/7/v-81234/p1/main.mpd"}
DELETE /v1/videos/{id}            remove (club admins, moderators)
POST   /v1/views                  {"view_id": "vw-41k9", "video_id": …}
GET    /v1/clubs/{id}/views?month=2027-01     views per video, a month
```

A 7.5 GB match goes up in 448 parts of 16 MiB, each through a signed URL
that expires within the hour. After a dropped connection the app asks for
fresh URLs for the parts still missing; topic 12, File sync like Dropbox,
covers resuming in depth. The idempotency key makes a retried create
return the same video (topic 3, Caching and queues), and a repeated
`complete` returns the current state. The app keeps its own file until
`source_safe` is true (page 4). Playback URLs carry a playlist version,
`p1`, `p2` and so on (page 6 says why). The player makes one random
`view_id` per playback and resends it on every retry.

## The data model

```text
videos              PostgreSQL, key video_id
  video_id      v-81234            club_id  c-512      kind  match | clip
  state         uploading | processing | playable | ready
                | failed | removed | abandoned
  source_key    src/7/v-81234/source            never changed
  duration_s    6,000
  fast_left     tasks left before playable      101 here; null until probed
  ladder_left   tasks left before ready         100 here
  playlist_ver  0; 2 x gen - 1 once playable; 2 x gen once ready
  gen           1; a pruning, or a repair after a region loss (page 4), adds 1
  source_safe   false until the second region holds the source

tasks               key (video_id, lane, chunk)
  lane          fast: rung 3, and the audio as chunk 0 | ladder: the rest
  state         queued | running | done | failed | cancelled
  worker_id, lease_until
  attempts      claims so far; each claim writes under its own prefix
  output_prefix the accepted claim's, set at finish: g1-c017-a2 is gen 1,
                chunk 17, attempt 2, under each rung's folder
  max_attempts  3; one more after a hand-back, 3 more after a repair

view_counts         key (video_id, day), in the analytics store
  views, unique_sketch
```

The `7` in the keys is a character of a hash of the video ID. It spreads
writes over many key prefixes, which page 4 shows matters.

## The atomic steps

Two actors can try to change the same row, so each change is decided by a
conditional update, and the one that matches 0 rows backs off:

```text
-- complete call, the store's "created" event or the sweeper: one wins
UPDATE videos SET state = 'processing'
 WHERE video_id = 'v-81234' AND state = 'uploading';

-- the probe, delivered at least once: a second run changes nothing
UPDATE videos SET fast_left = 101, ladder_left = 100
 WHERE video_id = 'v-81234' AND fast_left IS NULL;
INSERT INTO tasks … ON CONFLICT DO NOTHING;        -- same transaction

-- a worker claims chunk 17 of the fast lane
UPDATE tasks SET state = 'running', worker_id = 'enc-7', attempts =
       attempts + 1, lease_until = now() + interval '3 minutes'
 WHERE video_id = 'v-81234' AND lane = 'fast' AND chunk = 17
   AND attempts < max_attempts
   AND (state = 'queued' OR (state = 'running' AND lease_until < now()));

-- it finishes: the count drops only if this worker still holds the task
WITH t AS (
  UPDATE tasks SET state = 'done', output_prefix = 'g1-c017-a2'
   WHERE video_id = 'v-81234' AND lane = 'fast' AND chunk = 17
     AND state = 'running' AND worker_id = 'enc-7'
  RETURNING 1)
UPDATE videos SET fast_left = fast_left - 1
 WHERE video_id = 'v-81234' AND EXISTS (SELECT 1 FROM t)
RETURNING fast_left, ladder_left, gen;
-- fast_left now 0: an outbox row for version 2 x gen - 1 (1 at first)
-- a ladder finish decrements ladder_left instead; whichever finish
-- leaves both at 0 adds a row for version 2 x gen (2 at first)

-- the packager, once version :v's playlists are written
-- (:new_state is playable for an odd version, ready for an even one)
UPDATE videos SET state = :new_state, playlist_ver = :v
 WHERE video_id = 'v-81234' AND playlist_ver < :v
   AND :v > 2 * gen - 2               -- a version of the current gen
   AND state IN ('processing', 'playable');
```

Both lanes decrement the same row, so its lock orders them, and exactly
one transaction sees both counts reach 0 and asks for version 2, whichever
lane finishes last. Version 2 lists rung 3, so it never comes before the
fast lane is done. If version 2 lands first, version 1's update matches
nothing, and so does a request left from an older `gen` (page 4) or for
a removed video. The packager builds each playlist from the tasks'
`output_prefix` values. Outbox rows (topic 3) carry each request to the
packager at least once.

Every state has a way out. The queue redelivers a message not
acknowledged within 4 minutes, after its 3-minute lease has expired. A
sweeper, once a minute, moves to `processing` any upload open over 5
minutes whose source exists, fails tasks whose last lease expired,
re-sends lost messages, and abandons uploads still open after 8 days, a
day after a store rule aborts multipart uploads unfinished for 7 (topic
12).

A relational database fits: transactions across a task and its video, and
a few hundred task changes a second at the peak. A workflow engine such as
Temporal or AWS Step Functions keeps the same state for you; it wins when
pipelines grow branches and the team would rather not write sweepers.

## Counting views

A view counts once 10 seconds have played, which leaves out autoplay
previews, scroll-pasts, accidental taps and most simple bots. The player
sends its `view_id` then, and again until acknowledged. The aggregator
reads the events from a log in batches, records each `view_id` it hasn't
seen and adds to the count in one transaction, as topic 5, URL
shortener, does for clicks. A device watching again within 30 minutes
counts once, keyed by an HMAC of its device ID with a secret key, never
the ID itself; each event carries that hash. The public count is
refreshed every minute and cached, so it's approximate and a little
behind. The viral clip sends 83 events a second, 5,000 a minute into one
row, so the sharded counters of topic 6, Rate limiter as a service,
aren't needed. The sponsors' report is recomputed nightly from the stored
events with both rules, `view_id` and the 30-minute rule; a month closes
3 days after it ends, so late events still count. Unique viewers come
from a HyperLogLog sketch (topic 5).

Sources: [Temporal documentation](https://docs.temporal.io/),
[AWS Step Functions](https://docs.aws.amazon.com/step-functions/latest/dg/welcome.html).
