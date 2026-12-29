# Idempotency keys and the outbox

An operation is idempotent when doing it twice has the same effect as
doing it once, though the responses may differ. In HTTP, RFC 9110 makes
PUT, DELETE and safe methods such as GET idempotent, but not POST. Some
operations are idempotent by nature: "set the delivery address to X",
"mark order 81 shipped". Others aren't: "add 10 to the balance", "send the
receipt". At-least-once delivery and retries both repeat requests, so
every operation not idempotent by nature needs a way to recognise a
repeat.

## Idempotency keys

The client creates a unique key for each logical operation, such as a
random UUID made when the user presses Pay, and sends the same key with
every retry. The server keeps the keys in a table:

```text
idempotency_keys
  account_id    bigint     the key is unique per account
  key           text
  request_hash  bytes      a fingerprint of the request body
  status        text       in_progress or done
  response      json       saved when done
  created_at    timestamp  rows past the retention window are deleted
```

1. Insert the key as in_progress. The unique constraint makes the insert
   the check, so two concurrent copies can't both pass it.
2. If the key already exists: with a different request hash, refuse the
   request; still in progress, ask the client to retry shortly; done,
   return the saved response without doing the work again. An IETF draft
   for an `Idempotency-Key` header (revision 09, November 2026) suggests
   422 for the first case and 409 for the second.
3. Do the work in the same database transaction as the key row where
   possible, so a crash undoes both, then save the response and mark it
   done.

Keep keys longer than any client keeps retrying. Stripe, for example,
removes keys once they are at least 24 hours old, and refuses a reused key
whose parameters differ (its v1 API, as of December 2026). Work in another
system, such as a card charge, is safe only if you pass on a key that
system honours, or can ask it what already happened before retrying.

Consumers do the same with the message's ID or a business key: record each
processed ID in the same transaction as the effect, and skip a message
whose ID is already there. Some call this an inbox.

## The outbox pattern

A service that saves an order and then publishes an OrderPlaced event
makes a dual write: two systems, no shared transaction. A crash between
the two leaves an order no one hears about; publishing first can announce
an order that never commits. The outbox turns it into one write:

```text
 ┌─────────────── one database transaction ───────────────┐
 │ insert order 81           insert outbox row, event e9  │
 └────────────────────────────┬───────────────────────────┘
                              ▼
        relay: read unsent rows, publish e9, mark it sent
                              │
                              ▼
                           broker ──► consumers (skip e9 if seen)
```

The diagram shows the order and its event committed together; a relay then
publishes each unsent row and marks it sent. The relay can crash between
publishing and marking, and publish again, so delivery is at-least-once
and consumers skip event IDs they have seen.

Two ways to run the relay:

- **Poll the table:** simple, at the cost of queries and up to one poll
  interval of delay. Mark rows individually rather than remembering the
  highest ID sent: a transaction that took a lower ID can commit after a
  higher one, and would be skipped.
- **Change data capture:** read the database's own change log, as Debezium
  does for several databases. Lower delay and no polling, but one more
  system to run, and it too can repeat events after a crash.

Publish one order's events in commit order, keyed by the order ID, so
consumers see them in sequence. The alternatives: a distributed
transaction across database and broker, if both support one (many brokers
don't) and coupling their availability is acceptable; or event sourcing,
which makes the log the source of truth, for when the history itself is
needed (audit, replay), at the cost of deriving every read view from
events. Topic 10, Notification system, and topic 16, Payment system with a
ledger, apply these patterns.

Sources: [Idempotent methods, RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html#name-idempotent-methods),
[Idempotency-Key header draft](https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/),
[Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests),
[Amazon Builders' Library, Making retries safe with idempotent APIs](https://builder.aws.com/content/3Ev0BENTyBr0XxzRk5FDZzgNYos/making-retries-safe-with-idempotent-apis),
[AWS transactional outbox pattern](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html),
[Debezium FAQ](https://debezium.io/documentation/faq/).
