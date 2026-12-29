# The high-level design

Everything that changes money goes through one payment API and one
database. The provider and the bank are the outside world, and a daily
job compares our records with theirs.

```text
 buyer app, order service, support tool, shop dashboard
                      │
                      ▼
            ┌───────────────────┐  authorize, capture,  ┌───────────────┐
            │    payment API    ├──────────────────────►│ payment       │
            └─────────┬─────────┘  cancel, refund       │ provider      │
                      │ one commit: new state,          └──┬─────────┬──┘
                      ▼ ledger entry, outbox row           │         │
 ┌─────────────────────────────────────────┐   webhooks    │         │
 │ payments DB: payments, refunds, ledger, │◄── receiver ◄─┘         │
 │ payouts, provider events, outbox; one   │             daily net   │
 │ primary, standbys in two other regions  │             takings     ▼
 └────┬─────────────────┬──────────────┬───┘                ┌───────────────┐
      ▼                 ▼              ▼                    │ marketplace's │
  sweeper,         reconciler      payout job ─────────────►│ bank account  │
  outbox relay,         ▲          (Mondays)   transfers    └───────┬───────┘
  release job           │                                           ▼
                        └── provider reports, bank statements     shops
```

The diagram shows the buyer's app, the order service, support and the
shop dashboard calling the payment API, which calls the provider and
writes each change of state together with its ledger entry and an outbox
row. The provider's webhooks come back through a receiver into the same
database. The provider pays the day's net takings into the marketplace's
bank account, and the jobs along the bottom, described below, finish
stuck work, check our records against theirs and pay the shops.

## Where the state lives

- **The payments database** is the truth for payments, refunds, payouts and
  the ledger. Each commit waits until a standby in one of two other
  regions has it: PostgreSQL's quorum setting, `ANY 1 (…)` over those two
  standbys, does this as of December 2026. Losing the primary's zone or
  its whole region then loses nothing recorded, and with one standby's
  region down the other still confirms commits. A failover promotes the
  standby further ahead and fences the old primary (topic 2, Data).
- **The cost** is a round trip to another region on every commit, about
  11 ms between nearby European regions (topic 1, Estimates and scaling
  basics). A request makes a few commits, well inside its 300 ms; but a
  row that every payment updates feels it (page 5).
- **The provider** is the truth about what it charged. Every call carries
  our ID as its reference, so its reports match line by line (page 7).
- **Shops' statements** read from a replica a few seconds behind; payouts
  read the primary.

An asynchronous standby in another region costs less and commits faster,
but losing the region loses the last seconds of entries, to be rebuilt
from the provider's and the bank's records: page 1 forbids that. A
database that replicates by consensus across three regions, such as
Spanner or CockroachDB, gives the same guarantee without standbys to
manage.

## Workers and jobs

- **The outbox relay** hands outbox rows to workers (captures, refunds,
  bank transfers) and events to other services (topic 3, Caching and
  queues).
- **The sweeper** runs every minute and finishes any payment, refund or
  payout left in an in-between state longer than it should be, such as
  `capturing` after a crash (page 6). Topic 8, Limited-seat ticket sale,
  calls its job for stuck orders a reconciler; here that name means the
  next job.
- **The reconciler** runs every business day and matches the provider's
  reports and the bank statement to the ledger, line by line (page 7).
- **The release job** moves each shop's sales from pending to available
  once the return window has passed, 21 days after capture: up to a week
  to deliver (assumed) and 14 days to return.
- **The payout job** pays shops on Mondays; a daily export sends each
  account's totals to the general ledger.

## One basket's money

```text
 when         from                payment service         provider, bank
 7 Dec 10:02  buyer, B-77-pay-1 ► pay-B77 pending ──────► authorize 4000
 7 Dec 10:02  ◄─── authorized ─── authorized ◄─────────── held
 7 Dec 11:40  shops: 3400 ──────► capturing ────────────► capture 3400
 7 Dec 11:40                      captured, E1 ◄───────── succeeded
 9 Dec                            fee 61 (assumed), E2 ◄─ payout and report
 10 Dec                           deposit matched, E3 ◄── bank statement
 11 Dec       support: 600 ─────► ref-B77-1 sent, E4 ───► refund 600
 28 Dec 01:00 release job ──────► 1760 available, E5
 28 Dec 02:00 payout job ───────► po-812-w53, E6 ───────► transfer
 29 Dec                           transfer matched, E7 ◄─ bank statement
```

Basket B-77 (page 3) is authorized for €40.00 at 10:02 and captured for
€34.00 once both shops have answered. Settlement comes next: the provider
pays each day's captures, less refunds and its fees, two business days
later (assumed), with a report listing every payment in the payout. On 11
December support refunds a €6.00 book returned to shop 812. On 28
December the release job makes the rest of shop 812's share available,
and the payout job pays it with the shop's other sales. E1 to E7 are the
ledger entries each step writes (page 5).

Sources: [PostgreSQL, synchronous replication](https://www.postgresql.org/docs/current/warm-standby.html#SYNCHRONOUS-REPLICATION).
