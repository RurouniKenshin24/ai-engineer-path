# Deep dive: duplicate URLs and pages

Duplicate URLs waste fetches and sites' capacity, so they are caught before
fetching; duplicate text wastes the index, so it is caught after.

## Normalising URLs

```text
 found   HTTP://Shop.Example:80/a/./b/../c/%7Ehelp?id=7#reviews
 lower-case the scheme and host                             6.2.2.1
 drop :80, the scheme's default port                        6.2.3
 remove dot segments: /a/./b/../c/ becomes /a/c/            6.2.2.3
 decode %7E to ~, an unreserved character                   6.2.2.2
 drop #reviews: fragments are never sent to the server      6.1
 result  http://shop.example/a/c/~help?id=7
```

The block normalises one URL, each step citing RFC 3986; none changes what
the URL names. Crawlers go further, as the RFC notes, with versioned rules
that may err: this one removes tracking parameters such as `utm_source`, and
drops a parameter on a site once URLs differing only in it keep giving the
same content hash, as session IDs do. A redirect, or a `rel="canonical"`
link (RFC 6596), is a hint, confirmed by the hash.

## Have we seen this URL?

A `urls` row's key is the origin and a 64-bit hash of the normalised URL.
Were the hash alone the key, 30 billion URLs would hold about 24 colliding
pairs (n² / 2^65), each a URL never fetched; with the origin in it, only
URLs of one origin can collide. Links reach the shards in batches, about
3,900 a second each; LSM-based stores keep a Bloom filter per file (topic 2,
Data, page 2), so a new URL rarely costs a disk read.

And a standalone Bloom filter instead of rows?

```text
 bits per URL   m/n = -ln p / (ln 2)^2      best k = (m/n) ln 2 hashes
 p = 1%         9.6 bits: 30 B URLs in 36 GB, k = 7
 p = 0.1%       14.4 bits: 30 B URLs in 54 GB, k = 10
 twice as full  (1 - e^(-7 x 2 / 9.6))^7 = about 16% false positives
 cost at 1%     1 M of each day's 100 M new URLs judged seen, never fetched
```

The block sizes one for 30 billion URLs with the formulas in Broder and
Mitzenmacher's survey. It can't forget a dead URL or hold a due time, and
must be sized for its final count. Here the schedule needs rows anyway; a
filter wins where nothing keeps a row per URL, such as on one machine.

## Exact copies

The content hash covers the main text, not the HTML, whose dates and adverts
change on every fetch.

```text
 -- claim, by the dedup service, in one transaction on :h's shard
 INSERT INTO content (content_hash, url_fp) VALUES (:h, 'u-88')
 ON CONFLICT (content_hash) DO NOTHING;
 -- 1 row: u-88 is the indexed copy; send its event.
 -- 0 rows: SELECT url_fp FROM content WHERE content_hash = :h
 --         FOR SHARE;
 --   u-88: its own refetch, still the indexed copy; send its event again
 --   another URL: INSERT INTO copies VALUES (:h, 'u-88')
 --                ON CONFLICT DO NOTHING; index nothing
 --   no row: released meanwhile; claim again

 -- release, when u-88's text changes or it is gone, on :old's shard
 DELETE FROM copies  WHERE content_hash = :old AND url_fp = 'u-88';
 DELETE FROM content WHERE content_hash = :old AND url_fp = 'u-88';
 -- 1 row: in the same transaction, promote the lowest copy, locked:
 --   SELECT url_fp FROM copies WHERE content_hash = :old
 --    ORDER BY url_fp LIMIT 1 FOR UPDATE;  -- waits for a release
 --   then delete that row from copies, insert it into content and send
 --   its event; a copy released meanwhile is never promoted. No row:
 --   the hash is now absent.
 -- 0 rows: u-88 owned nothing.
```

Two copies arriving at once race on one key; one insert wins. A claim keeps
the row locked until its copy is recorded, so a release sees every copy and
promotes one at once. A URL's canonical is read through its hash, so no
copy's row goes stale.

## Near-duplicates

Charikar's simhash turns a page's weighted features, such as words, into 64
bits: each feature's 64-bit hash adds its weight at each position where it
has a 1 and subtracts it where 0, and the fingerprint keeps each sum's sign.
On 8 billion pages, Manku, Jain and Das Sarma (2007) found a limit of 3
differing bits reasonable: precision and recall were both near 0.75.

```text
 4 B fingerprints, about 2^32; neighbours differ in at most 3 bits
 split 64 bits into 4 blocks of 16: a neighbour matches one exactly
 4 tables, keyed by 16 bits     2^32 / 2^16 = 65,536 to check per table
 split the other 48 into 4 blocks of 12: it matches one of those too
 16 tables, keyed by 28 bits    2^32 / 2^28 = 16 per table, 256 in all
 memory   16 x 4 B x 8 bytes = 512 GB, about half once compressed
```

This design, one of the paper's, turns the search into exact lookups: 16
tables cost 4 times the memory of 4, but check 256 candidates, not 262,144.

MinHash is the main alternative. Broder (1997) defined two pages'
resemblance as the share of all their word sequences (shingles) that both
contain, and showed that their smallest shingles under a random permutation
match with exactly that chance. His second measure, containment, the share
of one page's shingles found in the other, catches a page quoting half of
another. On 1.6 billion pages, Henzinger (2006) measured precision of 0.50
for simhash and 0.38 for shingles, both weak within one site.

Near-copies fetched together can both find no neighbour. A weekly batch
regroups all fingerprints from a snapshot, exact copies too, catching pairs
the online path missed, such as content rows lost with a region. It picks
each group's page by links from other sites, then lowest `url_fp`, writes
rows keyed by the snapshot, the same on a rerun, and the index team takes
its choice over an online owner.

## What a staff-level interviewer adds

- **"Change the normaliser."** Fingerprints change: version it, backfill
  old-to-new, and check links against both until done.
- **"Cut the cost."** Keep the simhash tables on SSD, and cut budgets of
  sites made mostly of copies.

Sources: [RFC 3986, section 6](https://www.rfc-editor.org/rfc/rfc3986.html#section-6),
[RFC 6596, the canonical link relation](https://www.rfc-editor.org/rfc/rfc6596.html),
[Broder and Mitzenmacher, Bloom filter survey](https://www.eecs.harvard.edu/~michaelm/postscripts/im2005b.pdf),
[Manku, Jain and Das Sarma, near-duplicates for web crawling (2007)](https://research.google/pubs/detecting-near-duplicates-for-web-crawling/),
[Broder, resemblance and containment of documents (1997)](https://www.cs.princeton.edu/courses/archive/spring13/cos598C/broder97resemblance.pdf),
[Henzinger, near-duplicate web pages (2006)](https://doi.org/10.1145/1148170.1148222).
