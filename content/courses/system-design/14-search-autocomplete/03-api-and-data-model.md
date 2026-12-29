# The API and the data model

## The API

Shoppers call two read endpoints, and only the first may be stored by a
shared cache.

```text
GET  /v1/suggest?m=de&q=lauf          public: no cookies, no sign-in
  →  200 {"q": "lauf", "v": 2026122801,
          "items": ["laufschuhe herren", "laufschuhe damen", ...]}
     Cache-Control: public, max-age=60, s-maxage=300

GET  /v1/suggest?m=de&q=              the list when the box is tapped

GET  /v1/me/recent                    signed in: the last 20 searches
     Cache-Control: private, no-store
DELETE /v1/me/recent                  clear them

POST /v1/suggest/reports              anyone: report a suggestion
POST /admin/v1/blocks                 trust and safety: block or lift
```

- **`m` is the country and `q` the typed text in normal form** (below).
  The client normalises before it sends, so `Lauf`, `lauf` and `LAUF`
  share one cache entry. The service answers a `q` that isn't in normal
  form with `no-store`, so odd spellings never fill the edge.
- **The list holds nothing about the shopper.** It comes from a host that
  never receives cookies, and the service ignores any `Authorization`
  header, so a shared cache can hand the same list to everyone who types
  the same letters.
- **Recent searches never pass a shared cache.** The app keeps them on the
  device, and for a signed-in shopper fetches the last 20 once, when the
  box is tapped, then filters them locally and shows up to 3 above the
  shared list: one personal request per signed-in search, about 4,200 a
  second at the peak, rather than seven.
- **The headers** let a browser reuse a list for a minute and the edge for 5
  minutes; the CDN alone keeps serving it 2 more while the origin is
  failing (page 7). Page 4 uses them to bound removals. `v`, the index
  version, lets picks be credited to a canary through the edge.

## The data model

```text
index files      index store; one per country and version, never changed
  de/2026122801/index.bin       radix tree and suggestions (page 5)
  de/trend/1228-1405.bin        trending overlay, every 5 minutes

index_versions   control store; key: market, version
  market, version               de, 2026122801 (data day, run number)
  state                         building | built | canary | live |
                                retired | rejected
  started_at, changed_at, reason
  live_since                    when it first went live, or none

live_index       control store; key: market
  version, previous             2026122801, 2026122701 (the console's
                                rollback target; a rollback clears it)
  canary, canary_since          a version on 5% of servers, or none
  blocked_to                    set by a rollback: no canary of this
                                version or older

live_trend       control store; key: market
  file, window_end              de/trend/1228-1405.bin, 14:05

blocks           control store; key: block_id
  block_id, market, text, kind (exact | word), reason,
  created_by, created_at, lifted_at

search_events    search log; kept 30 days
  time, market, query as typed and normalised, shopper_hash,
  source (typed | picked | tapped), position picked, list version

recent_searches  history store; key: shopper_id
  up to 20 (query, time) pairs; kept 90 days, deleted on request
```

- **Version numbers grow** with the day of data and the run, so "newer
  than live" is a comparison (page 6 publishes with it).
- **The control store is small but must not lose a write:** a confirmed
  block or publish must survive losing a region, and writes must go on
  (page 4). PostgreSQL with standbys in two other places, committing once
  either has the change, fits; so does a consensus store such as etcd. It
  takes a few writes a day and a poll every 15 seconds from each server.
- **The index store** is object storage, copied to both regions. A new
  version is a new file, so no server ever reads a half-written index.
- **`shopper_hash`** is a keyed hash (an HMAC) of the shopper's or
  device's ID. The builder can count different shoppers, but the log
  can't be joined back to accounts without the key.

## Matching what was typed

One function makes both the cache key from what was typed and the match
key stored with each suggestion: it folds case and accents and squeezes
spaces.

```python
import unicodedata


def normalise(text: str) -> str:
    """Fold case and accents, squeeze spaces, keep one at the end."""
    folded = unicodedata.normalize("NFKD", text.casefold())
    bare = "".join(c for c in folded if not unicodedata.combining(c))
    words = bare.split()
    key = " ".join(words)
    if words and bare[-1].isspace():
        key += " "  # "lego " means the shopper finished the word
    return key
```

`normalise("Straße ")` gives `"strasse "`, and `normalise("Camión")` gives
`"camion"`. Every client must apply exactly this table: JavaScript's
`toLowerCase` keeps `ß`, so a web client using it would send `straße` and
miss the edge on every such key. The trailing space matters: `lego `
should match `lego star wars` but not `legoland`. Each suggestion keeps
its own text, accents and all, for display.

When a prefix in normal form finds fewer than 8 suggestions, the service
tries typos. Edit distance counts the insertions, deletions, substitutions
and, in the Damerau form, swaps of neighbours that turn one string into
another. A 6-letter prefix has up to about 400 strings one edit away (30
letters assumed). Walking page 5's tree with an edit budget prunes most of
them, but budgets stay small. By default Algolia allows one typo in words
of 4 letters or more and two from 8; Elasticsearch's completion suggester,
asked for `fuzzy`, allows one edit for 3 to 5 characters (bytes, unless
`unicode_aware` is set) and two beyond, counts a swap as one and keeps the
first character exact (both as of December 2026). Corrections mined from
the log cost less at request time: shoppers who type `addidas`, find
nothing and retype `adidas` teach one.

Sources: [Elasticsearch suggesters, fuzzy queries](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/search-suggesters),
[Elasticsearch fuzziness](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/common-options),
[Algolia minWordSizefor1Typo](https://www.algolia.com/doc/api-reference/api-parameters/minWordSizefor1Typo),
[Algolia minWordSizefor2Typos](https://www.algolia.com/doc/api-reference/api-parameters/minWordSizefor2Typos).
