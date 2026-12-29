# The high-level design

The system has two paths with opposite needs. The location path takes
200,000 small writes a second, and losing one barely matters: the next
arrives 4 seconds later. The trip path takes about 3,200 commits a second,
and none may be lost or applied twice. So positions go through a log into
memory, and trips into a relational database.

```text
 rider app ──► trip service ──► match queue ──► matcher ──► ETA service
                ▲       │                       │  │  │
       accept,  │       ▼                       │  │  ▼ who is near?
      arrived…  │   trip DB (by city) ◄─────────┘  │  location index
                │                                  │     ▲
 driver app ──► gateways ◄─────────── offers ──────┘     │
     ▲            │   │                                  │
     └─ offers ───┘   └──► location log, by city ────────┼──► pushes to riders
                                                         ├──► route writer
                                                         └──► surge job
```

The diagram shows the trip service writing each request to the trip DB and
queueing it for a matcher, which asks the location index who is near and
the ETA service how far, then writes its offer and sends it through the
gateways. Driver apps connect to gateways, which pass answers to the trip
service and put positions on a log partitioned by city. Four consumers
read the log: the location index, the pushes of each driver's position to
their rider, the route writer and the surge job.

## A ride, step by step

```text
 1  rider app ──► trip service     quote: fare, surge 1.3, for 2 minutes
 2  rider app ──► trip service     request with the quote: trip matching
 3  matcher ──► location index     available drivers near the pickup
 4  matcher ──► ETA service        driving times from the 10 nearest
 5  matcher ──► trip DB            offer to the quickest, if available
 6  gateway ──► driver app         the offer, 10 seconds on screen
 7  driver app ──► trip service    accept: offer pending? trip matching?
 8  trip service ──► rider app     your driver, the car, 4 minutes away
 9  pushes ──► rider app           the driver's position every 4 seconds
```

The sequence shows one ride from its quote to live positions. The quote
fixes the fare, surge included, for 2 minutes (page 7). The request
carries the quote and an idempotency key. The matcher finds the 10 nearest
available drivers (page 5) and ranks them by driving time, not distance: a
river or a one-way street can make the nearest car the slowest. The offer
and the accept are conditional writes that page 6 takes apart. Once a
driver accepts, the pushes start forwarding that driver's positions to the
rider.

The 2-second budget for a first offer, with assumed times:

```text
commit the trip      40 ms    two of four standbys answer (page 3)
queue to a matcher   50 ms
search the index      5 ms    memory, a few hundred entries
ETA table, 1 x 10   300 ms    the routing servers' 99th percentile
commit the offer     40 ms
push to the driver  100 ms    until it leaves the gateway
total               535 ms    the rest is headroom for retries
```

## The ETA service

Routing is the busiest shared dependency: 500 searches a second, each one
table from the pickup to 10 drivers. OSRM's table service, for example,
returns the fastest driving time between every pair of points given;
Valhalla and commercial map APIs have similar calls. Assume one routing
server answers 100 tables a second, and no pair of regions carries over
60% of trips. A region serving its pair's cities too then needs at most
300 tables a second: run 6 servers across three zones, so 4 remain with a
zone down. If routing fails or passes 300 ms, the matcher ranks by
straight-line distance: worse matches, but matches. A paid map API would
add a price per lookup and quotas to check against these numbers.

## Where the state lives

- **The trip DB** is the truth for drivers' states, trips and offers. A
  commit waits for two of four standbys, one at least in another region
  (page 3). Assume the regions on a continent are within 40 ms of each
  other, so North America's are, say, east and central, not coast to
  coast: topic 1, Estimates and scaling basics, quotes Azure's July 2026
  median of 11 ms from UK South to West Europe.
- **If the primary's zone fails,** a standby is promoted in about 30
  seconds, assumed. Commits fail meanwhile, and apps and matchers retry
  with the same IDs. No offer outlives `match_by`, so a rider whose
  deadline passes is told when the sweeper resumes, or by their app at 3
  minutes, and no driver can still be assigned.
- **The location log** is replicated across three zones. It deletes whole
  segments by age, so it starts one each hour and keeps 22 hours: no
  position outlives 24 (Kafka's `segment.ms` and `retention.ms`, for
  example, as of December 2026). Nothing else keeps positions of drivers
  without a trip: the index drops a driver's entry on going offline or
  after 30 silent seconds, and snapshots carry no IDs.
- **The location index** is memory: two copies per city in different
  zones, refilled from the log (page 5).
- **The route store** is replicated in the region and copied to the
  paired one; the driver app keeps each trip's positions until both
  regions hold its route (page 5).
- **Quotes** are signed, not stored (page 3); **the surge map** is on
  page 7.

## Regions

Each city has a home region: its apps connect there and its trip DB's
primary runs there. The two regions on a continent are a pair, each run at
most half full so that it can take the other's cities. Page 7 walks
through losing one.

Sources: [OSRM API, table service](https://project-osrm.org/docs/v5.24.0/api/#table-service),
[Valhalla, matrix service](https://valhalla.github.io/valhalla/api/matrix/),
[Kafka, topic configuration](https://kafka.apache.org/44/configuration/topic-configs/),
[Azure round-trip latency](https://learn.microsoft.com/en-us/azure/networking/azure-network-latency).
