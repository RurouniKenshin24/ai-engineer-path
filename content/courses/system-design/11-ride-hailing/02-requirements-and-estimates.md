# Requirements and estimates

Turn the brief into requirements you can check, and say what you leave
out.

## Functional requirements

1. Drivers go online and offline; while online, their app sends positions.
2. Riders see approximate nearby cars, get a quote with the fare and any
   surge, and request a ride with that quote.
3. Each request is offered to one driver at a time, who accepts or
   declines, until one accepts or matching gives up.
4. Trips move through pickup, start and end, and either side can cancel.
   The rider pays the quoted fare.
5. Riders follow their driver's position while waiting and riding.
6. Each trip's route is kept for support and safety reviews.

## Non-functional requirements

- **Single assignment:** the database refuses a second offer, driver or
  ride, through retries, crashes and failovers (page 6).
- **Latency:** a first offer within 2 seconds at the 99th percentile,
  measured in our servers; the radio legs are watched separately.
- **Freshness:** matching ignores positions the phone took over 10 seconds
  ago, by its clock corrected at the gateway (page 3). The pipeline to the
  index and to riders adds under 1 second at the 99th percentile, so riders
  see positions at most 5 seconds old, not counting the radio legs; the
  app shows each position's age, which also covers a gateway failing over.
- **Durability:** each trip change commits only once two of four standbys
  hold it, one at least in another region (page 3). Losing a zone or a
  region loses no committed change; commits pause for a failover.
- **Availability:** in each city, 99.95% of a month's requests are accepted
  and searched within 2 seconds, counted in requests: at an even rate,
  about 22 minutes' worth. A 10-minute regional outage spends about half of
  that in the cities it hits, a 30-second trip DB failover about 2%.
- **Privacy:** as the brief says, with trip routes kept for a year, an
  assumed policy.

## Scope cuts

- Shared rides, scheduled rides and deliveries.
- Payments and driver payouts: a finished trip hands its fare to a payment
  system (topic 16, Payment system with a ledger).
- Maps and routing: an ETA service is given (page 4 sizes it).
- Sign-up, background checks, ratings, and calls or chat.

## Estimates

Only the numbers that decide something, with the arithmetic shown (topic 1,
Estimates and scaling basics, covers the method):

```text
trips, average       12,000,000 / 86,400              = about 140 a second
trips, busiest hour  140 x 2.5                        = 350 a second
location updates     800,000 / 4 s                    = 200,000 a second
update traffic       200,000 x 200 bytes              = 40 MB/s
largest city         60,000 / 4 s                     = 15,000 a second
on a trip, peak      350 x 20 min x 60 s              = 420,000 drivers
driving to pickups   350 x 6 min x 60 s               = 126,000 drivers
live index           800,000 x 100 bytes              = 80 MB
searches             350 x 1.4 offers per trip        = about 500 a second
ETA lookups          500 x 10 candidates              = 5,000 a second
positions to riders  (420,000 + 126,000) / 4 s        = about 137,000 a second
map refreshes        150,000 / 5 s                    = 30,000 a second
trip DB commits      350 x 9 per trip                 = about 3,200 a second
trip routes          12,000,000 x 390 points x 30 B   = 140 GB a day
```

Assumed here: 200 bytes per update on the wire, 100 bytes per driver in
the index, 70% of offers accepted, so 1 / 0.7 or about 1.4 offers per trip,
and 9 commits per trip (creation, about three for offers made and
answered, arrival, start, end, and two for payment); quotes write nothing
(page 3). A route runs from the accept, 6 minutes to the pickup and 20
riding: 390 points at one every 4 seconds.

What each number decides:

- **Positions outnumber searches 400 to 1.** An update must be cheap; a
  search can afford to scan a few hundred entries (page 5).
- **80 MB of live positions** fits in one server's memory; partition for
  isolation and failure, not size.
- **5,000 ETA lookups a second** make routing the busiest shared
  dependency (page 4).
- **3,200 commits a second worldwide** fit a few relational databases, so
  every match can be a transaction (page 6).
- **137,000 pushes a second** go to riders over open connections (topic 7,
  Chat app like WhatsApp), and the map is served from snapshots (page 5).
- **Routes grow by about 51 TB a year** (140 GB x 365), in their own store
  partitioned by trip.
- **A district tripling for 20 minutes** is local: surge prices it (page
  7), and routing's spare capacity (page 4) absorbs it.
