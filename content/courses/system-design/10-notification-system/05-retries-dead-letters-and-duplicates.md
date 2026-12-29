# Deep dive: retries, dead letters and duplicates

Teams retry, queues redeliver and senders crash after a call. The intake
and dedupe keys (page 3) make a team's repeats harmless; on the sending
side, one claim per send does, and dead letters make failures seen.

## One claim per send

```text
 -- 1. claim: the only way into 'sending'
 UPDATE deliveries
    SET state = 'sending', attempt = attempt + 1, tries = tries + 1,
        lease_until = now() + interval '4 seconds'
  WHERE delivery_id = 'd42' AND state = 'pending'
    AND next_attempt_at <= now()
 -- 0 rows: reread. Lease passed: run 3, then claim again. Lease live:
 -- return the message with a 1 s delay. Not due: return it until due.
 -- Final: acknowledge and drop the message.

 -- 2. record the answer: sent, unknown, pending to retry, failed, dropped
 UPDATE deliveries SET state = :answer, ...
  WHERE delivery_id = 'd42' AND attempt = :mine
    AND state IN ('sending', 'unknown', 'pending')
 -- 0 rows: a newer attempt or a dead letter owns the row; log the answer.

 -- 3. lease passed: by the next claimer or the sweeper
 UPDATE deliveries
    SET state = CASE WHEN :resend THEN 'pending' ELSE 'unknown' END
  WHERE delivery_id = 'd42' AND state = 'sending'
    AND attempt = :n AND lease_until < now()
 -- 0 rows: someone else moved it first; reread.

 -- 4. redrive after a fix, by an operator: the same row, no new insert.
 -- month is the row's own, not today's, so the update reaches only the
 -- partition that holds it, even when the redrive comes a month later
 UPDATE deliveries
    SET state = 'pending', attempt = attempt + 1, tries = 0,
        next_attempt_at = now(), started_at = now(),
        template_version = :current
  WHERE month = '2026-12' AND delivery_id = 'd42' AND state = 'failed'
 -- 1 row: queue it through an outbox row in the same transaction. Its
 -- give-up clocks and backoff start again, and the sender checks it at
 -- send like any delivery. 0 rows: not failed (already pending, sending,
 -- sent): change nothing. attempt goes up, so an answer from before the
 -- dead letter gets 0 rows from statement 2.
```

A delivery changes state only through these four statements, plus the
sweeper's dead letter below. A queue's second copy of a message, or the
sweeper's requeue, finds the row claimed and changes nothing; a late
answer can still upgrade `unknown` to `sent`. The critical lane's queue
hides a received message for 5 seconds, just past the 4-second lease, so a
copy reappears only once the lease has passed.

```text
        sender 7            deliveries              SMS provider A
 1      claim d42 ────────► sending, attempt 1
 2      send the code ──────────────────────────────► accepted
 3      ✕ dies before writing the answer down
 4                          5 s later the queue shows d42 again
 5      sender 3: claim ──► 0 rows; lease over, so statement 3 runs
 6      sender 3: d42 is a sign-in code: pending, attempt 2 on provider B
```

In the sequence, a sender dies after the provider accepts; the next can't
tell whether the text went.

## Unknown outcomes

If the provider accepts an idempotency key, pass the delivery ID and
resend: as of December 2026, Resend's email API keeps a key for 24 hours.
APNs's `apns-id` only identifies a notification in its answers, and FCM's
send API documents no key. Otherwise the category decides: codes, alerts
and booking messages are resent; offers and price alerts are left as
unknown. A pushed resend carries the same collapse ID or tag. A 1.5-second
timeout against a provider p99 of 1.0 second leaves under 1% of healthy
calls unknown: at most about 6,000 resent codes a day, $180 of texts.

## Which errors to retry

- **Later:** timeouts (offers and price alerts: unknown, above), connection
  errors, 429, 500 and 503, honouring Retry-After. As of December 2026, FCM
  asks a project over its quota to wait at least a minute, and Apple says
  5xx answers may be retried after 15 minutes: too slow for a code, which
  moves to SMS (page 7).
- **The target is gone:** APNs's 410, FCM's UNREGISTERED, a hard bounce, a
  STOP. Clean up the target; a critical message with no target left tries
  its next channel (page 6). Apple's BadDeviceToken can also mean a token
  for the other environment (sandbox or production), so a spike of it
  alerts rather than deletes.
- **Our own bug:** a payload too large, a template that won't render.
  Retrying can't help: dead-letter it and alert the template owner.
- **Our credentials:** APNs's InvalidProviderToken, or FCM's
  SENDER_ID_MISMATCH on every token, a sign of another project's
  credentials. The channel fails: open its breaker (topic 4, Consistency
  and reliability) and page.

```text
 lane       first retry   backoff, full jitter   gives up after
 critical   0.5 s         x2, capped at 4 s      60 s
 standard   30 s          x2, capped at 15 min   6 h
 bulk       2 min         x2, capped at 1 h      its expiry, at most 24 h
```

While a breaker is open, deliveries wait without spending attempts, but not
past these limits.

## Dead letters and the sweeper

A dead letter keeps the delivery's key, its reason, attempts and last error
for 14 days. Any critical one pages; others alert when a template's dead
letters pass 0.1% of its sends in 15 minutes. A redrive after a fix is
statement 4 above.

Every 15 seconds a sweeper scans each shard's deliveries: it queues again
a critical delivery not final 30 seconds after its `started_at`, and
dead-letters one still pending at 70. Other lanes get the same check
against their own limits, and a heartbeat alert fires if the sweeper stops.

```text
 constraint 2: every code and alert has an outcome within 2 minutes
 healthy             dead letter at 70 s, found by a 15 s scan       85 s
 queue drops it      the scan works from the database: as above      85 s
 shard fails over    + up to 30 s with no writes                    115 s
 region lost         outside the constraint (page 2)
```

## What a staff-level interviewer adds

- **"Why not exactly-once?"** No provider joins your transaction, so
  at-least-once with keys is the most a sender can do (topic 3, Caching and
  queues).
- **"A region fails with work queued."** The standby's copy lags by
  seconds: recent notifications may be lost, or sent twice if their record
  was lost. Teams replay from their outboxes, and keys stop repeats of what
  survived; page 2 sets this outside every constraint.
- **"Ninety days of records costs too much."** Keep a week in the database
  and the rest as compressed files in object storage.

Sources: [Handling notification responses from APNs](https://developer.apple.com/documentation/usernotifications/handling-notification-responses-from-apns),
[Sending notification requests to APNs](https://developer.apple.com/documentation/usernotifications/sending-notification-requests-to-apns),
[FCM error codes](https://firebase.google.com/docs/reference/fcm/rest/v1/ErrorCode),
[FCM message fields](https://firebase.google.com/docs/reference/fcm/rest/v1/projects.messages),
[Resend, idempotency keys](https://resend.com/docs/dashboard/emails/idempotency-keys).
