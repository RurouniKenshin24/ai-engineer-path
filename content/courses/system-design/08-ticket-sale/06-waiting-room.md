# Deep dive: the waiting room

Two million people, room for 10,000 at a time. The waiting room decides who
goes in, in what order and how fast, without touching the booking side.

## A place in the queue

```text
queue_entries   key (sale_id, account_id): one place per account,
                replicated across zones; a rejoin finds the same entry
  entry_id      e_9f3a
  joined_at     09:41:07
  number        0.012136: random if joined before 10:00,
                1 + seconds after 10:00 for later arrivals
  admitted_at   set once, by a conditional update, at the swap; a repeat
                swap within 15 minutes returns the same admission token

queue token     signed with the waiting room's private key (Ed25519);
                edges hold only the public key, so they can't mint one
  sale 7, account 4411, entry e_9f3a, number 0.012136

admission token signed; tied to the account and browser session; valid
                for 15 minutes, or longer while the fan has seats held;
                checked by the booking API on every request

sale_state      one record per sale, cached at the edge for 5 seconds
  threshold     0.0121: every token with a lower number may go in
  active        9,640 shoppers inside     unsold  27,235 seats
```

Joining inserts one entry per account, so a second tab gets the same place
back. The number is the place. Drawn at random before 10:00, it shuffles the
early crowd: joining at 09:31 or 09:59 makes no difference. Numbers above 1
put later arrivals behind, in order. With 1.5 million early entries, a
threshold of 0.0121 has let in about 18,000 people; this fan, at 0.012136,
goes in with the next batch.

A status check is a signature check and one comparison with a cached number,
done at the edge: 100,000 a second need no database. Under the threshold,
the waiting room swaps the queue token for an admission token, 2,000 a
minute, and marks the entry admitted, so each place is used once.

## The admission controller

```text
every 5 seconds
  room = target - active                   target starts at 10,000
  room = min(room, unsold / 1.5 - active)  1.5 seats per admission
  room = min(room, pay_budget x 5 / 0.6)   0.6 orders per admission
  if hold p99 > 800 ms or errors > 1%:  room = 0, target = target x 0.9
  if payment backlog > 200:  room = 0
  after a healthy minute:  target = min(10,000, target + 500)
  raise the threshold past `room` more people

active      admission tokens not yet ended by an order, an exit or expiry
unsold      seats not yet sold, held and paying ones included
pay_budget  authorizations a second the sale may send (page 7): 20 gives
            about 170 per 5 seconds, or 2,000 a minute; 15 gives 1,500
payment backlog  orders queued for a call to the provider
```

The target starts from the load test and follows the health of booking and
payments: a feedback loop, not a fixed rate. Once the unsold seats can serve
only the people inside, admissions stop; lapsed holds let a few more in. A
place past about 27,000, the admissions page 2 expects to sell out, hears on
its first check that tickets will probably be gone; once every seat is sold,
everyone waiting hears at once.

## Failures

- **The waiting room service fails:** the static page and the edge's checks
  carry on, but nobody new is let in; fans inside carry on.
- **The controller fails:** the threshold stops rising until a standby takes
  over. A pause, not a flood.
- **Booking slows,** or its database fails over (page 3): latency or errors
  set `room` to 0 until it recovers.
- **The card provider slows:** the payment backlog passes 200 and `room`
  drops to 0; seats wait in `paying` meanwhile (page 7).

## Alternatives

- **Arrival order for everyone:** simplest, but at 10:00 it rewards the
  fastest connections and scripts. As of December 2026, Cloudflare Waiting
  Room queues in arrival order and, on some plans, offers random queueing
  and a scheduled event whose pre-queue is shuffled at the start, as here.
- **A lottery days before:** registered fans win codes for a time slot. No
  spike at all; it wins when the promoter can plan ahead.
- **No waiting room:** autoscaling and rate limits do when demand is a few
  times capacity, not 50 people per seat.

## Fairness and bots

Fair here means one place per verified account, the same chance for everyone
early, and arrival order after. Bots try to multiply places:

- Joining needs an account verified by a code sent to a phone before sale
  day (page 4), and any challenge comes at the join, never mid-payment.
- Joins are rate-limited tightly per account and device, and loosely per
  network address, since mobile carriers put many phones behind one;
  topic 6, Rate limiter as a service, shares such limits across servers.
- The allowance row caps each account at 4 seats, in the database.
- After the sale, orders from accounts sharing cards or addresses are
  reviewed and cancelled; names on tickets cut their resale value.

No defence is complete: measure the seats flagged accounts buy, and tune.

## What a staff-level interviewer adds

- **Multi-region:** entries stay in one store, so one place per account
  holds; joins from other regions pay a round trip, and every edge gets the
  same threshold.
- **Cost:** edge compute for an hour of peak checks; booking capacity for
  10,000 shoppers, not 2 million.
- **Rehearsal:** a load test with synthetic fans and a killed controller.

Sources: [Cloudflare Waiting Room queueing methods](https://developers.cloudflare.com/waiting-room/reference/queueing-methods/),
[Cloudflare Waiting Room scheduled events](https://developers.cloudflare.com/waiting-room/additional-options/create-events/).
