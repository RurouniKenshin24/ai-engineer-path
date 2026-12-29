# The API and the data model

## The API

The calls follow the buyer's three stages: wait, choose, pay. Queue calls
need only a queue token, booking calls an admission token, and the order
call an idempotency key.

```text
POST /v1/sales/7/queue              join; needs a signed-in account
  →  201 {"queue_token": "…", "opens_at": "10:00"}
GET  /v1/queue/status               with the queue token
  →  200 {"state": "waiting", "ahead": 18203, "minutes": 9}
  →  200 {"state": "your_turn", "admission_token": "…"}
  →  200 {"state": "sold_out"}

GET  /v1/sales/7/seats?section=114  free seats, a second or two old
POST /v1/sales/7/holds              with the admission token
     {"seats": ["114-F-12", "114-F-13"]}   or {"best": 2, "band": "B"}
  →  201 {"hold_id": "h_81c2", "expires_at": "10:16:30"}
  →  409 {"taken": ["114-F-13"], "nearby": ["114-F-14", "114-F-15"]}
DELETE /v1/holds/h_81c2             give the seats back

POST /v1/holds/h_81c2/order         Idempotency-Key: 5b0e7a…
     {"payment_method": "pm_…"}     a token from the provider's form
  →  201 {"order_id": "o_93d1", "status": "confirmed"}
  →  202 {"order_id": "o_93d1", "status": "pending", "next_action": "…"}
  →  200 {"order_id": "o_93d1", "status": "declined"}
GET  /v1/orders/o_93d1              for a buyer who lost the reply
POST /v1/payments/events            notifications from the provider
```

- **A 409 names the seats that were taken** and offers nearby ones, since
  the seat map a buyer chose from may be a second or two old.
- **The payment method is a token** from the provider's own payment form, so
  card numbers never reach our servers.
- **The app creates the idempotency key** when the buyer first presses Pay,
  and sends the same key with every retry (topic 3, Caching and queues). A
  202 means the outcome isn't known yet: `next_action` carries what the
  provider needs the app to show, such as the bank's check, and the app then
  polls the order. After a decline the hold stays; another card is a new
  press of Pay, with a new key and a new order.

## The data model

```text
seats             key (sale_id, seat_id): one row per seat
  seat_id         "114-F-12": section, row, number
  band            price band
  status          available | held | paying | sold
  hold_id         the hold that has the seat, or null
  held_until      when that hold lapses, by the database's clock

holds             key hold_id
  account_id, seat_ids, expires_at
  status          active | paying | done | expired

allowances        key (sale_id, account_id)
  seats_left      starts at 4

orders            key order_id; unique (account_id, idempotency_key)
  hold_id, amount, created_at
  status          pending | confirmed | declined | cancelling | cancelled

payment_attempts  key attempt_id: the provider's idempotency key, and
                  the payment's reference there; one per order
  order_id, provider_ref
  status          sent | awaiting_fan | approved | declined | cancelled
                  | captured

tickets           key ticket_id; unique (sale_id, seat_id)
  order_id, sale_id, seat_id
```

- **The seat row decides.** Whether a seat can be held, paid for or sold is
  settled by one conditional write to its row (page 5).
- **The 4-ticket limit is one row per account,** changed by one conditional
  `UPDATE`: topic 4, Consistency and reliability, fixes write skew this way.
  Two holds made at once by the same account can't each see room for 4.
- **A payment attempt is the order's call to the provider.** Retries reuse
  its ID, and a reconciler looks a lost payment up by it; the same job
  finishes any order left in `cancelling` (page 7).
- **The tickets table is the last guard.** Its unique key refuses a second
  ticket for any seat, whatever went wrong before it.
- **Queue entries live elsewhere,** in the waiting room's own store
  (page 6): 2 million small rows written within an hour, about 6,250 a
  second on average in the last two minutes and more in the final seconds,
  and never joined with seats. A key-value store partitioned by account
  spreads that over a few nodes.

## Choosing the store

The data is small, 40,000 seat rows and 16,000 orders. What matters is
conditional updates, transactions across several seat rows and an order, and
unique constraints. A relational database such as PostgreSQL or MySQL gives
all three. Each sale lives on one primary, with synchronous standbys in
other zones (topic 2, Data), so a hold never needs a transaction across
servers. A key-value store with transactions wins when the platform runs
many large sales at once and would rather not operate database servers: as
of December 2026, DynamoDB groups up to 100 writes within one Region, each
with its own condition if needed, into a single all-or-nothing transaction.

## When the primary fails

A commit returns only once a standby has it, so every committed hold and
sale is on a standby; each commit waits about a millisecond or a few between
zones (topic 1, Estimates and scaling basics). Never let replication drop to
asynchronous to keep writing: a failover after that could lose sales and
resell their seats. As of December 2026, MySQL's semisynchronous replication
does drop to asynchronous when no replica answers in time, so set its
timeout high enough that commits wait instead, and alert when a replica
stops answering. Keep two standbys and accept a commit once either has it,
so one can be down without stopping sales; a failover promotes whichever is
further ahead. During a failover, holds fail for a short while and the
waiting room stops letting people in (page 6).

Sources: [DynamoDB transactions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html),
[MySQL semisynchronous replication](https://dev.mysql.com/doc/refman/8.4/en/replication-semisync.html).
