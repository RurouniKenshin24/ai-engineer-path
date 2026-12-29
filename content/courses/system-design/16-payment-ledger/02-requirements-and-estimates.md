# Requirements and estimates

## Functional requirements

1. Authorize a basket's total at checkout, with an idempotency key.
2. Once its shops have confirmed, or after 24 hours, capture only what
   they confirmed; cancel a payment the buyer drops before capture.
3. Refund all or part of a shop's order, in one or several steps.
4. Record every movement of money in a double-entry ledger, and show each
   shop its balances and the entries behind them.
5. Pay each shop's available balance every Monday.
6. Reconcile every business day against the provider's reports and the
   bank statement.
7. Send daily account totals to finance's general ledger, for which this
   ledger is a sub-ledger.

## Non-functional requirements

- **Durability:** a ledger entry counts as recorded only once a standby
  in another region has it (page 4).
- **Availability:** the payment API accepts 99.95% of valid requests over
  30 days, excluding the provider's own outages (below).
- **Latency:** our own work adds at most 300 ms at the 99th percentile to
  a checkout, on top of the provider's call.
- **Retention:** 10 years, as the brief says.

Relaxations:

- **The provider is down:** with one provider, by the brief, nobody can
  pay. Checkout says so, and nothing is charged. Calls in flight have
  unknown outcomes and stay unsettled until it answers (page 6): the
  ledger is late, never wrong.
- **A failover:** for about 2 minutes (an assumption) while a standby
  takes over, payment calls fail and buyers retry with the same key.
- **Reconciled by 10:00** means every file in hand by 06:00. As of
  December 2026 Stripe's report on a day is normally ready by noon the
  next day, so a day's activity is normally matched by 10:00 on the
  second business day after it.
- **Small balances:** a shop owed under €10.00 (an assumption) waits for
  a later Monday.

The table names the page where each constraint holds, at the peak and
in each failure.

```text
 where page 1's constraints are shown to hold
 constraint          peak hour   zone or region lost   provider down
 1 charge once       page 6      page 4                page 6
 2 every cent        page 5      page 4                page 6
 3 refunds bounded   page 6      page 4                page 6
 4 shops paid right  page 7      page 4                page 7
 5 reconciled        page 7      page 7                page 7
```

Scope cuts: currency conversion (each basket and shop has one currency),
fraud scoring, tax invoices, the accounting system itself, licences for
holding shops' money (assumed arranged) and receipts (topic 10,
Notification system).

## Estimates

```text
baskets, ordinary day   240,000 / 86,400 s         = about 2.8 a second
busiest hour            2.8 x 3                    = about 8 a second
peak day, busiest hour  1,200,000 / 86,400 x 4     = about 56 a second
shop orders             240,000 x 1.5              = 360,000 a day
refunds                 360,000 x 5%               = 18,000 a day
money taken             240,000 x €36              = about €8.6 M a day
provider calls, peak    56 authorizations + 56 captures + refunds
                        and look-ups (5, assumed)  = about 120 a second
ledger lines            240,000 baskets x 6        = about 1.4 M a day
ledger lines, peak      56 captures x 3.5 lines    = about 200 a second
storage                 1.4 M x 365 x 150 bytes    = about 80 GB a year;
                        entries add half again
                        (assumed), x 10 years      = about 1.2 TB a copy
report lines            captures + refunds         = about 260,000 a day,
                                                     1.3 M on the peak day
```

The assumptions behind them: most shops confirm within the hour, so
captures follow checkouts; a basket's life writes about 6 ledger lines, a
capture 3.5 of them (page 5); a line takes about 150 bytes with indexes.

What the numbers decide:

- **Volumes are small.** 56 payments and about 200 ledger lines a second
  at the peak fit one relational primary. The hard part is being right,
  not being fast.
- **Except on one row.** A balance row that every capture updates would
  cap the whole marketplace (page 5).
- **The provider's limits.** 120 calls a second, 56 of them to one
  endpoint, exceed Stripe's defaults of 100 a second overall and 25 per
  endpoint (topic 8, Limited-seat ticket sale, page 7, as of December
  2026). Its cap of 50 requests in progress is close too: at 0.3 s a call
  (assumed), 120 a second keeps 36 in flight. Agree an increase well
  ahead, as Stripe asks six weeks' notice for a large one, and pace calls
  with a token bucket (topic 6, Rate limiter as a service),
  authorizations first: a capture can wait an hour, a buyer can't.
- **Small errors add up.** One cent wrong on one line in a hundred is
  1.4 M x 1% x €0.01 = €140 a day, about €51,000 a year. Totals compared
  to the cent show that something is off, not where, and an error between
  a shop and commission doesn't move them: line-by-line checks find both
  (page 7).
- **Storage** fits one database for 10 years, split by month.

Sources: [Stripe, rate limits](https://docs.stripe.com/rate-limits),
[Stripe, report data availability](https://docs.stripe.com/reports/options).
