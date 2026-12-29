# Requirements and estimates

## Functional requirements

- Accept a notification for one customer, or a batch for a campaign,
  naming a category (the kind of message), a template and its values,
  with an idempotency key. Answer at once with an ID; send later.
- Choose channels and devices from preferences, consent and the category's
  rules; apply quiet hours and caps.
- Render each message per channel and language from versioned templates.
- Send by push (APNs for Apple devices, FCM for Android), email and SMS,
  with two email providers and two SMS providers.
- Record every delivery's status, from provider answers, receipts, bounces
  and replies, for support to search.
- Take preference changes from the app, unsubscribe links and STOP replies.

## Non-functional requirements

- **Latency:** codes and alerts reach a provider within 10 seconds at the
  99th percentile, counted over each hour's codes and alerts. Booking
  messages within a minute; campaigns within their 2 hours.
- **Availability:** the notify API accepts 99.95% of valid requests in each
  30 days, counted by requests. It and the p99 rest on three zones and on
  shards failing over one at a time within 30 seconds, so a storm-hour zone
  loss misses the p99 (page 4); a region loss is excluded.
- **Durability:** an accepted notification survives the loss of any one
  server or zone.

Relaxations:

- **Duplicates (constraint 3):** a provider call whose answer is never
  recorded, after a timeout, a sender's crash or a shard failover, may have
  sent the message or not; nothing here can tell. Codes, alerts and
  booking messages are sent again, since a second costs at most 3 cents and
  a missing code locks a traveller out; offers and price alerts are not
  (page 5).
- **Quiet hours (constraint 4):** offers and price alerts are never handed
  to a provider between 21:00 and 08:00, and their pushes expire at 21:00;
  Apple's expiry is best effort, and a mail server may hold an email (page
  3).
- **Regions (all six constraints):** one region across three zones, with a
  standby region copying data seconds behind. Losing the region costs about
  15 minutes (assumed) and the last seconds' writes: notifications,
  opt-outs and cap slots may be lost, and sends whose answers were lost may
  repeat. Teams replay from their outboxes, and keys stop repeats of what
  survived. A lost STOP returns once its provider refuses a text (page 7),
  and texts may go until then; a lost app change or unsubscribe click must
  be made again.

```text
 where each constraint from page 1 is checked
 constraint        storm hour   shard failover  push outage  region lost
 1 codes in 10 s   page 4       page 4          page 7       relaxed
 2 outcome, 2 min  page 5       page 5          page 5       relaxed
 3 no duplicates   page 5 *     page 3 *        page 5 *     relaxed
 4 preferences     page 6       page 6          page 6       relaxed
 5 one provider    page 7       page 7          page 7       relaxed
 6 90 days         estimates    page 3          unaffected   relaxed
 * except unknown outcomes, relaxed above
```

## Scope cuts

- **The in-app inbox,** built from the same records.
- **Choosing a campaign's audience:** marketing hands over customer IDs.
- **Tracking opens and clicks:** the analytics pipeline's job.
- **Making and checking codes:** the identity service's job.

## Estimates

```text
ordinary day     20 M push + 8 M email + 0.9 M SMS     = 28.9 M sends
average          28,900,000 / 86,400 s                 = about 335 a second
busiest hour     335 x 3                               = about 1,000 a second
campaign         10,000,000 / 7,200 s                  = about 1,400 a second
disruption       70,000 pushes + 30,000 texts
                 + 100,000 emails = 200,000 / 300 s    = about 670 a second
all at once      1,000 + 1,400 + 670                   = about 3,100 a second
texts, then      900,000 / 86,400 x 3 = 31, + 100      = about 130 a second
sign-in codes    600,000 / 86,400 x 3                  = about 21 a second
database writes  3,100 x 3 + 1,400 offers' cap slots   = about 10,700 a second
push, peak       694 + 833 + 233 = 1,760 a second      = 106,000 a minute
storage          39 M deliveries a campaign day x 1 KB = 39 GB a day
                 x 90 days = 3.5 TB; x 3 copies        = 10.5 TB
keys             2 x 30 M a day x 7 days x 100 B       = at most 42 GB
caches           30 M x 200 B prefs + 20 M x 250 B tokens = 6 + 5 GB
texts' cost      900,000 x 3 cents = $27,000 a day     = about $10 M a year
```

What the numbers decide:

- **3,100 sends a second** is modest for queues and databases. The hard
  part is isolation: the disruption's 670 a second and the 21 codes must
  never queue behind 1,400 campaign sends (page 4).
- **The database:** three writes per delivery (create, claim, record), and
  one per offer for the cap, spread over 16 shards by customer ID (topic 2,
  Data): about 670 a second each.
- **Shared limits:** all 20 teams share each provider account, so size it
  for the peak. As of December 2026, FCM's default quota is 600,000
  messages a minute per project, so all pushes use under a fifth of it.
  Apple publishes no account-wide rate for APNs, only a 429 for too many
  requests to one device. SMS and email accounts are sized on page 7.
- **Storage and memory:** at an assumed 1 KB per record and 100 bytes per
  key, 90 days fit in 3.5 TB, the caches in memory.
- **Cost:** mostly texts, which shapes failover (page 7).

Sources: [FCM throttling and quotas](https://firebase.google.com/docs/cloud-messaging/throttling-and-quotas),
[Handling notification responses from APNs](https://developer.apple.com/documentation/usernotifications/handling-notification-responses-from-apns).
