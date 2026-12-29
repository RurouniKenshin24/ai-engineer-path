# The brief

Your company runs an online marketplace where about 30,000 independent
shops sell books, games, stationery and gifts. Buyers in six countries
(Ireland, France, Germany, the Netherlands, Spain and the UK) fill one
basket from several shops and pay once. The marketplace takes a commission
and pays each shop what it is owed.

Today each shop's balance is one number that code adds to and subtracts
from. Last month a retried refund paid a buyer twice, a balance drifted by
€212 that nobody could explain, and finance spent four days matching the
card provider's reports by hand. You are asked to design the payment
system again, with a ledger at its heart.

## Who uses it

- **Buyers** pay by card or a wallet through one third-party payment
  provider. They may cancel before shipping, and return items within 14
  days of delivery.
- **Shops** see their balance and every sale and refund behind it, and
  are paid every Monday.
- **Support staff** refund all or part of an order, sometimes in several
  steps for one order.
- **Finance** closes the books monthly and must explain every cent.
- **The payment provider** authorizes, captures and refunds payments,
  sends notifications (webhooks), and pays each day's takings, net of
  refunds and its fees, into the marketplace's bank account, with a
  report of what each payout contains.

## The scale

Treat these as given: they are this brief's assumptions.

- 30,000 shops and about 4 million buyers. Baskets are in euros or pounds,
  never both.
- On an ordinary day, 240,000 baskets, each from 1.5 shops and worth €36
  on average; the busiest hour runs at 3 times the day's average rate.
- On the year's busiest day, a sale in late November, 1.2 million
  baskets, with its busiest hour at 4 times that day's average rate.
- The commission is 12% of each shop's sales, given back on refunded
  items. About 5% of shop orders get a refund, half of them partial.
- A shop confirms each order within 24 hours; only then is the buyer
  charged, and only for what the shop can send.
- Finance keeps every record for 10 years.

## The hard constraints

1. **Charge once.** A buyer is never charged twice for a basket, nor for
   items a shop can't send, whatever the retries, crashes or late
   messages.
2. **Every cent recorded.** Every movement of money (a capture, refund,
   fee, settlement, payout or chargeback) is recorded as a balanced entry
   in the ledger. Nothing is edited or deleted, and nothing the ledger has
   recorded is lost, even if a data centre or a whole region is.
3. **Refunds bounded.** The refunds on a shop's order never add up to more
   than the buyer paid for it.
4. **Shops paid right.** Each Monday a shop receives exactly its available
   balance, once. Money still inside the return window isn't paid out, and
   a refund that comes later is taken from the shop's next payouts.
5. **Reconciled daily.** By 10:00 each business day, every line of the
   provider's reports and the bank statement is matched to the ledger, or
   listed as a difference with an owner.

## Before you read on

Write your own design first: choose "Write a design" below. It opens a file
with this brief and a heading for each point a good answer covers. Give
yourself about 45 minutes (topic 1, Estimates and scaling basics, page 5,
suggests how to spend them), and state the assumption behind every number.
Topic 8, Limited-seat ticket sale, shows how to pay a provider once; this
design goes on to the ledger, refunds, settlement and reconciliation. The
worked answer is one good answer, not the only one.
