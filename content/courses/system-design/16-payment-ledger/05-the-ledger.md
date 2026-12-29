# Deep dive: the double-entry ledger

Today's balance is one number changed in place, so its €212 drift has no
history to explain it. A ledger keeps every movement as an entry, and
derives balances from them.

## Debits, credits and accounts

In double entry, every entry has at least two lines, and its debits equal
its credits. A debit increases an asset or expense account and decreases
a liability, equity or revenue account; a credit does the opposite. Each
account has a type, a currency and a normal side, the side that increases
it:

```text
 account, one per currency      type        normal side   balance row
 receivable (from the provider) asset       debit         no
 bank                           asset       debit         no
 shop:812:pending               liability   credit        yes
 shop:812:available             liability   credit        yes
 payouts in transit             liability   credit        no
 commission                     revenue     credit        no
 provider fees                  expense     debit         no
```

The receivable is what the provider owes us; a shop's two accounts are
what we owe it, before and after the return window. Basket B-77's entries
from page 4, in euro cents:

```text
 E1  capture:pay-B77            Dr receivable                 3400
                                Cr shop:812:pending           2288
                                Cr shop:455:pending            704
                                Cr commission                  408
 E2  fee:<provider's line ID>   Dr provider fees                61 (assumed)
                                Cr receivable                   61
 E3  settle:batch-1207          Dr bank         the payout's net total
                                Cr receivable   the same
 E4  refund:ref-B77-1           Dr shop:812:pending            528
                                Dr commission                   72
                                Cr receivable                  600
 E5  release:812:2026-12-28     Dr shop:812:pending   1760 (B-77's part)
                                Cr shop:812:available 1760
 E6  payout:po-812-w53          Dr shop:812:available       184000
                                Cr payouts in transit       184000
 E7  paid:po-812-w53            Dr payouts in transit       184000
                                Cr bank                     184000
```

Lines store signed integers, debits positive and credits negative, as
Square's Books does (its 2019 post), so an entry balances when its lines
sum to zero. The commission is rounded once, half up, and the shop gets
the rest: on a 599 item, 71.88 rounds to 72 and the shop gets 527.
Rounding both parts can leave an entry a cent out. A shop order's last
refund gives back whatever commission is left, never more.

## Posting, and the invariants

One function writes every entry, in the transaction that causes it:

```text
BEGIN;
UPDATE payments SET status = 'captured'
 WHERE payment_id = 'pay-B77' AND status IN ('capturing', 'cancelling')
 RETURNING cancel_requested_at;
  -- 0 rows: ROLLBACK, then by status: captured, already recorded;
  --   capture_in_doubt, Adyen captured after all: set captured, as
  --   E1 stands (page 6); any other, a capture we didn't start: post
  --   it as a break, flag it, and set an authorized one to captured
  -- cancel_requested_at set: add a full refund per shop (page 6)
INSERT INTO entries (entry_id, source_key, effective_on)
VALUES ('E1', 'capture:pay-B77', '2026-12-07');
  -- source_key is unique: a second posting of this event fails
INSERT INTO lines (entry_id, account, currency, amount) VALUES
  ('E1', 'receivable', 'EUR', 3400), ('E1', 'shop:812:pending', 'EUR',
  -2288), ('E1', 'shop:455:pending', 'EUR', -704), ('E1', 'commission',
  'EUR', -408);
-- balances kept on their normal side, updated in account order so
-- two baskets for the same shops can't deadlock
UPDATE balances SET balance = balance + 704
 WHERE account = 'shop:455:pending' AND currency = 'EUR';
UPDATE balances SET balance = balance + 2288
 WHERE account = 'shop:812:pending' AND currency = 'EUR';
INSERT INTO outbox ...;                    -- tell the order service
COMMIT;  -- a deferred check: E1's lines sum to 0 in each currency
```

- **Every entry balances** per currency: checked by the posting function,
  again at commit, and nightly.
- **Nothing is edited.** The application's database role can't update or
  delete lines. A mistake gets a reversing entry naming the one it undoes,
  then a correct one; a month finance has closed takes no new entries.
- **Each source event posts once:** the unique source key turns a
  duplicate webhook, a retried job or a rerun into a no-op.
- **Balance rows match their lines,** nightly; a mismatch stops that
  shop's payouts and pages.
- **Clearing accounts drain.** The receivable for a settled payout, and
  payouts in transit once the bank shows them, net to zero; money left
  there is a missing or wrong entry. Stripe's February 2024 post on its
  Ledger describes watching nonzero clearing balances and their age.

## Hot accounts

With a balance row on the receivable and on commission, every capture
would update the same two rows. Updates to one row take turns, each
waiting for the previous commit, which takes at least the 11 ms round trip
(page 4): roughly 90 updates a second at most. Peak euro captures, 80% of
56 (assumed), are 45 a second, half that; with one standby's region down
and the other at 25 ms, the ceiling falls to 40, below the peak.

So house accounts have no balance row: a nightly job writes each day's
total, and a balance is the last total plus the lines since. Shop
accounts keep rows: a payout needs an exact, locked balance, and even a
shop with 1% of sales sees under one capture a second. Splitting a hot
account into sub-accounts summed on read also works.

The main alternative is a ledger database such as TigerBeetle: as of
December 2026 each transfer is one debit and one credit, and an account
can refuse transfers that would make its debits exceed its credits. It
wins at far higher volumes, at the cost of a second system.

## What a staff-level interviewer adds

- **"Pounds for a euro shop."** One balanced entry per currency, joined
  through a conversion account at the rate used.
- **"Migrate from today's balances."** Open each account with an entry
  from an opening-balances account, then run both for a month, comparing
  daily.
- **"A bug posted wrong commission for a week."** Reverse those entries
  and post correct ones, citing the bug; history stays.

Sources: [OpenStax, journal entries and T-accounts](https://openstax.org/books/principles-financial-accounting/pages/3-5-use-journal-entries-to-record-transactions-and-post-to-t-accounts),
[Square, Books](https://developer.squareup.com/blog/books-an-immutable-double-entry-accounting-database-service/),
[Stripe, Ledger](https://stripe.dev/blog/ledger-stripe-system-for-tracking-and-validating-money-movement),
[TigerBeetle, financial accounting](https://docs.tigerbeetle.com/coding/financial-accounting/),
[TigerBeetle, account reference](https://docs.tigerbeetle.com/reference/account/).
