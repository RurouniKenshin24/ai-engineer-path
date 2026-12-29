# The brief

A travel company sells flights, rail tickets and hotel stays in Europe and
North America through its app and website. About 20 product teams send
customers messages: sign-in codes, booking confirmations, gate and platform
changes, check-in reminders, price alerts and offers. Today each team sends
on its own, with its own provider accounts. Last winter one traveller got
the same delay alert four times: three services each sent it, and one of
them sent it twice after a retry. Another waited 9 minutes for a sign-in
code because a campaign had used up the shared SMS account's throughput.
The platform team must build one notification service for all of them.

## Who uses it

- **Product teams,** through an API: "tell customer 81 that booking B-1194
  is confirmed", with the values its template needs. A team chooses the
  kind of message, never the channel or the provider.
- **Customers:** 30 million accounts. Every account has an email address, 9
  million have a verified mobile number, and 14 million customers use the
  app, on about 20 million devices.
- **Marketing staff,** who send campaigns to segments of customers.
- **Support staff,** who look up what a customer was sent, when, on which
  channel, and why anything wasn't.

## The scale (assumptions)

- On an ordinary day: 20 million push notifications, 8 million emails and
  900,000 text messages (SMS), two thirds of the texts being sign-in codes.
- The busiest hour runs at 3 times the day's average rate.
- At most one campaign a day: up to 10 million messages, 6 million by push
  and 4 million by email, sent over 2 hours.
- When a storm closes an airport, up to 100,000 travellers must hear within
  5 minutes: each by push or, for the 30% with no app, by text, and each by
  email as well.
- A text costs about 3 cents on average, though prices vary by country; an
  email or a push, a fraction of a cent.

## The hard constraints

1. A sign-in code or a disruption alert is handed to a provider within 10
   seconds of the request, 99 times in 100, even while a campaign is
   sending.
2. Every accepted notification ends in a recorded outcome: handed to a
   provider, dropped by a rule (an opt-out, a cap, an expiry) with the
   reason, failed, or unknown when a provider never answered. For codes and
   alerts that happens within 2 minutes, and a failure pages the team on
   call.
3. A team's retries and replays never make a customer receive the same
   notification twice, and neither do the service's own retries.
4. Customers choose, per kind of message and per channel, what they get,
   and an opt-out applies within a minute to everything not yet handed to a
   provider. Offers and price alerts never arrive between 21:00 and 08:00
   in the customer's time zone, nor more than 2 in any 24 hours, across all
   channels.
5. Codes and alerts keep flowing when any one provider fails.
6. Support can see the last 90 days of any customer's notifications.

## Before you read on

Write your own design first: choose "Write a design" below. It opens a file
with this brief and a heading for each point a good answer covers. Give
yourself about 45 minutes, as in an interview (topic 1, Estimates and
scaling basics, page 5), and state the assumption behind every number. Then
read the worked answer and compare: it is one good answer, not the only
one. It builds on the queues, idempotency keys and dead letters of topic 3,
Caching and queues, and the retries and circuit breakers of topic 4,
Consistency and reliability.
