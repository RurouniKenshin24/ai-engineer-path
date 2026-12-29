# Requirements and estimates

## Functional requirements

- Decide whether each request is within every limit that applies, and if
  not, say which limit refused it and when to retry.
- Limit by API key and plan, by endpoint, by IP address for visitors who
  aren't signed in, and by tenant or calling service for internal calls. A
  request can cost more than one, as a label costs 5.
- Change rules while running, such as a new plan, an enterprise override or
  a block, with effect everywhere within 30 seconds.
- Run a new rule in shadow mode first, logging what it would refuse.
- Report usage per key, for customers' dashboards and for support.

## Non-functional requirements

- **Latency:** at most 2 ms at the 99th percentile. A round trip between
  regions takes from about 10 ms to over 200 ms (topic 1, Estimates and
  scaling basics, page 2), so nothing on the request path may leave the
  region.
- **Availability:** a limiter failure must not become an API failure, even
  if limits loosen meanwhile (page 7).
- **Accuracy:** per key, at most 10% over for a few seconds and never a
  refusal under the limit. For keys sending through several regions at once,
  agree a looser bound (page 4): a few seconds of overshoot, and about a
  second's refill refused after a burst elsewhere, more if totals arrive
  later, up to the whole burst. That beats a cross-region round trip, or
  fixed shares that refuse them whenever their traffic moves. The carrier
  cap is a ceiling that is never crossed. Approximate limits are normal: as
  of December 2026, Amazon API Gateway documents its throttles as
  best-effort targets.
- **Growth:** add shards as traffic grows.

## Scope cuts

- **Monthly quotas tied to billing.** They must survive restarts and be
  audited, so they belong in the billing database.
- **Network floods,** which the edge provider absorbs before traffic reaches
  the gateways.
- **Bot detection and per-account sign-in protection,** which the identity
  team owns. Per-IP limits do little against 1.5 million addresses.

## Estimates

- **Checks:** 200,000 requests × 2 limits = 400,000 checks a second at the
  peak. US East takes half, 200,000; the EU 120,000; Asia-Pacific 80,000.
- **Store capacity:** assume one primary of the counter store runs about
  100,000 short scripts a second (an order of magnitude; measure your own),
  and load it to 40% at the peak, so that a failover or an attack has room:
  40,000 a second each. Counting a script per check is conservative, as a
  key's own limits share one script (page 5). US East needs 200,000 / 40,000
  = 5 primaries, the EU 3 and Asia-Pacific 2, each with one replica: 20
  nodes in all.
- **Memory:** 45,000 busy keys × 2 counters = 90,000 counters. During the
  sign-in attack, 1.5 million IP addresses × 2 hourly windows add 3 million.
  Assume 150 bytes per counter, key name and the store's overhead included:
  3.09 million × 150 bytes ≈ 460 MB, under 1 GB with replicas. Memory
  doesn't size this store; calls a second and round trips do.
- **Latency budget:** a round trip inside one zone takes a few hundred
  microseconds, and one between zones about a millisecond or a few (topic
  1). With three zones, about two checks in three reach a primary in another
  zone, so the 2 ms (one round trip, the script and some queueing) holds
  only if that trip measures near 1 ms. If slower, give each zone its own
  counters and exchange totals (page 4), bringing that overshoot to nearly
  every key.
- **Rules:** about 10,000, mostly enterprise overrides, at a few hundred
  bytes each: a few megabytes, which every gateway holds in memory.
- **Usage reports:** gateways send per-key totals to the metrics pipeline
  every 10 seconds.

Sources: [Amazon API Gateway throttling](https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-request-throttling.html).
