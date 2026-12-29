# Ordering, receipts and offline delivery

## One sequence per conversation

Clocks drift, and a timestamp can't show that something is missing. So each
conversation numbers its messages 1, 2, 3, with no gaps: a device holding
4401 that receives 4403 knows 4402 exists. A send is one transaction on the
conversation's shard:

```text
SELECT last_cmid FROM senders                                 -- 2092
 WHERE conversation_id = :c AND sender_device = :dev FOR UPDATE;
   -- 2093 is next. 2092 or lower: a repeat, so return its seq from
   -- sends. Above 2093: refuse, naming 2093. No row: 1 is next.
UPDATE conversations SET last_seq = last_seq + 1
 WHERE conversation_id = :c RETURNING last_seq;               -- 4402
INSERT INTO senders (conversation_id, sender_device, last_cmid)
     VALUES (:c, :dev, 2093)
ON CONFLICT (conversation_id, sender_device)
  DO UPDATE SET last_cmid = 2093;
INSERT INTO sends (conversation_id, sender_device, cmid, seq)
     VALUES (:c, :dev, 2093, 4402);
INSERT INTO messages (conversation_id, seq, sender_device, cmid, bodies)
     VALUES (:c, 4402, :dev, 2093, :bodies);
COMMIT;               -- once a replica in another zone has it (page 4)
```

The row locks queue one conversation's sends, a few a second even in a busy
group. At an assumed 5,000 transactions a second per shard, the busy hour's
104,000 need 21 shards and New Year's 347,000 need 70: run 128, hashing
conversations onto them (topic 2, Data). A refused app resends from the
number named.

The table weighs other ways to number messages:

```text
alternative               gains                  costs
a counter in another      faster                 a crash before the write
store, as Redis's INCR                           burns a number: a gap
                                                 that never fills
an in-memory sequencer    lower latency          ownership must move
per conversation, under                          safely on failure
a lease with fencing
time-ordered IDs, as      no coordination;       a device can't tell that
Snowflake's (Discord      order close to send    a message is missing
keyed by channel and      time
Snowflake ID in 2017)
```

## Offline delivery

```text
 1  phone A ──► chat svc     send; committed as 4402; A shows "sent"
 2  fan-out ──► inbox        an entry for B's phone, which is offline
 3  fan-out ──► registry     no session for B's phone
 4  fan-out ──► push svc     queue a wake-up for B's phone, unless one
                             is pending or the last went under an hour
                             ago (page 4)
 5  push svc ──► APNs or FCM ──► B's phone: the newest message,
                             encrypted, and a count; it shows them
 6  phone B ──► gateway      opened, connects and sends sync
 7  gateway ──► phone B      every inbox entry, by conversation and seq
 8  phone B ──► gateway      ack c through 4402, never past a gap:
                             an ack deletes by range
 9  chat svc                 delete B's entries in c up to 4402;
                             delivered_seq = 4402; tell A's devices
```

The sequence follows a message to an offline phone, through to the ack that
deletes its copy. A phone in the background can't count on its connection,
and silent pushes are no substitute. As of December 2026, Apple treats them
as low priority, "two or three per hour" at most; Android's Doze guidance
says background messages "may be delayed or throttled" and points chat apps
to FCM's RemoteNotification type, for messages that show a notification. An
app can decrypt a notification before it shows: on iOS in an app extension,
and on Android, in early access, when the push sets `mutable_content`. So
the push is a visible notification carrying the message's ciphertext, within
APNs' and FCM's 4 KB cap; the provider sees only ciphertext. A longer
message's push says only "new message".

Only the message is guaranteed: it waits in the inbox for 21 days and
arrives when the app next connects. Notifications are best effort. As of
December 2026, APNs "stores only one notification per bundle ID" for an
offline device, for 30 days at most, and says some are not delivered; FCM
discards a message when its time to live ends, four weeks at most, and at
once for an Android device offline over a month.

Delivery is at-least-once: an entry comes again after every reconnect until
its ack lands. Devices drop repeats by conversation and sequence number, or,
for a message resent after a region takeover (page 4), by conversation,
sender device and cmid, so each message shows once. A device that sees a gap
waits a moment for a copy in flight, then fetches it. Entries expire after
21 days; a device back after longer is told some may be lost.

## Receipts as watermarks

An ack moves a watermark, never a single message:

```text
UPDATE receipts SET delivered_seq = GREATEST(delivered_seq, :s)
 WHERE conversation_id = :c AND user_id = :u;
```

Because it only moves up, repeated and late acks change nothing, and opening
a chat with 30 unread messages sends one "read through 4402". Receipts share
the conversation's shard, which page 2's 962,000 a second would swamp. So
big groups record only reads (page 7), and the chat service merges acks for
half a second and writes each shard's batch in one transaction: at most
267,000 delivered updates a second, and as many reads. It confirms an ack
once its batch commits, and a device resends any left unconfirmed.

## Failures

- **Crash after the commit, before "sent" reaches the phone:** the retry
  is a repeat, answered with 4402 from `sends`.
- **Crash before fan-out:** the row keeps `fanned_out = false`, and a
  sweeper re-drives rows older than a few seconds, as with an outbox
  (topic 3, Caching and queues). Inbox writes are keyed by device,
  conversation and sequence number, so a rerun overwrites, never doubles.

**Follow-ups:**

- *Edit or delete for everyone?* A new sequenced event naming the
  original; a modified app or a screenshot still keeps it.
- *Operating it?* Alert on the oldest inbox entry of a connected device
  and on gap fetches.

Sources: [Sending notification requests to APNs](https://developer.apple.com/documentation/usernotifications/sending-notification-requests-to-apns),
[FCM message types](https://firebase.google.com/docs/cloud-messaging/customize-messages/set-message-type),
[Android Doze and App Standby](https://developer.android.com/training/monitoring-device-state/doze-standby),
[Apple, pushing background updates](https://developer.apple.com/documentation/usernotifications/pushing-background-updates-to-your-app),
[Apple, modifying content in newly delivered notifications](https://developer.apple.com/documentation/usernotifications/modifying-content-in-newly-delivered-notifications),
[FCM message lifespan](https://firebase.google.com/docs/cloud-messaging/customize-messages/setting-message-lifespan),
[FCM v2 API](https://firebase.google.com/docs/cloud-messaging/send/v2-api),
[Discord, How Discord stores billions of messages](https://discord.com/blog/how-discord-stores-billions-of-messages).
