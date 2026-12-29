# Trip state, surge and losing a region

## Trip state

A trip row moves by conditional updates, each guarded by the status it
expects, and every waiting state has a timeout with a named action:

```text
status     moves to    by                       if nobody acts
matching   assigned    a driver's accept        no_driver at match_by
           cancelled   the rider
assigned   arrived     the driver               driver silent 3 min, or
           cancelled   either side              not at the pickup by
                                                pickup_by: back to
                                                matching
arrived    on_trip     the driver               driver silent 3 min:
           cancelled   either side; the driver  back to matching;
                       after 5 min of waiting   15 min: no-show, cancelled
on_trip    completed   the driver               2 hours past the expected
                                                end: completed at the last
                                                position, flagged for review
completed, cancelled and no_driver are final
```

The table lists each status, where it can go, who moves it and what
happens if nobody does. Each move commits an outbox row (topic 3, Caching
and queues) that feeds pushes to the other app, receipts and payments;
phones without an open connection get a notification (topic 10,
Notification system). Ending a trip charges the quote's fare, so a jam
costs the rider nothing, and a new destination needs a new quote first
(page 3). Metering time and distance at the quoted multiplier wins where
trips can't be priced ahead.

## Surge

Every minute a stream job counts quotes given (the trip service logs each)
and available drivers over the last 5 minutes in each H3 hexagon at
resolution 8. Assume 300 cities of about 300 km² each: 90,000 km², about
120,000 hexagons. It smooths each hexagon with its six neighbours, maps
the ratio to a multiplier on the city's curve, capped at, say, 3 and moved
at most 0.2 a minute so prices don't flap, and publishes a versioned map
per city. Uber wrote in 2018 that it calculates surge from supply and
demand measured in hexagons.

The map needs only eventual consistency; the quote is the contract. Its
signature fixes the fare for 2 minutes, a request must carry an unexpired
quote signed for its own rider, and the trip keeps that fare however the
map changes. If the job stops, quotes use the last map for 5 minutes, then a
multiplier of 1: surge fails low, never stuck high. Counting drivers who
went offline in the last 10 minutes as supply stops a group switching off
together to raise it.

## Losing a region

```text
 0         region A stops answering; its cities' apps lose contact
 0-1 min   health checks agree A is gone; A's leases lapse
 1-3 min   b1 takes any commits it lacks from both b2 and c1, then
           is promoted, holding every commit A confirmed (page 3)
 1-5 min   apps reconnect to B with jittered backoff; each index refills
           from its drivers' first positions
 by 10 min B reopens new requests, city by city
```

The timeline shows region A failing and region B taking over its cities
within the brief's 10 minutes. Trips under way carry on: navigation runs
on the phone, and the driver app queues each step with its version and
replays it to B. B starts each driver's silence clocks at their first
contact with B, at the latest 5 minutes after promotion, and holds pickup
timers until then, so drivers still reconnecting are neither taken offline
nor have their riders rematched. Trips still matching close as `no_driver`
at promotion: their riders' apps had already said the service can't be
reached, and offer to request again. Offers pending in A have expired by
B's clock, so the sweeper frees those drivers. B is promoted only after
A's lease has lapsed (page 3), so A can't assign anyone after B takes
over. While A is down, B's own cities lose their pair, but their commits
still reach C.

Reconnecting is a wave: at an assumed 35% of drivers, A's 280,000, spread
over 2 minutes with jitter, are about 2,300 new connections a second, plus
riders (topic 7, Chat app like WhatsApp, sizes gateways for such waves).

## What a staff-level interviewer adds

- **Migration:** move a city between regions at a quiet hour: pause its
  requests for a minute, let the standby catch up, switch primary and the
  apps' home. Frequent moves favour page 3's distributed SQL.
- **Cost:** half-idle regions double the gateway and matching fleets, each
  trip DB keeps four standbys, and region C holds standbys and a
  coordination member; scaling B up only in a failover is cheaper, if
  capacity can be trusted then.
- **Operating:** rehearse a city's failover every month, and alert on the
  standbys' replication delay, the time commits wait and the coordination
  service.

Sources: [Uber, H3: Uber's Hexagonal Hierarchical Spatial Index](https://www.uber.com/us/en/blog/h3/),
[H3, aggregation](https://h3geo.org/docs/highlights/aggregation).
