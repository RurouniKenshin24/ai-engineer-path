# Deep dive: counting less often

A store call per check is accurate, but it costs a round trip and sends
every request for a hot counter to one shard.

## Local counters, synced later

Each gateway counts locally. Every interval T, it adds its unsent count to
the shared total with one INCRBY and reads the new total back; in between,
it decides on that total plus its own unsent count. With 60 gateways and T =
100 ms, a counter costs at most 600 store calls a second: 33 times fewer for
the free tier's 20,000 a second (page 5).

The price is overshoot. The store lacks every gateway's unsent count, and a
gateway's copy of the total can be an interval old, so the fleet admits at
most about 2 × R × T beyond the limit, where R is the arrival rate; nearer R
× T when the gateways' syncs are spread out. A client sending 2,000 a second
at a limit of 100 a second, with T = 100 ms, could get up to 500 through in
a second instead of 100. Against a limit of 6,000 a minute, the same 400 at
most are under 7%. So local counting suits busy shared counters and long
windows, while per-key, per-second plan limits keep the check per request.
As of December 2026, Kong's rate-limiting plugin offers both: its
`sync_rate` sets the interval, and its default, -1, is synchronous.

## Leases for a cap that must hold

The carrier cap allows no overshoot. A quota coordinator grants each
label-service instance a share of it for 10 seconds, renewed every 2 seconds
and sized by the instance's recent demand. Requests over an instance's share
queue, and one that has waited 2 seconds fails with 503.

```text
 label instance                                     quota coordinator
  t=0   │── ask, demand 40 a second ────────────────────────►│
        │◄─────────────────────── 40 a second until t=10 ────│
  t=2   │── renew, demand 45 ───────────────────────────────►│
        │◄─────────────────────── 45 a second until t=12 ────│
  t=4   │── renew ───────────────────► ✕ lost                │
  t=12  │   lease over: the floor, 23 a second               │
  t=14  │── renew ──────────────────────────────────────────►│
        │◄─────────────────────── 42 a second until t=24 ────│
```

In the timeline, renewals are lost from t = 4: the instance keeps 45 a
second until its lease ends at t = 12, then the floor until t = 14.

Shares may add up to 1,425 a second, a 5% margin under the cap; the floor is
that divided by the most instances that can exist at once, 60: 23 a second,
rounded down. The coordinator's record:

```text
 instance   share   lease ends   counted as
 label-07   45      t=12         45
 label-19   23      t=13         23      no share is below the floor
 label-31   -       t=6, silent  23      until the orchestrator says it
                                         has stopped
 a share is granted only if "counted as" then adds up to 1,425 or less
```

- Each lease is timed from when the instance asked, on its own monotonic
  clock, so a slow reply can't stretch it.
- Capacity moves between instances only once the old, larger lease has
  expired, so shares trail demand by about 10 seconds.
- Cut off, an instance keeps its share until the lease ends, then drops to
  the floor until its next lease. A new instance prints nothing before its
  first lease.

So the cap holds as long as no more than 60 instances exist at once, deploys
included, and clocks tick at nearly the same rate: 60 floors need only
1,380. The price: a quiet instance holds 23 a second it may not use. At a
peak of 1,300 labels a second (assumed) from 48 instances, a long outage
leaves 48 × 23 = 1,104: some labels wait or fail, which beats a 10-minute
suspension. Envoy's rate limit quota filter, as of December 2026, works
similarly, with expiring assignments and a set fallback.

## What a staff-level interviewer adds

- **"Two regions lose contact for an hour."** Each counts alone, so a key
  using both may get twice its limit; on reconnecting, totals older than a
  few seconds are dropped, not charged. Cut-off label instances fall to
  their floors.
- **"The coordinator's region fails."** A standby waits one lease length
  before granting, since it can't see the old grants, and counts a floor for
  every running instance it hasn't heard from.
- **"Can it be exact across regions?"** Only with a cross-region round trip
  per request.

Sources: [Kong rate limiting plugin](https://developer.konghq.com/plugins/rate-limiting/reference/),
[Envoy rate limit quota filter](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/rate_limit_quota_filter).
