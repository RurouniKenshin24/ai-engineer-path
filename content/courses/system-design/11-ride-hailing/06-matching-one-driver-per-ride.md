# Deep dive: matching, one driver per ride

## Choosing a driver

The matcher takes the 10 nearest available drivers, ranks them by driving
time and offers the ride to the quickest, one request at a time. That
greedy rule can serve competing riders badly:

```text
             driver A   driver B
 rider 1     2 min      3 min
 rider 2     2 min      9 min

 greedy, rider 1 first    1-A 2 min, 2-B 9 min    11 minutes of waiting
 both at once             1-B 3 min, 2-A 2 min     5 minutes of waiting
```

The table shows two riders who both want driver A. **Batching** requests
for a second or two and assigning them together finds the better pairing:
it wins in dense, busy cities, at the cost of the wait and one
decision-maker per city. **Offering a ride to several drivers at once**
fills it faster where few accept, but every driver but one loses. One at
a time, at 70% acceptance, takes
1.4 offers on average; 0.3^3, about 2.7% of riders, sit through three
refusals, up to 36 seconds.

## The index proposes, the database decides

The index's copy of each state lags, two matchers can pick one driver for
two trips, and a queue that delivers at least once can hand one trip to
two matchers. So offers and answers are conditional updates in the city's
trip DB, as seat holds are in topic 8, Limited-seat ticket sale: a second
writer waits and re-checks (topic 4, Consistency and reliability).

```text
-- every transaction locks the trip, then the offer, then the driver, so
-- none deadlocks; a sweeper finds its rows with a plain read first
-- offer: one transaction
UPDATE trips SET offer_id = 'of_5521'
 WHERE trip_id = 'tr_77' AND status = 'matching' AND offer_id IS NULL
   AND match_by > now() + interval '12 seconds';
INSERT INTO offers (offer_id, trip_id, driver_id, status, expires_at)
VALUES ('of_5521', 'tr_77', 'd_310', 'pending',
        now() + interval '12 seconds');
UPDATE drivers SET state = 'offered', offer_id = 'of_5521'
 WHERE driver_id = 'd_310' AND state = 'available';
  -- an UPDATE that hits 0 rows: ROLLBACK, try another driver or stop

-- accept: one transaction
UPDATE trips SET status = 'assigned', driver_id = 'd_310',
       offer_id = NULL, version = version + 1,
       pickup_by = now() + interval '14 minutes'  -- ETA 4 + 10
 WHERE trip_id = 'tr_77' AND status = 'matching'
   AND offer_id = 'of_5521';
UPDATE offers SET status = 'accepted'
 WHERE offer_id = 'of_5521' AND status = 'pending'
   AND expires_at > now();
UPDATE drivers SET state = 'busy', trip_id = 'tr_77', offer_id = NULL
 WHERE driver_id = 'd_310' AND state = 'offered'
   AND offer_id = 'of_5521';
  -- each must hit 1 row, or ROLLBACK and answer 409
```

The driver's condition allows one offer per driver; the trip's `offer_id
IS NULL` allows one offer per trip, even with two matchers; the accept's
conditions make a late, cancelled or stale answer change nothing. Page 3's
partial unique indexes are the backstop.

## What a driver adds to a seat

- **Offers expire fast, by the database's clock:** 10 seconds on screen,
  12 on the row for the round trip. Every second a sweeper expires pending
  offers past their time and frees driver and trip, guarded by the offer
  ID. An accept and the sweeper both need `pending`, so one wins. A
  decline takes the same path at once.
- **A driver can vanish.** A closed connection cancels the pending offer.
  After 30 silent seconds, the trip service sets `offline WHERE state =
  'available'`.
- **The phone doesn't decide.** The app navigates only after the 200; a
  retried accept of an offer this driver already won returns the trip.
- **A driver can go quiet after accepting.** Three silent minutes before
  pickup return the trip to `matching` with a new deadline, guarded by its
  status and driver, and set the driver offline; back online, the app
  sends its trip and version and learns it has gone.

```text
 1  matcher ──► trip DB          offer of_5521 to d_310       18:04:20
 2  gateway ──► driver app       the offer, 10 s on screen
 3  rider app ──► trip service   cancel                       18:04:25
 4  trip service ──► trip DB     trip, offer and driver: one commit
 5  driver app ──► trip service  accept of_5521               18:04:26
 6  trip service ──► trip DB     offer still pending? 0 rows
 7  trip service ──► driver app  409: the rider cancelled
```

In the sequence, the rider cancels a second before the driver accepts, so
the accept finds nothing pending. Had the accept come first, the cancel
would find the trip assigned and free the driver.

## Crashes and deadlines

A matcher that dies before its offer commits changed nothing; after, the
offer expires unseen. A sweeper requeues any `matching` trip left without
an offer for 5 seconds; duplicates fail on `offer_id IS NULL`. No offer
outlives `match_by`, 2 minutes 55 seconds after the request, so then the
sweeper sets `no_driver` and the rider hears within 3 minutes.

## Alternatives

- **A Redis lock per driver** (`SET … NX PX`) is fast, but topic 8 shows a
  failover can lose it: use it only to filter candidates.
- **One dispatcher per city** owns its drivers in memory and logs each
  decision before replying: no conflicts and easy batching, but failover
  needs fencing (topic 2, Data). It wins in the biggest cities.

## What a staff-level interviewer adds

- **Losing a region** with offers out: page 7.
- **Fairness:** nearest-first favours drivers in busy spots; credit time
  spent waiting.
- **Abuse:** cancellation fees and limits (topic 4) for riders who hold
  cars and drivers who drop short trips.
- **Proving it:** a nightly check that no driver had overlapping trips.
