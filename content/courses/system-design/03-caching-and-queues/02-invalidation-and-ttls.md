# Invalidation and TTLs

A cached copy goes stale the moment its source changes. That can't be
avoided, only bounded. Three tools do it, and most systems combine them.

## Time to live

Give every entry an expiry, after which the next read misses and reloads.
A TTL needs no coordination with writers, and it caps staleness even when
every other mechanism fails. Choose it from what a stale read costs: a
product description can be an hour old, a price perhaps half a minute, and
a permission check may not belong in a cache at all. A shorter TTL means
more misses: a key read 1,000 times a second misses at least once per TTL,
so about once a second with a 1-second TTL and once a minute with a
60-second one.

Keys written at the same moment, as when a job fills a cold cache, also
expire at the same moment. Add jitter, a small random spread such as plus
or minus 10% on each TTL, so the reloads don't all arrive together (page
3).

## Delete on write

When the application changes a row, it also deletes the cached key, and
the next read loads the new value. Delete rather than overwrite: two
writers that each set their new value can land in the opposite order and
leave the older value cached, while two deletes in any order leave the
same empty slot. Deletes are idempotent (page 5), the reason Facebook's
memcache paper gives for choosing them.

Order matters too. Update the database first, then delete the key. Delete
first, and a reader can slip in between, miss, and reload the old row
before the update commits. If the delete fails because the cache is
unreachable, the TTL is the backstop. For deletes that must not be lost,
record them in the same transaction and retry from there (page 5), or
drive them from the database's change log (change data capture), which
sees every committed write even if the writer crashes straight after.

## Versioned keys

Put a version in the key, as in `catalogue:shoes:v18`, and keep the
current version somewhere cheap to read. A write bumps the version, and
readers build keys with the new one; old entries are never read again and
age out by TTL or eviction. It suits expensive derived values, such as
rendered pages that depend on one parent, where one bump invalidates them
all.

## The race cache-aside leaves open

Delete on write still leaves a window:

```text
 reader                         writer
 1. get price:7, a miss
 2. read the row: 10
                                3. update the row to 12
                                4. delete price:7
 5. set price:7 = 10
```

The sequence shows a reader that misses and reads a price of 10. Before it
stores that value, a writer changes the price to 12 and deletes the key.
The reader then stores the old 10, which stays until its TTL runs out or
the next write deletes it.

Remedies, cheapest first:

- **Accept it,** with a TTL short enough that the worst case is tolerable.
- **Delete twice:** delete again a moment after the write, longer than a
  read and a set usually take, to remove a stale set that slipped in. This
  narrows the window; it doesn't close it.
- **Refuse late sets.** In Facebook's memcache, as its 2013 paper
  describes, a miss hands the reader a lease token, and a delete cancels
  it, so the stale set in step 5 is refused.

When it truly can't be stale, as with a balance before a payment, read the
source of truth, not the cache.

## Many local caches

In-process caches on 40 instances can't be cleared with one delete. Keep
their TTLs short, or broadcast invalidations over publish-subscribe and
keep the TTL anyway: an instance that is restarting or briefly
disconnected misses the message.

Sources: [Scaling Memcache at Facebook (PDF)](https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf),
[Amazon Builders' Library, Caching challenges and strategies](https://builder.aws.com/content/3K9TeXp6strMiJ4vhakpRD7BQWO/caching-challenges-and-strategies).
