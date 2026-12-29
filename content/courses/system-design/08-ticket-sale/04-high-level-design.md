# The high-level design

The design splits along the fan's stages. Waiting is cheap and happens at
the edge, for 2 million people. Choosing and paying are expensive and happen
behind it, for at most 10,000 people at a time. Between the two sits one
number, the admission threshold, which an admission controller raises as
fast as the booking side can take more people.

```text
            WAIT                     CHOOSE AND PAY
 fans ──► edge (CDN) ──────────► booking API ─────────► inventory DB
          checks queue tokens    holds and orders,      seats, holds,
          against a threshold    admission token        orders, tickets
             │       ▲              │       │              │
             ▼       │              ▼       ▼              ▼
       waiting room  │         seat map   card           outbox
       queue store   │         cache      provider         │
                     │                                     ▼
           admission controller ◄── booking load,       workers:
                                    payment backlog,    capture, email,
                                    unsold seats        expiry sweeper
```

The diagram shows two halves. On the left, fans wait at the edge, which
checks each queue token against the admission threshold; the waiting room
service and its store record one place per account, and the admission
controller sets the threshold from the booking side's load, the payment
backlog and the unsold seats. On the right, admitted fans reach the booking
API, which reads free seats from the seat map cache, writes holds and orders
to the inventory database, and calls the card provider. Workers send what
the outbox holds (captures, emails, seat changes), and a sweeper frees
expired holds.

## One fan, end to end

```text
 time      fan              our services                 card provider
 09:41:07  join ──────────► queue token, random number
 10:00:00                   pre-queue shuffled: place 18,204
 10:09:06  status ◄──────── your turn: admission token
 10:10:30  hold 2 seats ──► held until 10:16:30
 10:13:02  pay (key K) ───► order pending, seats paying ──► authorize
 10:13:50                                                ◄── approved
 10:13:51  ◄─────────────── seats sold, tickets issued
 11:30:00                   worker, after the sale ──────► capture
```

The fan joins at 09:41 and gets a token carrying a random number. At 10:00
the people already waiting are put in random order, and this fan comes
18,204th. At 2,000 admissions a minute their turn comes about 9 minutes
later. They hold two seats for 6 minutes, press Pay with an idempotency key,
and the seats move to `paying` while the bank checks the card. Once the
payment is approved the seats are sold and tickets issued in one
transaction; a worker captures the money after the sale (page 7).

## Where the state lives

- **The edge** holds no state of its own beyond the threshold and the seat
  map, each cached for seconds. Any edge server can answer any fan.
- **The queue store** holds one entry per account: the only state the
  waiting room needs (page 6).
- **The inventory database** is the truth for seats, holds, orders and
  tickets: one primary for this sale, with synchronous standbys in other
  zones.
- **The seat map cache** is a copy: for each section, the free seats as a
  bitmap, 40,000 bits or 5 KB for the whole stadium, rebuilt every second
  from the database's changes and cached at the edge for a second. A stale
  map costs a failed hold and a 409, never a double sale.
- **The outbox** stores captures, emails and seat changes in the same
  transaction as the sale, and workers send them, so nothing is lost in a
  crash (topic 3, Caching and queues).

## Keeping the sale contained

The sale gets its own booking servers and database. The platform's other
events use the normal path and never wait behind it: a bulkhead at the scale
of whole servers (topic 4, Consistency and reliability, shows one as a pool
per dependency). Two things stay shared, so each gets a budget:

- **The account service.** Registration and phone verification open when the
  sale is announced and close the evening before, spreading 2 million
  sign-ups and text messages over days, at the cost of turning away anyone
  who first hears of the sale that morning. Sessions last past the sale, so
  joining checks only the session token's signature. If a fifth of joiners
  sign in again, page 2's curve puts 150,000 of them in the last two
  minutes: 150,000 / 120 s = 1,250 a second to size for.
- **The card provider account,** whose default limits the sale alone nearly
  fills (page 7).

The waiting page itself is static and served from the edge. If every service
behind it fails, fans already queued still see a live page, though nobody
moves forward until the services recover (page 6).
