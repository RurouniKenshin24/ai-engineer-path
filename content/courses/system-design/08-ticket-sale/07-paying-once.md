# Deep dive: paying exactly once

Provider calls can time out after charging, notifications arrive late, twice
or out of order, fans press Pay twice, and some abandon the bank's check.
Yet each press of Pay must make one order, each order at most one charge,
and no charge may lack tickets.

## Two hops, two keys

- **Fan to us:** the app's `Idempotency-Key`, unique per account in
  `orders`. A retry gets the first order back (topic 3, Caching and queues).
- **Us to the provider:** the payment attempt's ID, sent as the provider's
  own idempotency key and as the payment's reference. As of December 2026,
  Stripe and Adyen both replay the first request's saved result for a
  repeated key; Adyen keeps keys for 7 to 14 days, Stripe for at least 24
  hours.

## Authorize, sell, then capture

```text
 fan              booking API                database        provider
 Pay, key K ────► insert order o_93d1 (K unique)
                  and attempt a_1; seats held
                  → paying ────────────────► commit
                  authorize, key a_1 ─────────────────────────► reserve
 ◄── 202 pending, next_action: the bank's check
 fan confirms with their bank ────────────────────────────────►
                  notification, or a lookup: approved ◄────────
                  sell seats, insert tickets,
                  confirm order, outbox row ► commit
 ◄── confirmed, when the app next polls the order
                  after the sale, worker: capture, key a_1-c ─► take money
```

In the diagram, the authorization reserves the amount between two commits,
and capture follows the sale. As of December 2026, Stripe says online card
authorizations usually last 7 days; a payment awaiting the customer or
capture can be cancelled at no cost and never charged after, while a refund
may carry a fee and take days to reach the fan. Charging in one call is
simpler, and wins for methods that can't authorize separately or when
nothing can fail after the charge.

## When payment fails

- **Declined:** the order ends `declined` and the seats return to `held`
  with 2 minutes or more; another card is a new press of Pay, up to three
  per hold.
- **Timed out, outcome unknown:** keep the seats in `paying` and retry with
  the same key, backing off (topic 4, Consistency and reliability), so the
  provider replays its first answer; if that keeps failing, look it up by
  its reference. Never start a new attempt while one is unknown: that is how
  fans get charged twice.
- **Approved, then we crashed:** the notification or a lookup runs the sale.
- **Unsettled after 10 minutes** (an assumption), because the fan left the
  bank's check or no answer came: look the payment up, and sell if approved.
  Otherwise move the order from `pending` to `cancelling` with a conditional
  update, which a sale committing now can't pass (page 5). Only if it wins,
  cancel at the provider, unless the lookup found no payment, then release
  the seats and the allowance. A reconciler finishes any order left in
  `cancelling`, retrying a failed cancel; while the provider is unreachable,
  its seats wait in `paying`.
- **Approved, but the sale fails:** cancel the authorization, tell the fan,
  alert.
- **Capture fails:** the worker retries with the same key and alerts well
  before day 7.

As of December 2026, Stripe warns that a webhook may come more than once, in
any order. Record each event ID handled, make every order change conditional
and forward-only (`SET status = 'confirmed' WHERE status = 'pending'`), and
cancel an approval only for a `cancelling` or `cancelled` order; for a
`confirmed` one it is a repeat.

## Staying inside the provider's limits

The provider account is shared with other events.

```text
Stripe's default, live     100 a second overall, 25 a second per endpoint,
                           50 requests in progress
other events, assumed      5 a second, 10 in progress
left for the sale          20 a second, 40 in progress
the sale's authorizations  about 20 a second (page 2), all to one
                           endpoint: no headroom
until an increase          pay_budget 15 (page 6): 1,500 admissions a
                           minute, sold out in about 18 minutes, not 13
calls slowing to 2.5 s     40 in progress / 2.5 s = 16 a second; the
                           backlog grows and pauses admissions (page 6)
```

Stripe's figures are as of December 2026; it asks six weeks' notice of a
large increase. So ask early; capture after the sale; and pace calls with a
token bucket and an in-progress cap shared across servers (topic 6, Rate
limiter as a service), so bursts queue rather than fail.

## What a staff-level interviewer adds

- **A second provider:** for new orders only, never for an attempt still
  unknown.
- **The show is cancelled:** one idempotent refund per order, 16,000 in all,
  paced under the limits.
- **Reconciliation:** daily, match the provider's report to orders and
  refund any charge without tickets (topic 16, Payment system with a
  ledger).

Sources: [Stripe, place a hold](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method),
[Stripe, refunds and cancellations](https://docs.stripe.com/refunds),
[Stripe, idempotent requests](https://docs.stripe.com/api/idempotent_requests),
[Adyen, API idempotency](https://docs.adyen.com/development-resources/api-idempotency),
[Stripe, webhooks](https://docs.stripe.com/webhooks),
[Stripe, rate limits](https://docs.stripe.com/rate-limits).
