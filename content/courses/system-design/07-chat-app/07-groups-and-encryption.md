# Group fan-out and encryption

## Where end-to-end encryption changes the design

Pages 3 and 4 showed four changes: keys published before any message, a copy
per device, history sent by the phone, and files the store can't share
between senders. Three more follow, from WhatsApp's encryption overview and
Signal's specifications as of December 2026.

- **Groups send one copy.** A member first sends a sender key to every
  member device over their pairwise sessions; after that, each message is
  one ciphertext the server fans out. When a member leaves, everyone
  starts over with new sender keys. In a 1,000-member group, if all the
  others send again, that is 999 x 998 x 1.4, about 1.4 million pairwise
  messages.
- **The server can't help with content:** no server-side search, and no
  scanning for spam. Abuse controls rest on rate limits, metadata, and
  reports in which the reporter's app sends what it reports.
- **In this design, metadata stays visible:** who talks to whom and when,
  group membership, addresses. Signal's sealed sender, described in 2018,
  hides the sender from the service on delivery.

## Group fan-out

Big groups, over 50 members, send 3% of messages but cause 72% of device
copies (page 2). One message to a 1,000-member group means 999 x 1.4,
about 1,400 inbox writes, for one 300-byte ciphertext. So the design
splits by size:

- **One-to-one chats and groups up to 50 members** fan out on write: an
  inbox entry for each device, so a reconnect reads one partition.
- **Big groups** store each message once: its `messages` row is the group's
  log, kept 21 days (page 2), with no inbox entries. Gateways subscribe to
  the big groups of their connected users; the chat service publishes each
  message once, and each subscribed gateway delivers it to its own
  connections. Slack described a similar shape in 2023. Offline members
  catch up on reconnect:

```text
sync frame    {"groups": {"c:51e0": 8812, "c:7a10": 431}}
server, per group whose last_seq is past the cursor:
              SELECT m.seq, m.sender_device, m.cmid, m.bodies
                FROM messages m JOIN members p
                  ON p.conversation_id = m.conversation_id
               WHERE m.conversation_id = :g AND p.user_id = :u
                 AND m.seq > GREATEST(:cursor, p.joined_seq)
               ORDER BY m.seq LIMIT 500;         -- the app pages on
```

In the block, the app sends a cursor per big group and gets what follows,
a page at a time: members only, nothing from before they joined. What the
split saves:

```text
inbox writes, 1,000 members   999 x 1.4 = about 1,400, now 1 row
big-group logs      0.1 B a day x 300 bytes x 21 days = 630 GB
waiting copies      (2.1 B + 5.6 B) x 1.4 x 300 bytes x 21 days
                    = about 68 TB, down from 244 TB (page 2)
```

Big groups share a phone's wake-ups (page 4); muted chats get none.

**Membership.** A join or leave is itself an event in the conversation's
sequence, committed with the change to `members`, so every device agrees
which messages each member gets: message 5,121 goes to the members as of
5,121. A removal also drops its gateway subscriptions.

**Receipts.** Only reads: one watermark per member, written when they
open the chat (page 6); "read by" is worked out when the sender asks.

**Failures.** A fan-out worker that dies mid-group is re-driven, and inbox
writes overwrite. A lost publish delays a message but can't lose it:
gateways check a group's last_seq when they subscribe, and the chat service
republishes a group's latest number one and five minutes after its last
message, so a connected device sees any gap within a minute, or five if a
republish is lost too.

**Alternatives.** Fan-out on write everywhere is simplest, but spends 72%
of writes on 3% of messages. Fan-out on read everywhere writes little,
but every reconnect checks every conversation, hundreds for some users.
The split wins when sizes are skewed; set its limit by comparing writes
per message with reads per reconnect. Topic 9, News feed, meets the same
choice.

**Follow-ups:**

- *Channels of 100,000?* Only admins post, with no receipts; members pull
  from a log that a cache or CDN can serve.
- *Members in three regions?* The log stays in the home region, copied to
  the others for reads.
- *Spam through big groups?* Limit joins and sends by new accounts, and
  invitations per day (topic 6, Rate limiter as a service).

Sources: [WhatsApp encryption overview (PDF)](https://www.whatsapp.com/security/WhatsApp-Security-Whitepaper.pdf),
[Signal specifications](https://signal.org/docs/),
[Signal, sealed sender](https://signal.org/blog/sealed-sender/),
[Slack Engineering, Real-time Messaging](https://slack.engineering/real-time-messaging/).
