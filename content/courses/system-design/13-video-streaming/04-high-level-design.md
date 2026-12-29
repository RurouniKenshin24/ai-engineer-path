# The high-level design

Uploads and playback meet in the object store.

```text
 club app ──► upload API ──► metadata DB ◄──────────────── video API
    │                        videos, tasks                     ▲
    │ parts                       │ outbox                     │
    ▼                             ▼                            │
 ┌────────────────┐             probe ──► fast queue           │
 │ object store   │                       ladder queue         │
 │                │                            │               │
 │ sources        │──── a chunk's source ──► encoders          │
 │ segments       │◄─── its segments, each rung ┘              │
 │ playlists      │◄─── packager, once a lane is done          │
 │                │                                            │
 └────────────────┘──► copy in a second region                 │
     ▲ misses only                                             │
 shields ◄── CDN A and CDN B edges ◄────────── viewer app ─────┘
                                                   │ at 10 s
                                                   ▼
                         view events ──► log ──► aggregator ──► counts
```

The diagram shows the app sending parts to the store and state to the
upload API. A probe turns each upload into tasks; encoders write each
chunk's segments, and a packager the playlists. Viewers get a playlist
from the video API and fetch from CDN edges, whose misses pass a shield,
and send a view event at 10 seconds.

## An upload, step by step

```text
 1  app ──► upload API         POST /v1/videos
 2  upload API ──► DB          insert v-81234, state uploading
 3  upload API ──► app         signed URLs for 448 parts
 4  app ──► object store       PUT the parts, resuming after drops
 5  app ──► upload API         complete, with each part's checksum
 6  upload API ──► store       complete the multipart upload
 7  upload API ──► DB          uploading → processing, outbox: probe
 8  store ──► event queue      object created: same update, 0 rows
 9  probe ──► DB               201 tasks: rung 3, audio, the ladder
```

It runs from the first call to queued tasks. Step 7 follows step 6, so
the row changes only once the store holds the whole file in three zones.
If the API dies between them, step 8 makes the change: S3's event
notifications are "designed to be delivered at least once" (as of
December 2026), and the sweeper (page 3) catches the rest. The probe
reads only the file's index and refuses files that aren't video.

At the Saturday peak the store takes about 330 part writes a second, and
encoders add up to 7,800 (0.74 matches a second, 10,500 files each). S3
handles "at least 3,500 PUT/COPY/POST/DELETE" a second per partitioned
prefix (as of December 2026), hence the hash character.

## A play and a removal, step by step

```text
 1  phone ──► video API         GET /v1/videos/v-81234: ready, p2
 2  phone ──► CDN A edge        p2/main.m3u8, then p2/r3.m3u8
 3  phone ──► CDN A edge        rung 3's init and first segments
 4  edge ──► shield ──► store   only on a miss
 5  phone                       plays after one segment, then adapts
 6  phone ──► view API          after 10 s watched: one view event

 1  API ──► DB                  removed; open tasks cancelled
 2  API ──► both regions        delete source, segments, playlists
 3  API ──► CDN A and CDN B     purge the video's prefix
 4  sweeper, 20 minutes later   delete and purge again
```

A play gets only its playlist version from the API. A removal stops new
plays at once: the API stops handing out URLs. Unlike signed URLs, ours
are public, so a purged edge would refill from the store: every version
of each file is deleted in each region, as S3 doesn't replicate a delete
that names a version, or by default a delete marker (as of December
2026). Encoders and the packager check the row first and stop after a
3-minute lease, so the second pass, after replication's 15 minutes,
removes anything a late one wrote. Each purge clears the edges; only
copies in a browser remain.

## Where the state lives

- **The metadata DB**, PostgreSQL for example, commits once either of two
  standbys in other zones has a change (topic 2, Data), and keeps an
  asynchronous replica in a second region.
- **The object store** keeps everything in at least three zones; S3 is
  "designed to sustain data in the event of the loss of an entire" zone
  (as of December 2026). `source_safe` turns true once a HEAD of the
  source returns `x-amz-replication-status: COMPLETED`.
- **Queues** hold pointers, rebuilt from rows; **CDN caches** are copies.

Replication to the second region moves about 800 TB a week: 10.6 Gbit/s
on average, several times that on Saturday evenings. S3's Replication
Time Control copies 99.9% of objects within 15 minutes, but its
guarantee doesn't apply above a default 1 Gbit/s quota (as of December
2026): raise it before launch.

## After a region loss

```text
 1  promote the DB replica      its last seconds of changes are lost
 2  sources with no row         rows recreated from object metadata
 3  every uploading row         a new multipart upload in the copy; the
                                app sends every part again
 4  rows changed in the last    removed: delete and purge again; failed
    30 minutes                  or abandoned: left alone; others below
 5  source missing              tasks deleted, counts null, gen + 1,
                                back to uploading; the app sends it again
 6  outputs or current          missing tasks queued again, counts reset,
    playlists missing           gen + 1, back to processing
 7  packager                    versions 3 and 4 (gen 2), new paths
```

The promoted database can be ahead of the copy. A reconciler checks
videos changed in the 30 minutes before the loss, twice RTC's 15-minute
bound: it HEADs the source and the current playlists, written last, and
lists each task's `output_prefix`. Each reset counts tasks inside its
transaction and is conditional on the state it read; if a removal or the
packager changed the state first, it reads the row again. A club whose
source is missing still has its file (`source_safe` was false). The
reset follows page 3's outbox rule, so a lane with nothing to redo asks
for its version at once, and new `gen` paths overwrite no cached file.

Two limits remain: a removal confirmed in the lost seconds is lost with
them, and the admin must repeat it; objects RTC copies after 15 minutes,
0.1%, aren't checked, though its missed-threshold events (as of December
2026) would name them.

Sources: [Amazon S3 event notifications](https://docs.aws.amazon.com/AmazonS3/latest/userguide/EventNotifications.html),
[Amazon S3 performance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html),
[Amazon S3 data protection](https://docs.aws.amazon.com/AmazonS3/latest/userguide/DataDurability.html),
[S3 Replication Time Control](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-time-control.html),
[What S3 replicates](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-what-is-isnot-replicated.html),
[S3 replication status](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-status.html).
