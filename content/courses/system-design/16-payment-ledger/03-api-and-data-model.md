# The API and the data model

## The API

```text
POST /v1/payments                    Idempotency-Key: B-77-pay-1
     {"basket_id": "B-77", "currency": "EUR",
      "shops": [{"shop_id": 812, "amount": 2600},
                {"shop_id": 455, "amount": 1400}],
      "payment_method": "pm_…"}      a token from the provider's form
  →  201 {"payment_id": "pay-B77", "status": "authorized"}
  →  202 {"payment_id": "pay-B77", "status": "pending",
          "next_action": "…"}        such as the bank's check
  →  200 {"payment_id": "pay-B77", "status": "declined"}
GET  /v1/payments/pay-B77            for a client that lost the reply

POST /v1/payments/pay-B77/capture    from the order service
     {"shops": [{"shop_id": 812, "amount": 2600},
                {"shop_id": 455, "amount": 800}]}
  →  202 {"payment_id": "pay-B77", "status": "capturing"}
POST /v1/payments/pay-B77/cancel     the buyer dropped the basket

POST /v1/payments/pay-B77/refunds    Idempotency-Key: ticket-5521-1
     {"shop_id": 812, "amount": 600, "reason": "returned"}
  →  201 {"refund_id": "ref-B77-1", "status": "requested"}
  →  409 {"error": "over_refundable", "refundable": 2000}

GET  /v1/shops/812/balances          pending and available
GET  /v1/shops/812/entries?from=…    the ledger lines behind them
POST /hooks/provider                 the provider's signed events
```

- **Basket B-77** holds €26.00 from shop 812 and €14.00 from shop 455.
  Shop 455 finds a €6.00 item out of stock, so €34.00 is captured and the
  rest of the hold is released. The pages that follow use this basket.
- **The payment carries each shop's share,** so the ledger can split it
  without asking the order service.
- **Three kinds of key.** The app's `Idempotency-Key` makes a retried
  request return the first answer (topic 3, Caching and queues). The
  basket is a business key: at most one live payment per basket, so two
  tabs with two keys still can't pay twice; after a decline or a refused
  capture, a retry is a new payment, `pay-B77-2`, as in topic 8,
  Limited-seat ticket sale. Our own IDs are the provider's idempotency
  keys: `pay-B77` to authorize, `pay-B77-cap` to capture, `ref-B77-1` to
  refund.

## What the keys can promise

Exactly-once delivery is out of reach: a call whose reply is lost must be
retried, so the provider may see it twice, and its events reach us twice.
What is achievable is an effect applied once: at-least-once delivery plus
idempotent processing (topic 3). Our side holds for good, through unique
keys here and source keys on ledger entries (page 5). The provider's side
holds only while it keeps our key: as of December 2026, at least 24 hours
at Stripe and 7 to 14 days at Adyen. Nothing covers effects with no key:
a receipt sent twice (topic 10, Notification system), a second payment
under a new key (hence one live payment per basket), or a refund made in
the provider's dashboard, which reconciliation finds (page 7).

Finding a payment again differs by provider, as of December 2026. Stripe
returns a PaymentIntent by its ID; if the authorize reply was lost before
that ID was stored, the same request with the same key returns the first
result for at least 24 hours. Adyen's Checkout API has no request for a
payment's status: resend with the same key while Adyen keeps it, then rely
on its webhooks, retried for up to 30 days, and its settlement report.

## Money is an integer and a currency

Every amount is a whole number of the currency's minor unit, beside its
currency code: 3400 EUR is €34.00. Binary floating point can't hold most
decimal fractions exactly: Python's tutorial shows
`0.1 + 0.1 + 0.1 == 0.3` giving False, so float sums drift by fractions
of a cent. A decimal type is exact too, but integers make the rule plain:
a fraction of a cent exists nowhere, so every rounding is a choice made
once, in code (page 5). The exponent comes from a table, never an
assumed 100: ISO 4217's list, as of December 2026, gives the euro and the
pound 2 decimals, the yen 0 and the Bahraini dinar 3. Providers add
quirks: as of December 2026 Stripe takes Icelandic króna, which ISO gives
0 decimals, as two-decimal amounts ending in 00. Different currencies are
never added together.

## The data model

```text
payments        key payment_id; one live payment per basket: unique
                (basket_id) where status isn't declined, cancelled or
                capture_failed; capture_in_doubt still holds it
  basket_id, buyer_id, currency, authorized, captured  (minor units)
  status        pending | authorized | declined | capturing | captured
                | capture_in_doubt | capture_failed | cancelling
                | cancelled
  cancel_requested_at   set by any cancel, whatever the state
  provider_ref  the provider's ID; ours is sent as its reference

payment_shops   key (payment_id, shop_id): a shop's part of a basket
  amount        confirmed, then captured
  commission    12% of amount, rounded once (page 5)
  refunded      the sum of its refunds that haven't failed

refunds         key refund_id ("ref-B77-1"; "ref-B77-x812" for a cancel)
  payment_id, shop_id, amount, requested_by
  status        requested | sent | succeeded | failed

provider_events key (provider, event key): Stripe's event ID; Adyen's
                eventCode, pspReference and a hash of the body, as its
                repeats may differ (page 6). The raw, signed body as
                received, and when it was processed
payouts         key payout_id ("po-812-w53"); unique (shop_id, week)
  amount, currency
  status        created | sending | sent | paid | returned
outbox          work for our workers and events for other services
ledger          accounts, entries, lines and balances (page 5)
```

All of it lives in one relational database, such as PostgreSQL or MySQL,
so a payment's change of state, its ledger entry and its outbox row
commit together or not at all (topic 4, Consistency and reliability).
It needs unique constraints, conditional updates and small transactions,
not raw speed: about 200 ledger lines a second at the peak (page 2).
Ledger tables are split by month.

A ledger kept as a separate service, fed by the outbox, wins when many
products post to one ledger: each posting then needs its own idempotency
key, and the ledger lags the payments by seconds.

Sources: [Python tutorial, floating-point arithmetic](https://docs.python.org/3/tutorial/floatingpoint.html),
[ISO 4217 maintenance agency (SIX)](https://www.six-group.com/en/products-services/financial-information/market-reference-data/data-standards.html),
[Stripe, supported currencies](https://docs.stripe.com/currencies),
[Stripe, idempotent requests](https://docs.stripe.com/api/idempotent_requests),
[Adyen, API idempotency](https://docs.adyen.com/development-resources/api-idempotency),
[Adyen, webhook retries](https://docs.adyen.com/development-resources/webhooks/troubleshoot).
