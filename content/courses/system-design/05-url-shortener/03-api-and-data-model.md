# The API and the data model

## The API

Customers call a versioned JSON API with their API key. The redirect itself
is public.

```text
POST  /v1/links                   create a link
      Idempotency-Key: 6f1c2a…    a retried request makes one link
      {"url": "https://shop.example/spring?utm_source=sms",
       "expires_at": "2027-03-31T00:00:00Z"}
   →  201 {"code": "k7Rt2Qa", "short_url": "https://lnk.example/k7Rt2Qa"}

POST  /v1/links/batch             up to 1,000 links, one result each
GET   /v1/links/{code}            the link, its status and expiry
PATCH /v1/links/{code}            disable for good, or change a future expiry
GET   /v1/links/{code}/clicks?from=…&to=…&by=hour|country|device|referrer
POST  /v1/reports                 anyone: report a link as abusive

GET   /{code}                     302 to the target; 404 if unknown;
                                  410 if expired, disabled or blocked
```

The idempotency key matters because campaign tools retry: a request that
timed out after the link was made must not leave a recipient with two links
(topic 3, Caching and queues, covers the keys). The batch call answers item
by item, so one bad URL fails alone. Which redirect status to send, 302 or
another, is a deep dive of its own (page 6). A 410 (Gone) says the loss is
likely to be permanent (RFC 9110), and the API keeps it so: an expiry can
move only while it is still ahead, and disabling is final. A block lifted
on appeal is the rare exception, and page 6 gives 410s a short max-age.

## The data model

```text
links                 partition key: code
  code         7 characters             k7Rt2Qa
  target_url   up to 2,048 bytes        https://shop.example/spring?...
  owner_id     the customer             81234
  created_at   time
  expires_at   time, or none
  status       active | disabled | blocked
  tier         paid | free

links_by_owner        partition key: owner_id, sort key: created_at
  owner_id, created_at, code            the dashboard's list of links

recent_blocks         partition key: day, sort key: changed_at, code
  day, changed_at, code, action         block or lift; 2 days (page 7)

clicks_hourly         in the analytics store (page 7)
  code, hour, country, device, referrer_domain
  clicks, human_clicks, unique_sketch
```

- **One row serves a redirect.** Target, status and expiry sit together
  under the code, so a redirect is a single read by key, with no join and no
  second lookup.
- **2,048 bytes is our own cap.** HTTP sets no maximum, and RFC 9110
  recommends that software handle URIs of at least 8,000 bytes, but a
  short-link service has no need to store pages of query string.
- **Listing an owner's links needs its own table,** or a secondary index:
  the main table is partitioned by code, so one owner's links are scattered
  over every partition (topic 2, Data). It is written with the link. If that
  second write fails, a repair job fills the gap later; no redirect reads
  it.
- **Clicks live elsewhere,** in hourly rows built from a stream of events
  (page 7), because they grow 25 times faster than links.

## The code: 7 characters of base62

Base62 writes numbers with the 10 digits and the 26 letters in both cases.
All 62 are unreserved characters in a URL (RFC 3986), so a code never needs
escaping. The length follows from page 2's 60 billion links: 6 characters
give 62^6, about 56.8 billion codes, just too few; 7 give 62^7, about 3.52
trillion. IDs made for other jobs run longer: a 64-bit ID built from a
timestamp and a machine number needs 11 characters, and a UUID 22.

```python
ALPHABET = (
    "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
)

def to_base62(n: int, width: int = 7) -> str:
    """Encode n >= 0 in base62, padded on the left to width."""
    digits = []
    while n:
        n, rest = divmod(n, 62)
        digits.append(ALPHABET[rest])
    return "".join(reversed(digits)).rjust(width, ALPHABET[0])
```

If people will type codes or read them aloud, a case-insensitive base32
alphabet without look-alikes such as `l` and `1` is kinder, at the cost of
a character: 32^7 is about 34 billion, too few, so 8. These links are
tapped, not typed, so base62.

## Choosing the store

The access pattern decides (topic 2): reads by key from the redirect tier,
inserts that must fail if the code exists, rare status changes, and an
owner's list. Two families fit:

- **A key-value or wide-column store:** partitioned by key and replicated
  by design, it scales out without manual sharding. A managed one such as
  DynamoDB wins when the team wants as little database operation as
  possible. Cassandra suits a team that already runs it, though its
  insert-if-absent (`IF NOT EXISTS`) uses Paxos, which its documentation
  warns has a real cost (as of December 2026).
- **A relational database,** such as PostgreSQL or MySQL, sharded by code: a
  unique key gives the insert-if-absent for free, and the owner's table is
  ordinary SQL. It wins when the team already runs it well, though 24 TB
  means sharding it.

One trap applies to both: spread the keys. Partition by a hash of the code,
or make codes that are spread out already. Sequential codes in range
partitions would send every new link, and the burst of clicks that new
links get, to the last partition (page 5 returns to this).

Sources: [RFC 9110, HTTP Semantics, section 4.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.1),
[RFC 9110, section 15.5.11](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.11),
[Apache Cassandra, data manipulation](https://cassandra.apache.org/doc/5.0/cassandra/developing/cql/dml.html),
[RFC 3986, URI syntax, section 2.3](https://www.rfc-editor.org/rfc/rfc3986.html#section-2.3).
