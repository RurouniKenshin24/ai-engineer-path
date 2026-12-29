# The API and the data model

## Sending

```text
 POST /v1/notifications
 Idempotency-Key: flights-cancel-2231-c81
 {
   "customer_id": 81,
   "category":    "travel_alert",
   "template":    "flight_cancelled",
   "values":      {"flight": "2231", "date": "2026-12-28",
                   "rebook_url": "https://example.com/r/7Hq2"},
   "dedupe_key":  "flight-cancelled:2231:2026-12-28",
   "expires_at":  "2026-12-28T20:00:00Z"
 }

 202 Accepted
 {"notification_id": "n-5f2c81", "status": "accepted"}
```

- **The idempotency key** belongs to the request: the calling team sends
  the same key with every retry, and gets the first answer back. Topic 3,
  Caching and queues, covers a reused key with a different body.
- **The dedupe key** names the event, not the request. Two teams that both
  report flight 2231's cancellation send the same key, and the customer
  gets one notification. Only teams know what counts as the same event, so
  the key is theirs to choose, or to leave out. A changed event gets a new
  key, such as `flight-delayed:2231:2026-12-28:v2`.
- **The category** decides almost everything else: the lane, which
  preferences apply, quiet hours and caps (page 6). Each team may use only
  the categories it owns.
- **The expiry** drops a notification that is no longer worth sending,
  recorded as expired: a price alert after the price has changed, or a
  stale code.

A campaign sends batches of up to 1,000 items to `POST
/v1/notifications:batch`, each item with its own key, the campaign's ID
joined to the customer's. `GET /v1/notifications/{id}` returns the status
of each delivery, and support searches by customer. The app and the
unsubscribe page read and change preferences through
`/v1/customers/{id}/preferences`. Providers call `POST /hooks/{provider}`
with receipts, bounces, complaints and STOP replies; each call is checked
against the provider's signature.

## The records

```text
 notifications             sharded by customer_id, split by month
   notification_id   customer_id   category   template   values
   dedupe_key        expires_at    status     created_at

 intake_keys               kept 7 days
   customer_id   team   idempotency_key   body_hash   notification_id
   unique (customer_id, team, idempotency_key)

 dedupe_keys               kept 7 days
   customer_id   dedupe_key   notification_id   created_at
   unique (customer_id, dedupe_key)

 deliveries                split by their notification's month
   delivery_id   notification_id   month   channel   target   lane
   state (pending, sending, sent, unknown, failed, dropped; only a
          redrive takes a row out of failed, page 5)
   attempt   tries   started_at   lease_until   next_attempt_at
   (started_at: set at insert, copied by a replan, reset by a redrive)
   template_version   provider   provider_msg_id   last_error
   unique (month, notification_id, channel, target): one delivery per
   channel and device or address; the split's column is in the key

 devices         customer_id   device_id   platform   token   last_seen
 suppressions    channel   address_hmac   reason (bounce, complaint, STOP)
```

The 16 shards, split by customer ID, each commit once either of two
replicas in other zones has it. In one transaction on the customer's shard,
the API inserts the intake key, the dedupe key, the notification and an
outbox row (topic 3): a crash rolls back all four, and a repeat of either
key finds its row and gets the first answer, so two teams racing can't both
pass. Both keys are kept 7 days, longer than teams replay events (assumed 3
days at most). Their tables aren't split by month, because PostgreSQL
enforces a unique constraint on a partitioned table only when it includes
every partition key column; a daily job deletes old keys. Old months of
notifications and deliveries are dropped whole.

A delivery's state becomes `sent`, "handed to a provider", once a provider
accepts it, which doesn't mean it arrived. As of December 2026, APNs may
store a notification for an offline device for up to 30 days, and Apple
says it "uses best efforts to honor the expiry date without any guarantee";
FCM keeps a message for its time to live, 4 weeks unless set. So every push
carries an expiry: a code's own, and an offer's or price alert's at the
next 21:00 in the customer's time zone (page 6).

Suppressions hold a keyed hash (HMAC) of each address, so an address stays
blocked after its customer's account is erased; an unkeyed hash of a phone
number could be reversed by trying every number.

## Templates

```text
 template           channel  locale  version  body
 flight_cancelled   sms      en      7        "Flight {flight} on {date}
                                               is cancelled. Rebook:
                                               {rebook_url}"
```

A template has one version per channel and locale, and a published version
never changes. Locales fall back: French in Canada to French to English.
The planner pins the current version on each delivery; the sender renders
at send time from the version and the values. A message held overnight is
still sent exactly as approved, queued messages stay small, and support can
rebuild what was sent without storing every rendered body. Storing the
rendered text instead wins when auditors must see the exact bytes sent.

Templates use a language without code, in the style of Mustache. Values are
escaped for HTML in emails. Publishing checks each channel's limits: a push
body must fit the payload limit, and an SMS template is flagged if it would
need a second segment (page 4).

Sources: [PostgreSQL, table partitioning](https://www.postgresql.org/docs/current/ddl-partitioning.html),
[Sending notification requests to APNs](https://developer.apple.com/documentation/usernotifications/sending-notification-requests-to-apns),
[FCM message fields](https://firebase.google.com/docs/reference/fcm/rest/v1/projects.messages).
