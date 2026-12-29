# High-level design

```text
 product teams            campaign service (paced batches)
       │                         │
       ▼                         ▼
 ┌─────────────────────────────────────┐    ┌──────────────────────────────┐
 │ notify API: team quotas,            │───►│ notifications DB:            │
 │ idempotency and dedupe keys         │    │ notifications, deliveries,   │
 └──────┬──────────────────────────────┘    │ outbox, preferences, consent │
        │                                   └───────────┬──────────────────┘
        │ codes and alerts:                             │ relay
        │ planned at once                               ▼
        │                                  event log, keyed by customer
        │                                               │
        │     preferences, consent, devices,            ▼
        │     suppressions ──────────────►  planner: quiet hours, caps,
        │                                   channels, template version
        │                                    │            │          │
        ▼                                    ▼            ▼          ▼
  critical lane                        standard lane  bulk lane  due later
        │                                    │            │
        └────────────────────┬───────────────┴────────────┘
                             ▼
      senders: claim, check, render, route, call, record ──► dead letters
                             │
          ┌──────────────────┼──────────────────────┐
          ▼                  ▼                      ▼
      APNs, FCM       email A, email B         SMS A, SMS B
          │                  │                      │
          └──────────────────┴──────────────────────┴──► webhook receiver:
                    receipts, bounces, complaints, STOP replies
```

The diagram shows requests entering through the notify API. Codes and
alerts go straight to the critical lane; the rest pass through an event log
to the planner, which sorts deliveries into the standard and bulk lanes or
holds them. Senders serve every lane and record each outcome; receipts and
replies return through a webhook receiver.

## A notification's path

1. The notify API authenticates the team and checks its quota (topic 6,
   Rate limiter as a service), then inserts the keys, the notification and
   an outbox row in one transaction (page 3).
2. Codes and alerts are planned in the same transaction: channel and
   devices from the customer's preferences, one delivery row each. After
   the commit the API queues each delivery on the critical lane. If that
   fails, or the API dies first, the relay checks every half second for
   critical deliveries pending over 2 seconds and queues them.
3. Everything else goes from the outbox to an event log keyed by customer,
   such as Kafka or Pulsar, so one customer's notifications reach one
   planner in order. The planner applies quiet hours, preferences and caps
   (page 6), picks channels and devices, pins the template version, writes
   the delivery rows and queues them. A held delivery stays pending until
   its due time, when a scheduler queues it.
4. Senders claim a delivery, check expiry, preferences, quiet hours and the
   cap again, render it, ask a router which provider to use, call it and
   record the result (pages 5 to 7).
5. Webhooks bring receipts, bounces, complaints and STOP replies, which
   update deliveries, suppressions and preferences.

## Lanes

Each lane has its own queues, one per channel, and senders sized for its
peak, so a campaign's backlog never delays a code. Lanes are work queues,
such as SQS or RabbitMQ, with per-message acknowledgements and dead-letter
queues. They need no order: as of December 2026, Apple says APNs may
reorder notifications to one device. One queue per channel, the common
first sketch, lets a campaign delay a code. Priorities inside one queue
cost less and win while volumes are close; separate pools win when
campaigns dwarf the codes.

```text
 constraint 1: a code or alert reaches a provider within 10 s (p99, hourly)
 healthy             commit 0.05 + queue 0.05 + claim 0.02
                     + provider call, assumed p99 1.0         about 1.1 s
 provider A hangs    + timeout 1.5, then provider B 1.0       about 2.6 s
 API dies at commit  relay finds it within 2.5 s, then 1.1    about 3.6 s
 sender dies         the message reappears after 5 s, + 1.1   about 6.1 s
 shard fails over    no writes for up to 30 s                 late
 storm hour          21/s x 3,600 codes + 200,000 storm deliveries = 275,600
 one shard of 16     30 s x (670 + 21) / 16 = about 1,300     0.5% late
 a zone lost         30 s x (670 + 21) / 3 = about 6,900      2.5% late
 region lost         outside the target (page 2)
```

A whole database stalled for 30 seconds in the storm would make 7.5% of
that hour's codes and alerts late; one shard of 16 makes 0.5%, so the
hourly p99 holds. Losing a zone fails over a third: 2.5%, outside the
target (page 2).

## Channels

- **Push:** one delivery per active device; a success from APNs or FCM
  means accepted, not seen (page 3). A token answered with APNs's 410
  Unregistered or FCM's UNREGISTERED is deleted. As of December 2026, FCM
  treats an Android registration unused for 270 days as expired, both
  services cap payloads at 4,096 bytes, and APNs stores only one
  notification per app for an offline device (topic 7, Chat app like
  WhatsApp, page 6). A trip's alerts share an APNs collapse ID and an FCM
  tag, so the last to arrive replaces the one before on screen.
- **Email:** the sending domain passes SPF, DKIM and DMARC at both
  providers; as of December 2026, Yahoo, for one, requires all three of
  bulk senders. Gmail (over 5,000 messages a day to Gmail addresses) and
  Yahoo both require one-click unsubscribe on marketing, honoured within 2
  days; RFC 8058 defines the header. A hard bounce, arriving later,
  suppresses the address.
- **SMS:** one segment holds 160 characters of the GSM 7-bit alphabet, but
  one character outside it, such as an emoji, switches the whole text to
  UCS-2, at 70; longer texts carry 153 or 67 a segment. Twilio, for one,
  bills per segment (as of December 2026).

Sources: [Sending notification requests to APNs](https://developer.apple.com/documentation/usernotifications/sending-notification-requests-to-apns),
[Handling notification responses from APNs](https://developer.apple.com/documentation/usernotifications/handling-notification-responses-from-apns),
[FCM, manage registration tokens](https://firebase.google.com/docs/cloud-messaging/manage-tokens),
[FCM message types](https://firebase.google.com/docs/cloud-messaging/customize-messages/set-message-type),
[FCM message fields](https://firebase.google.com/docs/reference/fcm/rest/v1/projects.messages),
[Gmail's bulk sender requirements](https://blog.google/products-and-platforms/products/gmail/gmail-security-authentication-spam-protection/),
[Yahoo sender best practices](https://senders.yahooinc.com/best-practices/),
[RFC 8058, one-click unsubscribe](https://www.rfc-editor.org/rfc/rfc8058.html),
[Twilio, SMS character limit](https://www.twilio.com/docs/glossary/what-sms-character-limit).
