# Back-of-the-envelope estimates

An estimate earns its place in a design when it changes a decision: whether
the data fits on one machine, whether reads need a cache, whether files
belong in a database or an object store. Do the few that matter, out loud,
with every assumption stated, and round hard. The interviewer is judging
your method and conclusions, not the third digit.

## Four numbers

- **Average QPS** (requests a second): actions a day divided by the 86,400
  seconds in a day.
- **Peak QPS:** the average times a peak factor, how much busier the busiest
  period is. Size servers for the peak, not the average.
- **Storage:** bytes per item, times items a day, times the days you keep
  them, times the copies the system keeps.
- **Bandwidth:** bytes a second coming in (writes times their size) and
  going out (reads times what each returns). Links are rated in bits a
  second, so multiply by 8: a 1 Gbit/s link carries at most 125 MB a second.

Estimate reads and writes separately: many products read far more than they
write, and reads often take another path, through a cache or a CDN.

## Shortcuts

- One million a day is about 12 a second (1,000,000 / 86,400 = 11.6).
- Rounding a day up to 100,000 seconds makes every rate about 14% too low:
  fine for a first pass, if you say so.
- Use decimal units: 1 KB is 1,000 bytes, 1 GB is 10^9. Binary units (KiB,
  GiB, PiB) are 2.4% bigger at kilo, 7.4% at giga and 12.6% at peta; say
  which you mean when the gap matters.

## Where a peak factor comes from

Ask when people use the product; if nobody knows, derive a factor. Suppose
half of a day's traffic lands in its busiest three hours. Each of those
hours carries 0.5 / 3 of the day's traffic, against an average hour's 1 /
24: 4 times the average. Traffic from one time zone peaks harder than
traffic spread round the world. Ask, too, about launches and sales: must the
system absorb their bigger peaks, or may it queue or refuse the excess?

## A worked example

A language-learning app asks learners to record short spoken answers. Assume
10 million learners a day, 8 recordings each, 15 seconds a recording
compressed to 32 kilobits a second, and two plays of each, by the learner
and by a tutor. Half the day's recordings are made in 3 evening hours (a
peak factor of 4), and playback peaks at the same time.

```text
recording size   15 s x 32,000 bits/s / 8      = 60,000 bytes (60 KB)
writes a day     10,000,000 x 8                = 80,000,000
average writes   80,000,000 / 86,400           = about 926 a second
peak writes      926 x 4                       = about 3,700 a second
storage a day    80,000,000 x 60 KB            = 4.8 TB
storage a year   4.8 TB x 365                  = about 1.75 PB
                 with 3 copies                 = about 5.3 PB
upload, average  926 x 60 KB                   = 55.6 MB/s, 444 Mbit/s
upload, peak     55.6 MB/s x 4                 = 222 MB/s, 1.8 Gbit/s
playback, peak   2 plays x 222 MB/s            = 444 MB/s, 3.6 Gbit/s
```

Then say what each number decides:

- **Petabytes a year** rule out keeping audio in the database. It goes to an
  object store, such as Amazon S3, Google Cloud Storage or Azure Blob
  Storage, and the database keeps a row per recording: at an assumed 200
  bytes, 16 GB a day or about 5.8 TB a year, enough to plan partitioning for
  (topic 2, Data). As of December 2026, managed object stores keep their own
  redundant copies within the price; the factor of 3 is for storage you run.
- **Retention** moves the answer most. Keep recordings 90 days and storage
  levels off at about 432 TB (4.8 TB x 90) instead of growing 1.75 PB a
  year.
- **3,700 writes a second** is the metadata database's peak load. Whether
  one server takes it depends on the database and the row: check it first.
- **3.6 Gbit/s of playback** argues for serving audio straight from the
  object store or a CDN, not through the app servers. Page 4 asks whether a
  CDN would help.

This topic's exercise turns the four numbers into a small estimator.

Sources: [Amazon S3 storage classes](https://aws.amazon.com/s3/storage-classes/),
[Azure Storage redundancy](https://learn.microsoft.com/en-us/azure/storage/common/storage-redundancy),
[Cloud Storage availability and durability](https://cloud.google.com/storage/docs/availability-durability).
