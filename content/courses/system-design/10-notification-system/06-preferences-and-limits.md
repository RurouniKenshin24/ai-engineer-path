# Deep dive: preferences, consent and per-customer limits

## Rules per category

```text
 category      lane      the customer can          quiet hours  cap
 security      critical  pick push or SMS          no           safety
 travel_alert  critical  pick channels, at least 1 no           safety
 booking       standard  add push; email always    no           safety
 price_alert   bulk      opt in, per channel       yes          2 a day,
 offers        bulk      opt in, needs consent     yes          shared
```

The platform owns this table. An offer or price alert goes by the first
channel the customer allows, and at most 2 of them together go in any 24
hours.

## The records

```text
 preferences       customer_id (key), version, settings, as one document:
                   {"offers": {"email": "on", "push": "off"}, ...}

 consent_events    append-only, never changed
   customer_id   purpose (offers, price_alert)   channel
   action (grant, withdraw)   source (settings, sign-up, unsubscribe
   link, STOP reply)   wording_version   at

 offer_log         customer_id (key), version,
                   send times in the last 24 hours and a minute, at most 2
```

Consent events record when, where and in what words each switch was set,
and outlive it. As of December 2026, the EU's ePrivacy Directive (article
13) allows email and text marketing only with prior consent, except to
existing customers about the sender's own similar products, who must be
offered a free, easy way to object when their details are collected and in
every message. The US CAN-SPAM Act gives opt-outs from commercial email 10
business days; the directive sets no deadline, so the one-minute target is
a product choice. An unsubscribe link or a STOP reply writes the preference
and its consent event in one transaction.

## Checked again at send

The planner reads preferences to choose channels; the sender checks them,
quiet hours and the cap again before every attempt, since a critical
delivery can be retried for a minute and an offer can wait an hour.
Preferences live on the customer's shard, beside the deliveries. Both read
a cache that refreshes an entry once it is 30 seconds old, from a replica,
or from the primary when both replicas are down or over 5 seconds behind.
So an opt-out is missed for 35 seconds at most, inside the minute,
whatever invalidation messages do. No send falls back to an older copy:
without the primary, nothing on the shard can be claimed (table below).

A delivery whose channel was turned off is replanned in one transaction:

```text
 BEGIN;   -- d51: an alert's push to one of two phones; push is now off
 UPDATE deliveries SET state = 'dropped', last_error = 'channel off'
  WHERE delivery_id = 'd51' AND attempt = :mine
    AND state IN ('sending', 'unknown', 'pending');  -- statement 2, page 5
 -- 0 rows: a newer attempt owns d51: roll back and leave it to that one.
 INSERT INTO deliveries (month, notification_id, channel, target,
                         started_at, ...)  -- d51's clock keeps running
 VALUES ('2026-12', 'n-5f2c81', 'sms', :number, :d51_started_at, ...)
 ON CONFLICT (month, notification_id, channel, target) DO NOTHING;
 -- 1 row: add its outbox row. 0 rows: that channel already has its row.
 COMMIT;
 -- No channel left: insert nothing; the drop is the outcome.
 -- A customer's last dead token (page 5), or a push outage (page 7),
 -- moves channel with the same insert.
```

The other phone's replan then adds nothing, and a storm alert already
emailed gets no second email.

## Quiet hours

For push, the time zone is the device's last report, which follows
travellers abroad; for email and SMS, the profile's. A delivery that meets
quiet hours, at planning or at send, gets its next attempt set to a random
moment between 08:00 and 09:00 local time, so a held campaign doesn't land
in one burst. The moment is worked out from the time zone database when the
delivery is held, so overnight clock changes are handled. When due, it is
checked again like any other. An offer's or price alert's push expires at
21:00 (page 3), so an offline phone doesn't light up at midnight.

## Caps

The cap, 2 in 24 hours, is tiny and exact, so it keeps a sliding-window log
of send times (topic 4, Consistency and reliability). The sender takes a
slot just before the provider call, with a versioned write:

```text
 UPDATE offer_log SET sends = :kept_plus_now, version = version + 1
  WHERE customer_id = 81 AND version = 6
 -- 1 row: call the provider. 0 rows: another sender wrote first: reread,
 -- and drop the offer as capped if 2 sends remain in the window.
```

Counting planning times would fail: two offers planned at 10:00 can go at
11:00 after a backlog, letting a third through at 10:30 the next day. A
slot counts for 24 hours and a minute, covering the call. A provider's
refusal gives it back; an unknown outcome keeps it. If other services share
the count, a shared store with an atomic script (topic 6, Rate limiter as a
service) fits better.

A safety cap, 10 travel alerts an hour per customer counted by an atomic
increment at the API, stops a looping service and pages its team.

```text
 constraint 4: opt-outs within a minute; quiet hours; 2 offers a day
 normal, storm hour  checked at send: an opt-out is missed 35 s at most
 cache down          a replica is read: senders add about 200 reads a
                     second a shard (3,100 / 16)
 replicas down/slow  the primary is read: still 35 s at most
 shard fails over    no claims, so no sends; the sweeper pages while it
                     can't reach the shard, then writes the dead letters
                     there once it is back, within 115 s (page 5)
 region lost         outside the constraint (page 2)
```

## What a staff-level interviewer adds

- **"Marketing wants to skip the cap for a big sale."** A reviewed, logged
  rule change with an end date; never a flag on the request.
- **"Prove consent in an audit."** Show the consent events and the wording
  each saw; an erased account's suppressions stay, as HMACs.
- **"Two regions for EU data."** Home each customer, with their caps and
  preferences, in one region.

Sources: [ePrivacy Directive 2002/58/EC](https://eur-lex.europa.eu/eli/dir/2002/58/oj/eng),
[CAN-SPAM Act, 15 U.S.C. 7704](https://www.govinfo.gov/content/pkg/USCODE-2023-title15/html/USCODE-2023-title15-chap103-sec7704.htm),
[IANA time zone database](https://www.iana.org/time-zones).
