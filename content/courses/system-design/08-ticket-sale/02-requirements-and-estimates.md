# Requirements and estimates

Turn the brief into requirements you can check, and say what you are leaving
out before you draw anything.

## Functional requirements

1. Join the queue for the sale, from 09:30, signed in to an account verified
   by phone before sale day.
2. See your place, and an honest estimate, until you are let in or the seats
   are gone.
3. Once let in, see which seats are free and hold up to 4, chosen on the map
   or as the best available in a price band.
4. Pay for a hold, and receive tickets.
5. Give seats back by leaving, or by letting the hold run out.

## Non-functional requirements

- **No double sale:** every seat has at most one ticket, through crashes,
  failovers and the loss of a region.
- **Money matches tickets:** each order is charged at most once, and every
  approved payment ends in tickets or is cancelled.
- **Hold length:** 6 minutes to start paying (page 5 explains the number).
  Once payment starts, the seats stay reserved until it settles; a payment
  unsettled after 10 minutes is cancelled at the provider, then its seats
  are released (page 7).
- **Responsive:** 99% of hold requests answered within 1 second for the
  people let in.
- **Fair:** one place in the queue per account; everyone who joins before
  10:00 has the same chance; later arrivals queue in order.
- **Fails closed:** if part of the system fails, people wait longer; it
  never lets everyone in at once.
- **Contained:** the sale has its own servers and database, and a capped
  share of the two things it shares with the platform, the account service
  and the card provider account (page 4), so other events keep selling.

## Scope cuts

Resale and transfers, changing prices during the sale, how the seat map is
drawn, sending tickets and scanning them at the gate, and cancelling the
show, which comes back as a follow-up on page 7.

## Estimates

The brief gives seats, people and the 4-ticket limit. Everything else here
is an assumption to confirm with the interviewer:

```text
in the queue at 10:00   assumed                   = 1.5 million, 0.5 later
status checks           2,000,000 / every 20 s    = at most 100,000 a second
joins, last 2 minutes   half of 1.5 million / 120 = about 6,250 a second
orders                  40,000 seats / 2.5        = 16,000
seats per admission     60% buy x 2.5 seats       = 1.5
admissions to sell out  40,000 / 1.5              = about 26,700
admission rate          10,000 shoppers / 5 min   = 2,000 a minute
time to sell out        26,700 / 2,000            = about 13 minutes
share ever let in       26,700 / 2,000,000        = about 1.3%
hold attempts           2,000 x 2 / 60 s          = about 67 a second
seat-map reads          10,000 every 5 s          = 2,000 a second
authorizations          16,000 / 13 minutes       = about 20 a second
```

The assumptions behind them: of the brief's 2 million, 1.5 million join the
queue before 10:00, half of them in the last two minutes, and half a million
in the minutes after; a waiting page checks its status every 20 seconds; an
order averages 2.5 seats; 60% of the people let in buy while seats last; the
booking servers are load-tested to serve 10,000 shoppers at once, each
spending about 5 minutes; a shopper makes 2 hold attempts on average.

What the numbers decide:

- **About 98.7% of these people will never be let in,** and over 99% won't
  get a ticket. The system's main work is saying no: early, fairly and
  cheaply.
- **100,000 status checks a second** must each cost almost nothing: a
  signature check and one number cached at the edge, with no database read
  (page 6). Jittered polling (topic 4, Consistency and reliability) stops
  them landing together at 10:00.
- **Behind the waiting room, the load is small:** about 67 hold attempts and
  20 orders a second, which one relational primary handles easily, as an
  order of magnitude. The hard part is correctness when many people want the
  same rows.
- **Without a waiting room,** 2 million people trying a hold in the first
  minute make about 33,000 attempts a second, nearly all for the same few
  hundred good seats, and their seat-map reads alone reach 400,000 a second.
- **About 20 authorizations a second,** plus other events' payments, fill
  one large provider's default limit for an endpoint: the sale needs a
  higher limit agreed weeks ahead, or fewer admissions (page 7).
