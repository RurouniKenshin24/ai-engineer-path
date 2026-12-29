# Deep dive: where the limiter sits, and when it fails

## Three places to check

- **The API gateway.** Every public request passes it once, after
  authentication, so it knows the key and its plan, a refusal costs the
  services nothing, and there is one codebase to change. It can't see calls
  between services, and it knows a request's cost only from its endpoint or
  a header.
- **A sidecar proxy** beside each service, such as Envoy calling an external
  rate limit service over gRPC. Go, Java and Python services get the same
  behaviour, and rules change without a redeploy. The price: a local hop, a
  mesh to run, and no view of what a request means to the business.
- **A library inside the service.** No extra hop, and full context: it can
  charge a batch of 50 labels as 50, or limit costly queries rather than
  requests. But it needs one library per language, and every fix means
  redeploying 30 services.

The worked answer uses each where it fits: the gateway for public traffic,
sidecars for internal calls, a library for the label service's leases. A
one-language company might use only a library; one already running a mesh
might route public checks through the limiter service, as Envoy's global
rate limiting does.

## Fail open or fail closed

Failing open means allowing a request when the limiter can't decide; failing
closed means refusing it. Open turns a store outage into a spell without
limits, closed into an API outage. Envoy and Kong both fail open by default,
as of December 2026: Envoy's rate limit filter when its rate limit service
errors, Kong's rate-limiting plugin when its data store does. With Envoy's
`failure_mode_deny` set, or Kong's `fault_tolerant` off, each refuses
instead, answering 500 by default.

Each rule chooses, in its `on failure` field (page 3):

- **Plan limits: open, with a local guard.** Each gateway keeps a token
  bucket per key at the full plan rate. No honest customer is refused; an
  abuser spread over 60 gateways could get up to 60 times its limit until
  the store returns, while the services shed load. Dividing the limit by 60
  would suit evenly spread traffic, but if the edge balances connections
  rather than requests, keep-alive pins a client to one or two gateways, and
  customers under their limit would be refused.
- **Sign-in by IP address: a local limit.** Each gateway allows 30 attempts
  an hour per address, so an attacker could get up to 60 × 30 = 1,800 across
  the region; account lockouts must still hold.
- **The carrier cap: closed by design.** Leases never touch the store, and
  losing the coordinator ends in floors (page 6).

## A deadline, then a breaker

```text
 gateway                 breaker                     counter store
    │── check k_7f3a ───────►│ closed                         │
    │                        │── script, deadline 5 ms ──────►│
    │                        │              no reply          ✕
    │◄── use local bucket ───│ half failed in 1 s: open       │
    │── check k_91c2 ───────►│ open: no call                  │
    │◄── use local bucket ───│                                │
    │                        │── trial call after 1 s ───────►│
    │                        │◄───────────────── reply ───────│
    │                        │ closed: shared counters again  │
```

In the diagram, a check gets no reply within 5 ms and uses the local bucket.
Each gateway keeps a breaker per shard: once half of a second's checks to it
fail, the breaker opens and checks skip the call until a half-open trial
call succeeds (topic 4, Consistency and reliability, covers breakers). The
deadline sits above the 2 ms target, so a slow moment doesn't flip
decisions. An alert fires when over 1% of a region's decisions are
fallbacks.

## What a staff-level interviewer adds

- **"An attack hits the limiter first."** Cheap per-IP limits at the edge
  shed the worst before any shared check; the store's 40% load target leaves
  room for the rest.
- **"How do you roll out a new rule?"** Shadow mode first, then enforce,
  with a kill switch; Stripe's 2017 post on its limiters recommends both.
- **"How do you move off per-server limits?"** Run the shared limiter in
  shadow mode beside them, compare refusals per key, and switch one plan at
  a time.

Sources: [Envoy global rate limiting](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/other_features/global_rate_limiting),
[Envoy rate limit filter](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/rate_limit_filter),
[Kong rate limiting plugin](https://developer.konghq.com/plugins/rate-limiting/reference/),
[Stripe, Scaling your API with rate limiters](https://stripe.com/blog/rate-limiters).
