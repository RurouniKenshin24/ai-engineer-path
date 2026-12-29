# The brief

A logistics company sells a public API for tracking parcels, quoting
shipping prices and printing shipping labels. Online shops, warehouse
systems and mobile apps call it with API keys. Today each API server counts
requests in its own memory, so a customer's real limit depends on how many
servers its traffic happens to reach, and it changes whenever the fleet
scales. The platform team is asked to build one rate limiter that every team
shares: the public API gateway first, then about 30 internal services
written in Go, Java and Python.

## Who uses it

- **API customers,** about 80,000 keys on three plans. Free: 10 requests a
  second. Business: 100 a second, with bursts of up to 300. Enterprise: up
  to 3,000 a second, set by contract. Printing a label counts as 5 requests.
- **Visitors who aren't signed in,** on the sign-up, sign-in and
  password-reset pages: at most 30 attempts an hour from one IP address.
- **Internal services,** which limit how often each tenant or calling
  service may use them.
- **Support staff,** who change a key's plan or block an abusive key.

## The scale (assumptions)

- 200,000 requests a second worldwide at the weekday peak, three times the
  average.
- Three regions: US East takes half the traffic, the EU 30% and Asia-Pacific
  20%.
- Each request is checked against two limits on average: its key's plan, and
  one limit for the endpoint or the IP address.
- About 45,000 keys send at least one request in a busy minute.
- In the worst credential-stuffing attack so far, sign-in requests came from
  1.5 million IP addresses in one hour.

## The hard constraints

1. The check adds at most 2 ms at the 99th percentile to a request, in the
   region that serves it.
2. A customer under its limit is never refused by the limiter. A key running
   up to 10% over its limit for a few seconds is acceptable.
3. If the limiter or its store fails, the API keeps serving: its target,
   99.95% of requests served in a month, doesn't change.
4. Labels are printed by a carrier partner whose contract allows 1,500 label
   requests a second from the whole company, across all regions. Going over
   suspends the company's access for 10 minutes, so this cap must never be
   broken.
5. A plan change or a block reaches every region within 30 seconds.
6. A refused client is told which limit it hit and when to try again.

## Before you read on

Write your own design first: choose "Write a design" below. It opens a file
with this brief and a heading for each point a good answer covers. Give
yourself about 45 minutes, as in an interview (topic 1, Estimates and
scaling basics, page 5), and state the assumption behind every number. Then
read the worked answer and compare. It is one good answer, not the only one.
The single-process algorithms, such as the token bucket, are in topic 4,
Consistency and reliability; this topic shares them across servers and
regions.
