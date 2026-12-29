# Deep dive: positions and the geospatial index

Each position must land where a matcher can ask who is free nearby. The
load is lopsided: 200,000 updates a second against about 500 searches.

## The path of a position

```text
 1  driver app ──► gateway       every 4 s: seq, time, lat, lng, accuracy
 2  gateway                      correct the phone's time (page 3); drop
                                 it if accuracy is worse than 50 m or it
                                 implies over 200 km/h
 3  gateway ──► location log     key by city
 4  log ──► index copies         two per city; skip an older seq or a
                                 position taken over 10 s ago
 5  log ──► route writer, pushes only drivers with a trip
 6  log ──► surge job            available drivers per area (page 7)
```

The sequence shows a position checked, logged and read by four consumers.
The largest city's partition carries 15,000 a second, about 3 MB/s,
within an assumed 10 MB/s. The driver app also keeps a
trip's positions until both regions hold its route, and uploads any the
server lacks after a tunnel or a lost region.

## Grids compared

Each scheme cuts the map into cells, so a search reads a few cells, not
every driver. Published sizes, as of December 2026:

```text
scheme    cells                              "who is near?"
geohash   base32 prefix; 6 characters:       a cell and its 8 neighbours
          1.2 km x 0.61 km at the equator
quadtree  a square splits in four when it    walk down to the leaves
          holds over N points                round the point
S2        cube faces, each split in four     a covering: a few ranges
          30 times; level 13: 0.76-1.59 km²  of 64-bit cell IDs
H3        hexagons, 16 resolutions;          rings of neighbours
          resolution 8: 0.74 km² average
```

- **Geohash** interleaves the bits of latitude and longitude, so a shared
  prefix means a shared cell, searchable in any store with ordered keys.
  But each character shrinks cells 32 times, so the 3-by-3 block covering
  a radius is often far larger than asked. Two cars a metre apart either
  side of the prime meridian, which crosses London, share no prefix at
  all: always search the neighbours.
- **A quadtree** adapts to density, which suits points that rarely move,
  such as shops. With 800,000 moving points, leaves split and merge all
  the time, under locks that searches share; rebuilding it each second
  avoids the locks, at a second's staleness.
- **S2** numbers cells along a Hilbert curve: cells with close IDs are
  close on the ground, though neighbours can have distant IDs. Areas vary
  only about twofold within a level.
- **H3**'s six neighbours are all equally far, so rings approximate
  circles and smoothing is even; but a cell's seven children only roughly
  cover its outline, so a parent's count isn't exactly its area's.

## This design's index

```text
per city, in memory, two copies in different zones
  drivers   driver_id → lat, lng, cell, seq, taken_at, and the driver's
            state, copied from the trip DB's outbox events
  cells     S2 level-13 cell → the driver IDs in it
update      move the driver only if its cell changed: at 30 km/h a car
            covers 33 m in 4 s, so with cells about 1.1 km across,
            about 1 update in 30
search      a disc of 1 km round the pickup, then 2, 4 and 8 km, until
            it holds 10 available drivers with positions under 10 s old;
            at an assumed 100 available per km² downtown, the 1 km
            disc (3.1 km²) holds about 300: well under a millisecond
silence     30 s without a position: drop the entry and ask the trip
            service to mark the driver offline (page 6)
offline     drop the entry as soon as the outbox reports the driver
            offline
```

H3 with rings would do as well. S2 wins here because its cells nest
exactly, so any shape, a 2 km disc or an airport's queue area drawn by
city operations, is a short list of ID ranges. Hexagons win for surge
(page 7).

**Off the shelf, as of December 2026.** Redis and Valkey keep `GEOADD`
members in a sorted set scored by a 52-bit geohash, and a radius search
checks a cell and its 8 neighbours. One key per city takes 15,000 updates
a second, within an assumed 100,000 operations a second per shard, but a
sorted set's members can't expire one by one, so a sweeper must remove
quiet drivers. PostGIS finds nearest neighbours with `ORDER BY geom
<-> point` on a GiST index, ideal for places and zones; but every move
changes an indexed column, which PostgreSQL can't apply as a HOT update:
a new row version and new index entries, 200,000 times a second. For a few
thousand vans, it is simplest.

## Failures

- **An index copy fails:** matchers use the other; a replacement reads
  the last 30 seconds of its partitions, about 7 positions per driver.
- **A log partition changes leader:** positions pause; drivers past 10
  seconds drop out of searches: fewer candidates, never stale ones.
- **An airport lot** of 2,000 drivers is still a quick scan.

The map of nearby cars comes from snapshots: every 2 seconds each copy
writes, per cell, up to 10 cars snapped to a 100 m grid without IDs,
cached for 2 seconds.

## What a staff-level interviewer adds

- **Multi-region:** positions are never copied between regions; a
  promoted region refills each index from drivers' next positions,
  timing silence from that first contact (page 7).
- **Spoofing:** fake-GPS apps chase queues and surge. Check speeds and
  snap tracks to roads (OSRM's match service, for example).
- **Operating:** alert per city on the 99th-percentile age of indexed
  positions and on log lag.

Sources: [S2 cell statistics](https://s2geometry.io/resources/s2cell_statistics),
[S2 cell hierarchy](https://s2geometry.io/devguide/s2cell_hierarchy),
[H3 resolution table](https://h3geo.org/docs/core-library/restable),
[H3 indexing](https://h3geo.org/docs/highlights/indexing),
[Elasticsearch, geohash grid](https://www.elastic.co/docs/reference/aggregations/search-aggregations-bucket-geohashgrid-aggregation),
[Redis, GEOADD](https://redis.io/docs/latest/commands/geoadd/),
[Redis, GEOSEARCH](https://redis.io/docs/latest/commands/geosearch/),
[PostGIS, the <-> operator](https://postgis.net/docs/geometry_distance_knn.html),
[PostgreSQL, heap-only tuples](https://www.postgresql.org/docs/current/storage-hot.html),
[OSRM API](https://project-osrm.org/docs/v5.24.0/api/).
