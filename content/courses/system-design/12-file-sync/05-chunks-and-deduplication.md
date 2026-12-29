# Deep dive: chunks and deduplication

## Fixed or content-defined cuts

Fixed-size chunks are simplest: Dropbox's 2014 post describes files stored
as 4 MB blocks. They suit disk images and other files edited in place. But
insert one byte near the start and every later boundary shifts, so every
later chunk looks new.

Content-defined chunking cuts where the content says: a rolling hash runs
over the last few dozen bytes, and a position becomes a cut when the hash
matches a pattern, so cuts move with the bytes. LBFS (2001) used Rabin
fingerprints over 48-byte windows, for 8 KB chunks on average. FastCDC
(2016), whose normalised cuts the code below uses, reports about 10 times
the speed of Rabin-based chunking with nearly the same deduplication.

```python
import random

_rng = random.Random(2026)    # a sketch: clients ship 256 fixed numbers
GEAR = [_rng.getrandbits(64) for _ in range(256)]
STRICT = ((1 << 23) - 1) << 41    # top 23 bits, before the normal size
LOOSE = ((1 << 19) - 1) << 45     # top 19 bits, after it
MIN, NORMAL, MAX = 2 << 20, 4 << 20, 8 << 20    # 2, 4 and 8 MiB


def cut_points(data: bytes) -> list[int]:
    """End offsets of content-defined chunks; none for an empty file.

    A sketch: real clients run this loop in compiled code.
    """
    cuts, start, fp = [], 0, 0
    for i, byte in enumerate(data):
        fp = ((fp << 1) + GEAR[byte]) & 0xFFFF_FFFF_FFFF_FFFF
        size = i + 1 - start
        mask = STRICT if size < NORMAL else LOOSE
        if size >= MAX or (size >= MIN and (fp & mask) == 0):
            cuts.append(i + 1)
            start, fp = i + 1, 0
    if start < len(data):
        cuts.append(len(data))
    return cuts
```

On random data, chunks average about 4.2 MiB. A cut forced at the maximum
sits a fixed distance from the chunk's start, so an edit in that chunk moves
the next cut too. With one 21-bit mask, 5% of chunks are forced, and a model
put 1 edit in 240 over 20 MB. Normalised, a chunk is forced only if neither
the 2 MiB before the normal size nor the 4 MiB after it has a cut, e^-0.25 ×
e^-8, about 0.03%: in a million modelled insertions, 6 sent over 20 MB. Long
runs of one byte force cuts with any chunker, but their chunks repeat and
are stored once.

## The size and the hash

Small chunks find more repeats but cost records and requests. At 64 KiB,
300 PB would need 4.6 trillion chunk records (460 TB at 100 bytes each), and
a 2 GB file 30,500 requests, at 100 to 200 ms each by S3's guide. At
about 4 MiB, page 2's 180 billion records take 18 TB, and a 2 GB file about
460 requests.

SHA-256 names each chunk. A CRC won't do: a member of a shared folder could
forge a chunk matching another's name. An accidental clash among 180 billion
chunks has a probability near n² / 2^257, or 10^-55.

## How far deduplication reaches

- **Across customers, skipped on the device:** the skip tells the device
  that someone holds that chunk. Harnik, Pinkas and Shulman-Peleg (2010)
  made this an attack: upload every likely version of a document with one
  guessable value, and see which is skipped. And if a hash alone grants a
  chunk, anyone who learns a file's hashes can fetch it, as Mulazzani and
  others (2011) showed on a real client; Halevi and others (2011)
  proposed proofs that the device holds the data itself.
- **Across customers, on the server:** devices always upload and the
  server keeps one copy. No bandwidth is saved, customers can't have
  separate keys, and erasing one must spare chunks others share.
- **Convergent encryption** derives the key from the content so copies
  still match, but, as the DupLESS paper (2013) notes, anyone who can
  guess a file from a known set can confirm it.

Page 1's privacy rule excludes the first and makes the second costly, so
chunk records are keyed by namespace and hash: a skip reveals only what the
device could read anyway. A copy into another namespace is page 3's
server-side copy, never a hash lookup. Global deduplication wins where data
isn't confidential.

## Failures

A chunk lost to a bug fails its checksum or is missing: a device holding the
file uploads it again, and a scrubber compares stores with records.

## What a staff-level interviewer adds

- **Migration:** a new table or new sizes move every cut, so record the
  chunker's version per file.
- **Compressed formats** rewrite the whole file on a small edit; chunking
  inside zip-based documents helps, at a CPU cost.

Sources: [Dropbox, Streaming File Synchronization (2014)](https://dropbox.tech/infrastructure/streaming-file-synchronization),
[Muthitacharoen, Chen and Mazières, LBFS](https://pdos.csail.mit.edu/papers/lbfs:sosp01/lbfs.pdf),
[Xia and others, FastCDC](https://www.usenix.org/conference/atc16/technical-sessions/presentation/xia),
[Amazon S3, performance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html),
[Harnik, Pinkas and Shulman-Peleg, side channels in deduplication](https://www.pinkas.net/PAPERS/hps.pdf),
[Mulazzani and others, Dark Clouds on the Horizon](https://www.usenix.org/conference/usenix-security-11/dark-clouds-horizon-using-cloud-storage-attack-vector-and-online-slack),
[Halevi and others, proofs of ownership](https://eprint.iacr.org/2011/207),
[Bellare, Keelveedhi and Ristenpart, DupLESS](https://eprint.iacr.org/2013/429).
