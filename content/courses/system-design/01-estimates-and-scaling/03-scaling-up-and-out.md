# Scaling up and scaling out

When the estimates say one server won't cope, there are two ways to add
capacity, and most systems use both, in different tiers.

## Vertical scaling: a bigger machine

Scaling up means more cores, more memory or faster disks for the same
server. It needs no change to the code and adds no distributed-systems
problems: no data to split, no copies to keep in step, no extra network
hops. It wins for parts that hold state and are hard to split, above all a
relational database's primary, as long as the data and the write load fit
one machine with room for the next year or two of growth.

Its limits:

- **A ceiling.** There is a largest machine you can buy or rent, and you pay
  for all of it, even in the quiet hours.
- **One machine is one failure.** A crash or a hardware fault takes the
  whole tier down unless a standby takes over.
- **Upgrades interrupt.** Moving to a bigger machine usually means a restart
  or a failover.

## Horizontal scaling: more machines

Scaling out means running several copies of a service behind a load balancer
(page 4). Capacity grows with each copy for work that needs no coordination,
losing one copy loses only its share, and copies can be added for the
evening peak and removed at night, which is what autoscaling does. A deploy
can replace copies a few at a time. The costs: a load balancer to run, more
machines to watch and, for the data tier, partitioning and replication,
which bring hard problems of their own (topic 2, Data).

So the usual shape is: scale out the stateless tiers, such as web and API
servers, from the start; scale the database up as far as is comfortable;
then add read replicas, a cache, and only then partitioning. In an
interview, start with one of everything, find the bottleneck your estimates
point to, and scale that part.

## Stateless services

A service is stateless when an instance keeps nothing between requests that
a later request needs. Any instance can serve any request, and losing an
instance loses no data, so instances can be added, removed and replaced
freely. The state still exists; it moves to shared stores.

```text
                  ┌───────────────┐
     clients ───► │ load balancer │
                  └───────┬───────┘
            ┌─────────────┼─────────────┐
            ▼             ▼             ▼
        ┌───────┐     ┌───────┐     ┌───────┐
        │ app 1 │     │ app 2 │     │ app 3 │   keep nothing between
        └───┬───┘     └───┬───┘     └───┬───┘   requests
            └─────────────┼─────────────┘
            ┌─────────────┼──────────────┐
            ▼             ▼              ▼
      ┌──────────┐   ┌─────────┐   ┌──────────────┐
      │ database │   │  cache  │   │ object store │   shared state
      └──────────┘   └─────────┘   └──────────────┘
```

The diagram shows clients reaching three identical app servers through a
load balancer. The app servers keep nothing between requests; all state
lives in the shared stores below them.

What usually has to move:

- **Sessions.** Keep them in a shared store, such as Redis, Memcached or the
  database, or in a signed token the client sends with each request, such as
  a JWT. A store costs a lookup per request but lets you end a session at
  once; a token needs no lookup but stays valid until it expires unless you
  keep a list of revoked tokens.
- **Uploaded files** on a server's local disk: put them in an object store.
- **Counters and locks** held in one process's memory: move them to the
  database or a shared store.

A local in-memory cache is fine if losing it costs only speed, never
correctness. Long-lived connections, such as WebSockets, tie a client to one
server by their nature; topic 7, Chat app like WhatsApp, deals with them.

Sticky sessions, where the load balancer keeps sending a user to the same
instance, let state stay put, but at a price: load becomes uneven, and a
user's session vanishes when that instance crashes or is replaced in a
deploy. They suit cache locality; they don't replace statelessness.

Sources: [The Twelve-Factor App, Processes](https://12factor.net/processes),
[JSON Web Token, RFC 7519](https://www.rfc-editor.org/rfc/rfc7519.html).
