# The high-level design

Metadata and contents take different paths. Metadata (names, versions,
chunk lists, members) is small and changes in transactions, so it goes
through an API to a database partitioned by namespace (topic 2).
Contents, 187 Gbit/s at the peak, go straight between devices and an
object store, through URLs the API signs.

```text
 devices ───── commit, changes, URLs ─────► metadata API
 (desktop,                                      │ conditional commits
  phone, web)                                   ▼
    │  ▲                                   metadata DB ──► outbox
    │  │                                   (partitioned        │
    │  │                                    by namespace)      ▼
    │  └──── "changes in 5512" ───── notification tier ◄── commit log
    │
    └──── chunk bytes, signed URLs ────► object store (chunks by hash)
                                               ▲
                  background jobs ─────────────┘ delete unused chunks
```

The diagram shows devices calling the metadata API, which commits each
change to the database together with an outbox row. The outbox feeds a
commit log, from which the notification tier tells other devices to fetch
changes. Chunk bytes travel between devices and the object store directly,
and background jobs delete chunks nothing refers to any more.

## An edit, step by step

```text
 1  laptop               a save ends; wait 2 s for writes to stop
 2  laptop               cut into chunks and hash them: a3f9 07bc 5d21
 3  laptop ──► API       commit f-301, base rev 6, [a3f9 07bc 5d21]
 4  API ──► DB           a3f9 and 5d21 are stored; 07bc is missing
 5  API ──► laptop       missing: 07bc, with a signed upload URL
 6  laptop ──► store     PUT 07bc with its SHA-256 checksum
 7  laptop ──► API       commit again; the API checks 07bc, marks it live
 8  API ──► DB           rev 6 becomes 7 at seq 88103, with an outbox row
 9  log ──► notifier     namespace 5512 is at seq 88103
10  notifier ──► desktop "changes in 5512"
11  desktop ──► API      changes after 88102: f-301 is now rev 7
12  desktop ──► API      a signed download URL for 07bc
13  desktop ──► store    GET 07bc; a3f9 and 5d21 are already on disk
```

The block follows one edit from the laptop's save to the desktop's
download, the protocol Dropbox's 2014 post describes: commit, upload what
is missing, commit again. One chunk travels each way. Step 2 also
rechecks the file's size and modification time after hashing, so a file
still being written isn't committed half-done. At step 6 the store
recomputes the SHA-256 and refuses bytes that don't match (S3 validates a
supplied checksum and keeps it, as of December 2026); at step 7 the API
reads that stored checksum before marking the chunk live. A device can't
name a chunk by one hash and store other bytes, which would corrupt the
file for everyone sharing it.

The freshness budget for a 10 MB file, allowing 0.2 s per API call:

```text
wait for writes to stop            2.0 s
chunk and hash                     1.0 s
commit, upload at 20 Mbit/s        0.2 s + 4.0 s
commit again, with a HEAD          0.4 s
log and notifier, 99th percentile  1.0 s    (assumed)
list changes, get a signed URL     0.4 s
download at 20 Mbit/s              4.0 s
total                              13.0 s, inside 15
```

Members abroad reach the namespace's home region: topic 1 quotes Azure's
published median for July 2026 of 83 ms from East US (Virginia) to West
Europe (the Netherlands). With both devices abroad, four calls and the
notification, plus about six round trips of connection set-up and slow start
per transfer (assumed) make 17, or 1.4 s: 14.4 s, inside 15 with little
margin. Reused connections save most of the set-up.

## Notifications

Each desktop app holds one long poll, or a WebSocket, to the notification
tier, carrying its cursors. Holding 12 million of them is topic 7's
problem (Chat app like WhatsApp); phones get a push instead (topic 10,
Notification system). The outbox (topic 3, Caching and queues) delivers
every commit to the log at least once, and the tier wakes each device
whose cursor is behind. A reconnecting device sends its cursors again, so
a dropped connection hides nothing.

As a safety net, every device also asks the API every 5 minutes, with
jitter, whether its namespaces have moved on: 12 million / 300 s = 40,000
polls a second. With, say, three namespaces per device, that is 120,000
key reads a second on replicas, about 2,000 per partition. So a lost
event, or the whole tier down, delays a change by about 5 minutes at most
(page 2).

## Resuming transfers

The chunk is the unit of resume. A device keeps one chunk in flight,
enough for 20 Mbit/s; after a dropped connection it repeats the commit,
whose answer lists only the chunks still missing, so it resends at most
the one chunk cut off, 8 MiB (page 5). The
server keeps no session, only chunk records. Downloads resume per chunk,
or inside one with an HTTP range request.

The alternative resumes one long upload at a byte offset: S3's multipart
upload (parts of 5 MiB to 5 GiB, at most 10,000), Google Cloud Storage's
resumable sessions (they expire after a week), the tus protocol, or the
IETF's resumable-upload draft (revision 16, November 2026). That suits one
big file with no deduplication, such as a web upload; with S3, a
lifecycle rule must then delete abandoned parts, kept until aborted.

Sources: [Dropbox, Streaming File Synchronization (2014)](https://dropbox.tech/infrastructure/streaming-file-synchronization),
[Amazon S3, checking object integrity](https://docs.aws.amazon.com/AmazonS3/latest/userguide/checking-object-integrity-upload.html),
[Amazon S3, multipart upload limits](https://docs.aws.amazon.com/AmazonS3/latest/userguide/qfacts.html),
[Amazon S3, aborting incomplete multipart uploads](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mpu-abort-incomplete-mpu-lifecycle-config.html),
[Google Cloud Storage, resumable uploads](https://docs.cloud.google.com/storage/docs/resumable-uploads),
[tus resumable upload protocol](https://tus.io/protocols/resumable-upload),
[IETF draft, resumable uploads for HTTP](https://datatracker.ietf.org/doc/draft-ietf-httpbis-resumable-upload/).
