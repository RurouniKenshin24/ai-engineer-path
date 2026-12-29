# The brief

Your company runs a ticketing platform for venues across one country:
theatres, clubs, arenas. On a normal day its busiest minute brings about
2,000 requests a second, and a sell-out takes hours. Then a band that split
up fifteen years ago announces a single reunion show at the national
stadium, and the platform has the only tickets.

You are asked to design the sale.

## Who uses it

- **Fans** buy on their phones or laptops. Each needs an account on the
  platform, and most have never used it before.
- **The promoter** sets the seat map, the prices and the rules, and wants
  the sale to look fair in the press the next morning.
- **Resellers** want as many good seats as they can get, by any means,
  including software that clicks faster than any person.
- **The platform's other customers** keep selling tickets for their own
  events on the same day.

## The scale

Treat these as given: they are this brief's assumptions.

- 40,000 numbered seats in 50 sections, at four prices. Fans choose seats
  on a seat map or ask for the best available in a price band.
- The sale opens at 10:00 on a Saturday. Marketing expects about 2 million
  people to be trying at that moment.
- Each account may buy at most 4 tickets.
- Payment goes through a third-party card provider, and the buyer's bank
  may ask them to confirm the payment in a banking app or by a code.

## The hard constraints

- **Never sell a seat twice.** Not rarely: never. Two fans arriving at the
  gate with tickets for the same seat is the headline nobody wants.
- **Money must match tickets.** Never charge a fan for seats they don't
  get, never charge twice for one order, and a fan whose payment went
  through gets their tickets.
- **Time to pay.** Seats a fan has picked are theirs for long enough to
  pay, including a bank's check that can take a few minutes.
- **Fair.** Each person gets one chance. Joining at 09:40 or at 09:59
  makes no difference, and extra tabs, refreshing or bots don't help.
- **Honest.** People learn where they stand, and learn quickly when the
  tickets are gone, rather than waiting an hour for nothing.
- **Contained.** The fans who are let in get a responsive site, and the
  platform's other events keep selling as usual.

## Before you read on

Write your own design first: your requirements and scope cuts, the few
estimates that decide something, the API and the data model, a diagram, and
then the hard parts: how a seat is reserved and released, how 2 million
people are let in, and what happens when a payment fails. Give it about 45
minutes, as in an interview (topic 1, Estimates and scaling basics, suggests
how to spend them). "Write a design" below starts a file with this brief and
a heading for each point a good answer covers.

The pages after this one work through a single answer. Other designs can be
just as good, so each deep dive says which alternatives exist and when each
one wins.
