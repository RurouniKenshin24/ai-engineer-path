# Deep dive: counters that many servers share

One key's requests can reach several of US East's 60 gateways (assumed) in
the same millisecond, so each counter update must be one indivisible step.

## The race

```text
 gateway A                  counter store                  gateway B
     │── read tokens ────────────►│                             │
     │◄──────────────── 1 ────────│◄──────────── read tokens ───│
     │                            │───────────── 1 ────────────►│
     │── write tokens = 0 ───────►│                             │
     │                            │◄───── write tokens = 0 ─────│
   allow                          │                           allow
```

Gateways A and B both read one token, write zero and allow: two requests
pass on one token, and across 60 gateways a busy key runs far past its
limit.

## Making each check atomic

- **An atomic increment.** INCR returns the new value, so every caller sees
  its own count, and a window counter needs nothing more. Set the expiry in
  the same transaction or script: as of December 2026, Redis's docs warn
  that a crash in between leaves a counter with no expiry.
- **A server-side script.** A token bucket must read, refill, take and write
  as one step. Redis runs a Lua script atomically, blocking every other
  command on that shard, so keep it to a few commands. Pass every key it
  touches as an argument, so a cluster can route it.
- **Compare-and-set.** Write only if the record's version hasn't changed
  since the read, or else retry. It suits stores without scripts but with
  compare-and-set, such as Memcached. On a hot key, retries multiply just
  when load peaks.

The script wins: one round trip, no retries. In outline:

```text
 check(key = rl:{k_7f3a}:plan, rate = 100, burst = 300, cost = 5)
   now        = TIME                     the store's clock
   tokens, at = HMGET key tokens at      a missing record: burst, now
   tokens     = min(burst, tokens + max(0, now - at) × rate)
   if tokens < cost:
     return refuse, retry_after = (cost - tokens) / rate
   HSET key tokens (tokens - cost) at now
   EXPIRE key max(10, time to refill to full + 1)
   return allow, remaining = tokens - cost
```

## Whose clock?

Refilling needs the time. If gateways send their own clock readings, one
running 2 seconds fast credits a key 2 seconds of tokens early, and the
others then find a timestamp in the future. Read the time inside the script
from the store's clock instead: Redis allows that because replicas get a
script's effects, not the script to re-run (the default from Redis 5, the
only mode from 7). Or keep the gateways' clocks synchronised and treat a
negative elapsed time as zero.

## Shards and hot keys

Redis Cluster spreads keys over shards by hash slot (topic 2, Data, page 4),
and adding a shard moves slots while it serves. As of December 2026, it
hashes only the part of a key's name in braces, if there is one. That hash
tag puts all of k_7f3a's counters on one shard, so one script can check its
plan and endpoint limits together. Limits on two shards, such as a key's and
an IP address's, are checked in parallel, in one round-trip time; if one
refuses, the tokens taken from the other go back.

The largest key, at 3,000 a second, uses 7.5% of its shard's 40,000 a
second. A company-wide counter, such as "all free keys together, at most
20,000 a second", would be a hot key: split it into sub-counters, each with
a share of the limit (topic 2), or count it locally (page 6).

## When a shard fails

Replicas copy writes asynchronously, so a failover can lose increments the
old primary had already acknowledged, as the Redis Cluster specification
says. That costs a few keys a few extra requests: fine for rate limits, not
for billing quotas. While a shard has no primary, its keys use the fallback
on page 7.

## What a staff-level interviewer adds

- **"An attack drives the store to 80% CPU."** Remember refusals: once a key
  is over, its gateway refuses it locally until its retry time, with no
  store call. The envoyproxy/ratelimit service, as of December 2026, can
  keep a similar local cache of over-limit keys.
- **"Why not a relational database?"** At 400,000 checks a second, durable
  writes buy nothing: a counter is worth a few seconds.
- **"How do you prove there's no race?"** Fire 1,000 requests at once at a
  limit of 100 a minute: the atomic version admits exactly 100, the
  read-then-write version usually more.

Sources: [Redis INCR and its rate limiter patterns](https://redis.io/docs/latest/commands/incr/),
[Redis scripting with Lua](https://redis.io/docs/latest/develop/programmability/eval-intro/),
[Memcached protocol](https://github.com/memcached/memcached/blob/master/doc/protocol.txt),
[Redis Cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/),
[envoyproxy/ratelimit](https://github.com/envoyproxy/ratelimit).
