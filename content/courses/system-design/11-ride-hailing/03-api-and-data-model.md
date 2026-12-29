# The API and the data model

## The API

The driver app holds one long-lived connection, WebSocket over TLS as in
topic 7, Chat app like WhatsApp: positions go up it and offers come down.
Answers and trip steps are ordinary HTTPS calls that name their offer or
the trip's version, so a lost reply can be retried safely.

```text
driver app, over its connection
  ► {"type": "pos", "seq": 9184, "t": "2026-12-28T18:04:12.250Z",
     "lat": 52.36012, "lng": 4.88520, "acc_m": 6, "mps": 8.4}
  ◄ {"type": "offer", "offer_id": "of_5521", "trip_id": "tr_77",
     "pickup": [52.3731, 4.8926], "eta_s": 240, "answer_within_s": 10}

driver app, over HTTPS
POST /v1/drivers/me/status         {"state": "available"} or "offline"
POST /v1/offers/of_5521/accept     200 the trip; 409 expired or taken
POST /v1/offers/of_5521/decline
POST /v1/trips/tr_77/arrived       {"version": 2}; also start and end
POST /v1/trips/tr_77/route         positions the server is missing

rider app, over HTTPS
POST /v1/quotes      {"pickup": [...], "dropoff": [...]}
  →  201 {"quote_id": "q_9134", "fare": "15.80 EUR", "surge": 1.3,
          "expires_at": "18:06:12", "sig": "…"}
POST /v1/trips       Idempotency-Key: r81-trip-0042
     {"quote": the quote as returned}
  →  201 {"trip_id": "tr_77", "status": "matching"}
GET  /v1/trips/tr_77               status, driver, car, last position
POST /v1/trips/tr_77/cancel
POST /v1/trips/tr_77/destination   {"version": 4, "quote": a new quote
                                    for this pickup}: dropoff and fare
                                    change only while the trip is
                                    assigned, arrived or on_trip, at
                                    that version; the outbox pushes the
                                    change and new version to the driver
GET  /v1/nearby?cells=…            approximate cars, from snapshots
```

- **`seq` orders a driver's positions; `t` is when the phone took one.**
  The gateway corrects `t` by the phone's clock offset, measured when the
  connection opens, and drops any more than a second ahead of its own
  clock. Matching uses only positions taken in the last 10 seconds; after
  a tunnel, the app sends its current position first and the backlog to
  the route endpoint.
- **A quote is signed, not stored.** The trip service signs rider, pickup,
  dropoff, fare, surge and expiry, so a quote writes nothing; the trip
  copies fare and surge from it.
- **Trip steps carry the version the app last saw.** A step applies only
  if the trip is still at that version, so a replayed step changes nothing
  (optimistic locking, topic 4, Consistency and reliability); the reply
  gives the current state.
- **The rider app makes the idempotency key** when the rider presses
  Request, so a retry finds the same trip (topic 3, Caching and queues).

## The data model

```text
trip DB, one per group of cities: PostgreSQL or MySQL

drivers        key driver_id
  city_id, vehicle_type
  state        offline | available | offered | busy
  offer_id     the offer this driver is answering, or null
  trip_id      the driver's current trip, or null

trips          key trip_id; unique (rider_id, idempotency_key)
  rider_id, city_id, pickup, dropoff, fare, surge: from the quote
  status       matching | assigned | arrived | on_trip | completed
               | cancelled | no_driver
  driver_id    null until a driver accepts
  offer_id     the offer out now, or null
  match_by     request time + 2 min 55 s: matching ends here
  pickup_by    accept time + the offer's ETA + 10 min
  version      + 1 on every change of status or destination
  created_at, updated_at

  unique (driver_id) where status in (assigned, arrived, on_trip)
  unique (rider_id)  where status in (matching, assigned, arrived, on_trip)

offers         key offer_id
  trip_id, driver_id, expires_at
  status       pending | accepted | declined | expired | cancelled

outbox         trip events for pushes, receipts and payments

outside the trip DB
location index in memory, per city (page 5)
route store    partition key trip_id, sort key time; a year
```

- **A city's rows live together.** A driver, the trips they are offered
  and the offers between them sit in one database, so every match is a
  single-database transaction. A big city gets a database to itself; small
  ones share. A driver whose trip ends in another database's area moves:
  the old database deletes the row unless it is offered or busy, then the
  new one inserts it; a crash between leaves them offline, never offerable
  twice.
- **Two partial unique indexes are the backstop.** A bug that gave a
  driver a second active trip, or a rider a second open one, would fail to
  commit. PostgreSQL builds them with `CREATE UNIQUE INDEX … WHERE`;
  MySQL, without partial indexes, can put a unique index on an expression
  that is null unless the trip is active (as of December 2026).
- **The outbox** carries each change to pushes, receipts and payments in
  the same commit (topic 3).

## Choosing the store

- **A relational database per group of cities,** such as PostgreSQL or
  MySQL: transactions over three rows, conditional updates and unique
  indexes, at 3,200 commits a second spread over a few dozen databases.
  It wins here.
- **A distributed SQL database** with rows homed by region, such as
  CockroachDB, Spanner or YugabyteDB: one logical database, and a city
  moves by changing a setting. Surviving a region costs a round trip to
  another region on each write, as below; CockroachDB needs at least three
  regions for it (as of December 2026). It wins when cities move or trips
  cross between them often.

## Keeping every commit

```text
trip DB for cities whose home is region A
primary    A, zone 1
standbys   a2   A, zone 2
           b1   B, zone 1 (B is A's pair)
           b2   B, zone 2
           c1   C, a third region on the continent, serving no cities
commit     returns once ANY 2 of a2, b1, b2 and c1 hold it
lease      the primary's, from a coordination service in A, B and C;
           while that service is down, no primary commits

lost         what a commit needs then
a zone of A  2 of b1, b2, c1 once a2, caught up, is promoted, if that zone
             held the primary; otherwise the other three answer
a zone of B  a2 and the other two answer
region B     a2 and c1
region C     a2 and b1 or b2
region A     every commit A confirmed is on b1, b2 or c1, so b1 takes
             what it lacks from both b2 and c1 before promotion
             (b2 or c1 lost too is a second failure: promotion waits);
             b1 then needs 1 of b2, c1: two zones, perhaps both in B,
             until a standby c2 is built in C (hours, assumed); then
             2 of b2, c1, c2, so one is outside B
```

Only `a2` is in region A, so any two answers include a copy outside A
before the reply; the second table shows what each loss leaves. In
PostgreSQL that is `synchronous_standby_names = 'ANY 2 (a2, b1, b2, c1)'`
with `synchronous_commit` on (as of December 2026); a failover rewrites
the setting. Replication never drops to asynchronous to keep writing, as
topic 8, Limited-seat ticket sale, warns.

A primary commits only while it holds its lease. A watchdog stops it when
its own view of the lease ends, timed from its request on a monotonic
clock: before the coordinator's view ends, if clocks tick at nearly the
same rate. Only after that is a standby promoted, once it has every
commit, so two primaries never both commit (fencing, topic 2, Data).

Sources: [PostgreSQL, partial indexes](https://www.postgresql.org/docs/current/indexes-partial.html),
[MySQL, CREATE INDEX](https://dev.mysql.com/doc/refman/8.4/en/create-index.html),
[PostgreSQL, synchronous_standby_names](https://www.postgresql.org/docs/current/runtime-config-replication.html),
[CockroachDB, multi-region survival goals](https://docs.cockroachlabs.com/docs/stable/multiregion-survival-goals).
