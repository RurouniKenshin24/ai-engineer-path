# Deep dive: never selling a seat twice

Two fans see seat 114-F-12 free on a map that may be a second old, and both
press Hold in the same millisecond. Only the database can decide.

## The hold: one transaction

```text
BEGIN;
UPDATE allowances SET seats_left = seats_left - 2
 WHERE sale_id = 7 AND account_id = 4411 AND seats_left >= 2;
  -- 0 rows: past the limit of 4, so ROLLBACK and refuse

UPDATE seats
   SET status = 'held', hold_id = 'h_81c2',
       held_until = now() + interval '6 minutes'
 WHERE sale_id = 7 AND seat_id IN ('114-F-12', '114-F-13')
   AND (status = 'available'
        OR (status = 'held' AND held_until < now()));
  -- 2 rows: insert the holds row, then COMMIT
  -- fewer: ROLLBACK, and answer 409 with the seats that are gone
```

The second transaction to reach a seat row waits for the first to commit,
then re-checks its condition on the new row: PostgreSQL's read committed
level does exactly this, and MySQL's InnoDB updates the latest committed row
(topic 4, Consistency and reliability). The second update counts one row
short and rolls back.

- **All or nothing.** Comparing the row count with the seats asked for means
  a fan never gets one seat of a pair.
- **Deadlocks.** Overlapping holds can lock seats in opposite orders, and
  the database aborts one. Retry once, or lock the seats in seat order first
  with `SELECT … ORDER BY seat_id FOR UPDATE`.
- **Best available.** Fans asking for the best pair in band A at once would
  all pick the same seats. Pick at random among the best free pairs, or take
  them with PostgreSQL's `FOR UPDATE SKIP LOCKED` (as of December 2026),
  which passes over seats another hold has locked.
- **Expiry needs no timer.** The condition treats a lapsed hold as free, by
  the database's clock, so a server whose clock drifts can't stretch a hold.
  A sweeper every 15 seconds marks lapsed holds expired, restores their
  allowances and puts their seats back on the map; if it stops, these come
  back late, but nothing is sold twice.

## Paying, then selling

Pressing Pay moves every seat of the hold to `paying`, or none; then the
order row decides how `paying` ends:

```text
UPDATE seats SET status = 'paying'
 WHERE hold_id = 'h_81c2' AND status = 'held' AND held_until > now();
  -- fewer rows than the hold has seats: ROLLBACK, "your hold expired"

-- approval, in one transaction:
UPDATE orders SET status = 'confirmed'
 WHERE order_id = 'o_93d1' AND status = 'pending';
  -- 1 row: seats to sold, insert tickets and outbox rows, COMMIT
  -- 0 rows: ROLLBACK; if the order is cancelling or cancelled, cancel
  --   the payment; if confirmed, the sale already ran: do nothing

-- after 10 minutes, once a lookup at the provider finds no approval:
UPDATE orders SET status = 'cancelling'
 WHERE order_id = 'o_93d1' AND status = 'pending';
  -- 0 rows: not pending, stop; 1 row: cancel any payment found, then
UPDATE seats SET status = 'available', hold_id = NULL
 WHERE hold_id = 'h_81c2' AND status = 'paying';
  -- in the same commit, give back to the allowance only the rows this
  --   update changed, and mark the order cancelled: a second run gives 0
  -- a reconciler finishes any order left in cancelling: it cancels any
  --   payment not yet cancelled, retrying until the provider confirms,
  --   then releases as above
```

No hold can take a `paying` seat, so the bank's check has time. A late
approval and the timeout (page 7) both need the order still `pending`, so
the database lets exactly one of them through. If a bug ever let two orders
through, the unique key on `tickets (sale_id, seat_id)` refuses the second
ticket, that transaction rolls back, and its payment is cancelled.

## How long a hold lasts

Assume a fifth of the people let in hold seats, then walk away: at 2,000
admissions a minute, 400 abandoned holds a minute, each hiding 2.5 seats
until it lapses.

```text
6-minute holds    400 x 6 x 2.5    = 6,000 seats hidden, 15% of them
10-minute holds   400 x 10 x 2.5   = 10,000 seats hidden, 25%
```

The `paying` state protects the slow part, so 6 minutes need only cover
choosing to pay.

## Alternatives

- **Holds in Redis** (`SET … NX PX 360000`): fast, with expiry built in, but
  as of December 2026 Redis replicates asynchronously by default, and its
  documentation warns that even `WAIT` can lose acknowledged writes in a
  failover. A lost hold sells a seat twice, so Redis may only filter
  requests before the database decides.
- **One writer per section:** a process owns a section's seats in memory and
  logs each decision before replying: no lock waits, and groups kept
  together, but you build its failover. It wins above what one primary can
  take.
- **General admission,** without seat numbers: one stock row and
  `left = left - n WHERE left >= n` (topic 4), split if it gets hot.

## What a staff-level interviewer adds

- **Losing the region:** page 3's standbys cover a zone. A standby in
  another region protects only if every commit also waits for it: Azure's
  July 2026 median from East US to West Europe is 83 ms (topic 1, Estimates
  and scaling basics), within the 1-second target. Kept asynchronous, a
  failover can lose the last sales: fence the old primary (topic 2, Data),
  rebuild them from the provider's approved payments, which carry each
  order's ID and seats, then reopen.
- **Many sales at once:** a database per big sale; small sales share.
- **Proving it:** afterwards, check that no seat has two tickets.

Sources: [PostgreSQL, Transaction Isolation](https://www.postgresql.org/docs/current/transaction-iso.html),
[PostgreSQL, the locking clause](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE),
[Redis replication](https://redis.io/docs/latest/operate/oss_and_stack/management/replication/).
