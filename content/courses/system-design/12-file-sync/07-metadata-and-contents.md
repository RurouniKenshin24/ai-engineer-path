# Deep dive: metadata and contents

## Two stores, two shapes

```text
            metadata                         contents
size        60 TB, plus a 4.2 TB journal     300 PB, plus 12.6 PB of history
records     120 billion files                180 billion chunks
writes      12,150 commits a second          about 12,000 chunks a second
access      transactions, conditional        written once, read whole,
            updates, lists by folder         never changed
```

Figures are at page 2's peak, with one new chunk per change: metadata needs
transactions, contents cheap bytes.

## The metadata store

A relational database such as PostgreSQL or MySQL, partitioned by namespace:
about 60 partitions of 1 TB (page 2), each with two standbys in other zones,
committing on either, and read replicas, and a directory mapping namespaces
to partitions. The largest firm's 30 million files need about 15 GB: one
partition holds it. A hot partition sheds namespaces: copy one, replay its
journal, pause its commits for seconds, switch the directory. Distributed
SQL, such as Spanner or CockroachDB, saves sharding by hand, at higher
commit latency.

## The contents store

An object store such as S3, Google Cloud Storage or Azure Blob Storage. As
of December 2026, S3 Standard is designed for 99.999999999% durability
across at least three zones, reads are strongly consistent after a write,
and each partitioned prefix handles at least 3,500 writes and 11,000 reads a
second. Replication adds a PUT and up to five reads per object on the
source, and page 4's check a HEAD: about 24,000 writes and 91,000 reads a
second at peak across both regions, at least 9 partitions' worth. So each
key starts with the chunk's hash, spreading evenly: `07bc…/5512/g4` (hash,
namespace, generation).

Most chunks are small whole files. S3 Standard-IA bills an object under
128 KB as 128 KB, so small chunks gain little there and tiny ones lose,
unless packed into larger objects; dead chunks then force packs to be
rewritten. Dropbox's Magic Pocket, per its 2016 posts, stores blocks of up
to 4 MB in 1 GB buckets, and by then served over 90% of its 500 PB from its
own hardware.

## Deleting safely

```text
uploading  ──►  live       the API reads the stored checksum (page 4)
uploading  ──►  deleting   refs = 0 and unconfirmed for 7 days
live       ──►  deleting   refs = 0 and unused for 7 days
live       ──►  uploading  a promoted standby lacks the bytes (below)
deleting   ──►  uploading  needed again: a new generation, a new key
deleting   ──►  gone       delete the object, then the row

UPDATE chunks SET state = 'deleting'                 -- the collector
 WHERE ns_id = 5512 AND hash = '07bc' AND blob_key = :seen
   AND state IN ('uploading', 'live') AND refs = 0
   AND last_used < now() - interval '7 days';
                        -- 0 rows: a confirm or a commit got there first
```

Each move is a conditional update on the chunk's row, and a confirm or an
upload URL sets `last_used` to now, so of two racing actors the second
matches 0 rows: a confirm that loses asks for a fresh upload, and a
collector that loses skips the chunk. Generations come from a counter in the
namespace row, so no key is reused, and the collector deletes the row only
if its key is unchanged. `refs` counts versions: 30 days after one is
replaced, or when its deleted file is purged, the history job, under the
namespace lock, marks it released and lowers its chunks' refs in one
transaction, skipping released ones, so a rerun changes nothing.

## What a staff-level interviewer adds

- **Losing a region:** each region pairs with a standby on the same
  continent. Metadata replicates seconds behind (assumed); S3's Replication
  Time Control copies most objects in seconds and 99.9% within 15 minutes,
  with an event for each later one, but its default quota, 1 Gbit/s, must be
  raised for page 2's 117 Gbit/s peak (as of December 2026). Member removals
  reach the standby before the call returns. On promotion the standby raises
  an epoch in the top bits of every `seq` and `rev`, as topic 7 does, so no
  number repeats. It checks chunks used in the 20 minutes before the last
  change it received (15 plus a margin), up to 15 million, and those
  reported late and still uncopied, and sets any it lacks to `uploading`.
  Devices re-list and upload any confirmed edit or chunk the server lacks,
  as a conflicted copy if the file has changed, never taking an older server
  revision over theirs. A file no device can repair is reported to its
  owner.
- **Abuse:** uncommitted uploads are storage nobody pays for, the
  "online slack space" of the Dark Clouds paper; count them in the quota.

Sources: [Amazon S3, consistency model](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel),
[Amazon S3, storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html),
[Amazon S3, performance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html),
[Amazon S3, Replication Time Control](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-time-control.html),
[Dropbox, Inside the Magic Pocket](https://dropbox.tech/infrastructure/inside-the-magic-pocket),
[Dropbox, Scaling to exabytes and beyond](https://dropbox.tech/infrastructure/magic-pocket-infrastructure),
[Mulazzani and others, Dark Clouds on the Horizon](https://www.usenix.org/conference/usenix-security-11/dark-clouds-horizon-using-cloud-storage-attack-vector-and-online-slack).
