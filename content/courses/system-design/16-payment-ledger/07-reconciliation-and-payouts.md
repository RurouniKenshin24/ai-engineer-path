# Deep dive: reconciliation and payouts

Three records describe the same money: our ledger, the provider's
settlement reports and the bank statement. Each catches what the others
miss: a report shows a dashboard refund no webhook announced, our ledger
shows the provider's errors, and only the bank shows money arriving.
Finance now matches them by hand in four days; the reconciler does it
every business day by 10:00.

## The daily run

```text
 06:00  fetch every file not yet fetched: each bank statement and
        settlement report issued since the last run, and each Stripe
        daily report now ready (by noon the next day, as of December
        2026), so a weekend's or a holiday's files come in on the next
        business day; store each file raw, with its hash
 06:10  import one row per line, keyed by file and line number; parse
        amounts as decimals, then to minor units by the currency's
        exponent (page 3)
 06:30  match every line not yet matched, from any file, to the ledger
        by our reference, the provider's ID and the line's type
 07:00  post what only the reports know: fees (E2), chargebacks, and
        settlements (E3) once the bank shows the deposit
 07:30  check totals: a payout's lines sum to its net amount, the
        deposit equals it, and its receivable nets to zero
 08:00  send each break to its owner; a missing file is a break too
```

The run above goes from fetching files at 06:00 to handing breaks to
their owners at 08:00. Even the busiest day's 1.3 M lines take minutes to
import and join; the slack before 10:00 is for late files and people. As
of December 2026 both providers itemise each payout: Stripe's payout
reconciliation report lists every payment, refund, dispute and fee in it,
in major units, with our metadata as columns; Adyen's settlement details
report gives each line's journal type, its own reference and ours. So
every line carries `pay-B77` or `ref-B77-1`, and matching is a join, not
a guess. Stripe also warns that a payout can arrive before its report is
ready: the deposit waits, unmatched, for a later run.

## Breaks

```text
 break                          likely cause            what happens
 in a report, not the ledger    a lost webhook, or a    check it, post it,
                                dashboard action        flag it
 a charge with nothing behind   a capture on a basket   post it, flag it,
 it                             we cancelled            refund it in full
 in the ledger, not a report    after the cut-off       wait 3 days, then
                                                        a break
 amounts differ                 a bug, or a new fee     a person; never
                                                        fixed by code
 deposit differs from the net   the bank, or a line     a person
                                missing
 a shop's payout came back      wrong bank details      post it back, ask
                                                        the shop
```

The table lists each kind of break, its likely cause and what happens to
it. A capture with nothing behind it, for a basket we cancelled or items
no shop will send, is always refunded in full (page 6). Timing
differences, such as a capture just before the provider's cut-off, close
when the line matches in a later run; assume 1% of lines, 2,600 a day.
True breaks, assumed at 1 in 20,000 lines, are about 13 a day and 65 on
the peak day: work for one person, if each has an owner, a reason and an
age. One still open after 5 business days goes to finance's lead. An
amount is never changed to make a match: a wrong entry is reversed and
reposted (page 5).

Reruns change nothing: files are versioned, postings carry source keys
such as `fee:<provider's line ID>`, and breaks are keyed by the line that
raised them. A re-issued report is a new version, compared with the old;
its differences become breaks.

## Payouts

Each Monday at 02:00 the payout job takes each shop in turn:

```text
BEGIN;
SELECT balance FROM balances
 WHERE account = 'shop:812:available' AND currency = 'EUR'
   FOR UPDATE;            -- 184000; under 1000 (page 2): skip a week
INSERT INTO payouts (payout_id, shop_id, week, amount, status)
VALUES ('po-812-w53', 812, '2026-W53', 184000, 'created')
ON CONFLICT (shop_id, week) DO NOTHING;
  -- nothing inserted: a second run; post nothing, COMMIT
-- post E6 with source key payout:po-812-w53, and an outbox row
COMMIT;

-- transfer worker, fed by the outbox
UPDATE payouts SET status = 'sending'
 WHERE payout_id = 'po-812-w53' AND status = 'created';
  -- 0 rows: someone else has it; send nothing
  -- 1 row: commit; call the bank, key po-812-w53, 1-minute timeout
UPDATE payouts SET status = 'sent'
 WHERE payout_id = 'po-812-w53' AND status = 'sending';
  -- 0 rows: the statement or the sweeper got there first; stop
```

The payout's ID is the bank's idempotency key, which we assume it keeps
for 7 days (banks differ), and the statement's reference. Every move below
is conditional on the state it leaves, so a late worker changes 0 rows:

```text
 from           who, and when                          to
 created        transfer worker claims it              sending
 sending        worker, once the bank accepts          sent
 sending        sweeper, an hour after the last call,  sending; it
                until day 6 of the key's 7             retries, same key
 sending        sweeper from day 6 (a person if the    created, with a
                bank has no status query), once the    new outbox row;
                bank confirms no such transfer         E6 stands
 sending        the same, but the bank has it          sent
 sending, sent  worker or sweeper: the bank refuses    returned
 sending, sent  reconciler, on the statement's debit   paid, with E7
 paid           reconciler, the money comes back       returned
```

A payout is never sent blindly: once the key may be forgotten, only the
bank's answer decides, and with a 1-minute timeout no worker is still
calling when the sweeper acts. `returned` posts, with source key
`returned:po-812-w53`, the money back to the shop's available balance,
from payouts in transit or, once paid, from the bank.

The lock decides the race with refunds. A refund after release debits the
shop's available account under the same lock, so a payout and a refund
can't spend the same money; if the balance goes negative, later sales
repay it before the next payout, as page 1 asks.

## What a staff-level interviewer adds

- **"Reconcile in real time."** Match each webhook as it lands for early
  warnings; the daily run stays the authority.
- **"How do auditors know nothing is missing?"** Completeness checks:
  every capture has its entry, every report line its match, and every
  clearing account drains. Stripe's 2024 Ledger post credits its Ledger
  and data-quality checks with "over 99.9999%" explainability of money
  movement, with people analysing the long tail that remains.

Sources: [Stripe, payout reconciliation report](https://docs.stripe.com/reports/payout-reconciliation),
[Stripe, report data availability](https://docs.stripe.com/reports/options),
[Adyen, settlement details report](https://docs.adyen.com/reporting/settlement-reconciliation/transaction-level/settlement-details-report),
[Stripe, Ledger](https://stripe.dev/blog/ledger-stripe-system-for-tracking-and-validating-money-movement).
