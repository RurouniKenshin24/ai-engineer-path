# Requirements and estimates

## Functional requirements

1. Keep a folder tree the same on all of a person's devices: create,
   change, rename, move and delete files and folders, offline too.
2. Notice when two devices changed the same file, and keep both versions.
3. Share folders with roles (owner, editor, viewer), share by link, and
   remove members.
4. Restore any version of a file, or a deleted file, from the last 30 days
   (page 3).
5. Upload and download from the phone apps and the web view.

## Non-functional requirements

- **Durability:** a confirmed change survives the loss of a zone, with no
  window. Losing a whole region is the stated exception (page 7). Devices
  resend the edits the standby lacks, but metadata-only changes from the
  last seconds, such as renames, are undone, member removals aside, and an
  edit whose bytes no device holds, such as a recent web upload, is lost.
- **Conflicts:** concurrent changes to one file always keep both versions,
  and a retried request never creates a false conflict (page 6).
- **Freshness:** 15 seconds at the 99th percentile for files under 10 MB
  (budget on page 4). If the notification path fails, changes still
  arrive within 5 minutes by polling, relaxing page 1 meanwhile.
- **Transfers:** a small edit uploads the one or two chunks around it,
  almost always at most 16 MiB. That rests on chunks rarely being cut at
  their maximum size (page 5: in a model, 6 edits in a million sent over
  20 MB). Formats that compress or rewrite the whole file on every save are
  excluded. With one chunk in flight, a resume repeats at most 8 MiB.
- **Privacy:** no customer can learn anything about another customer's
  files, which limits deduplication (page 5); a removed member's downloads
  stop within 5 minutes (page 3).
- **Availability:** 99.9% of requests each month, a budget equal to about
  43 minutes of total outage in 30 days.

## Scope cuts

- **Live co-editing,** several people typing in one document at once,
  needs CRDTs (topic 2, Data) or operational transformation; here the
  unit of change is a file.
- Search inside files, previews and thumbnails.
- Video playback in the web view (topic 13, Video streaming), sync between
  devices on one local network, end-to-end encryption and billing.

## Estimates

The numbers that decide something (topic 1 covers the method):

```text
changes, average   7,000,000 x 50 / 86,400        = about 4,050 a second
changes, peak      4,050 x 3                      = about 12,150 a second
files stored       20,000,000 x 6,000             = 120 billion
content stored     20,000,000 x 15 GB             = 300 PB
new content        350,000,000 x 1.2 MB           = 420 TB a day
upload, peak       420 TB / 86,400 x 3 x 8 bits   = about 117 Gbit/s
download, peak     117 Gbit/s x 1.6               = about 187 Gbit/s
old versions       420 TB x 30 days, at most      = 12.6 PB
metadata           120 billion x 500 bytes        = 60 TB
journal            350,000,000 x 30 x 400 bytes   = 4.2 TB
```

The table rests on three more assumptions: 500 bytes of metadata per file,
all in (its row, its chunk list, and its share of chunk records and
indexes); 1.5 chunks per file on average, since most files are small enough
to be one chunk, so 180 billion chunks; and 400 bytes per journal entry,
kept for 30 days.

What each number decides:

- **187 Gbit/s at peak** shouldn't pass through application servers:
  devices move contents to and from an object store with signed URLs, and
  the API carries only metadata (page 4).
- **12,150 changes a second and 60 TB of metadata** call for a database
  partitioned by namespace, page 3's name for a folder tree (topic 2). At
  about 1 TB per partition, our choice so that a replica rebuilds in hours,
  that is 60 partitions, each taking about 200 changes a second at peak
  (page 7).
- **300 PB in 180 billion chunks** belongs in an object store, and its
  request rates and many small objects shape the keys (page 7).
- **12 million waiting devices** need a tier built for connections
  (page 4).
- **12.6 PB of old versions,** 4% on top of the 300 PB, holds only because
  a save stores just its new chunks. Otherwise an architect saving a 1 GB
  drawing 20 times a day would add 600 GB of history.
