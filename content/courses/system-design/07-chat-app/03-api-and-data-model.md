# The API and the data model

## The API

Each device keeps one connection open, and everything small travels over
it in both directions as binary frames, shown here as JSON. Setup and
bulky work use ordinary HTTPS calls.

```text
device ──► server
  {"op": "send", "conv": "c:9f3a", "cmid": 2093,
   "to": [{"device": "u77:1", "body": "<ciphertext for that device>"},
          {"device": "u77:2", "body": "<ciphertext for that device>"},
          {"device": "u42:2", "body": "<ciphertext for that device>"}]}
  {"op": "ack",  "conv": "c:9f3a", "through": 4402}   delivered so far
  {"op": "read", "conv": "c:9f3a", "through": 4402}   read so far
  {"op": "sync", "groups": {"c:51e0": 8812}}          after connecting
  {"op": "typing", "conv": "c:9f3a"}

server ──► device
  {"op": "sent", "conv": "c:9f3a", "cmid": 2093, "seq": 4402}
  {"op": "resend", "next": {"c:9f3a": 2093}}   refused, or after a takeover
  {"op": "msg", "conv": "c:9f3a", "seq": 4402, "from": "u42:1",
   "cmid": 2093, "body": "<ciphertext>"}
  {"op": "acked", "conv": "c:9f3a", "through": 4402}  ack committed
  {"op": "receipt", "conv": "c:9f3a", "user": "u77",
   "delivered": 4402, "read": 4399}

HTTPS
  POST  /v1/devices                link a device; upload its public keys
  GET   /v1/users/{id}/keys        a key bundle for each of their devices
  POST  /v1/media                  a one-time URL for a resumable upload
  POST  /v1/groups                 create a group
  PATCH /v1/groups/{id}/members    add or remove members
```

- **`cmid`** numbers the device's own sends in this conversation: 1, 2,
  3. A retry carries the same one, so the server recognises a repeat,
  like the idempotency keys of topic 3, Caching and queues, and a skipped
  number shows a send still missing (page 6).
- **`seq`** is the conversation's sequence number, set by the server.
  Devices order by it, and acknowledge and report reads up to one, so one
  frame covers many messages. Its top 16 bits are an epoch, raised when
  another region takes the conversation over (page 4), so no number is
  ever handed out twice.
- **`to` holds one ciphertext per device.** End-to-end encryption sets up
  a separate session with each device, so a one-to-one message is
  encrypted once for each of the recipient's devices and each of the
  sender's other devices. If the list misses a device the server knows,
  it refuses the send and names the change; the app fetches keys for the
  new device and sends again, as Signal's Sesame algorithm describes;
  WhatsApp's encryption overview describes a similar check on a hash of
  the device list. A group message carries one ciphertext (page 7).
- **Key bundles** let a sender start a session with a device that is
  switched off. Each device uploads a long-term identity key, a signed
  prekey and a batch of one-time prekeys; the server hands out each
  one-time prekey once, deletes it, and asks the device to top up when
  the batch runs low (X3DH, and its successor PQXDH, in Signal's
  specifications). A device off for weeks may run out; then the session
  starts without one, as X3DH and WhatsApp's overview allow.

## The data model

```text
conversations   sharded SQL, key conversation_id
  conversation_id   one to one: from the two user ids; group: random
  kind, home_region direct | group | big_group; where sends commit
  last_seq          the last sequence number handed out; top 16 bits:
                    the epoch
members         key (conversation_id, user_id), index on user_id
  role, joined_seq  a member gets messages after joined_seq only
senders         key (conversation_id, sender_device)
  last_cmid         the device's last send committed here
sends           key (conversation_id, sender_device, cmid), 30 days
  seq               returned to a retry
messages        key (conversation_id, seq)
  sender_device, cmid, sent_at, bodies (one per device, or per group)
  fanned_out        true once every inbox entry is on 2 of 3 replicas;
                    then deleted, except big groups' (21 days, page 7)
receipts        key (conversation_id, user_id)
  delivered_seq, read_seq   only ever move forward

inbox           wide-column, 3 replicas, partition device_id,
                clustering (conversation_id, seq)
  sender_device, cmid, body   deleted on ack, or 21 days after sent_at
devices         key (user_id, device_id)
  kind (phone | linked), push token, public keys, one-time prekeys
```

Every table above the gap lives on the conversation's shard, so a send is
one local transaction (page 6). A one-to-one conversation's ID is a hash of
the two user IDs in sorted order, so two people who start the same chat at
once land in one conversation. Receipts are one row per member, not per
message: "delivered" means any of the user's devices has acked, and "read"
that the user opened the chat. Rows in `sends` last 30 days, longer than any
device stays away: apps stop retrying after 21.

The inbox holds the copies waiting for each device: 374,000 writes a second
in the busy hour, read a partition at a time on reconnect, deleted soon
after. That suits a wide-column store such as Cassandra, ScyllaDB, DynamoDB
or Bigtable (topic 2, Data). Deletes cost reads, though: as of December
2026, Cassandra keeps each delete's marker, a tombstone, for at least
`gc_grace_seconds`, ten days by default, until a compaction drops it, and
reads must step over every one. So an ack deletes by range, one marker for
"c up to 4402", not one per message.

## Several devices per account

Each device is a recipient in its own right, with its own keys and its
own inbox. It connects on its own, so a laptop keeps working while the
phone is off. Reading a chat on the laptop sends a read receipt, which
also reaches the user's other devices, so the phone clears its
notification. Unlinking a device deletes its inbox and keys. A new device
starts with an empty inbox, and the server keeps no history to give it,
so the phone sends it recent chats, encrypted end to end, as WhatsApp's
encryption overview describes as of December 2026.

Sources: [Signal, the Sesame algorithm](https://signal.org/docs/specifications/sesame/),
[Signal, the X3DH key agreement](https://signal.org/docs/specifications/x3dh/),
[Signal, PQXDH](https://signal.org/docs/specifications/pqxdh/),
[WhatsApp encryption overview (PDF)](https://www.whatsapp.com/security/WhatsApp-Security-Whitepaper.pdf),
[Cassandra, compaction and tombstones](https://cassandra.apache.org/doc/latest/cassandra/managing/operating/compaction/overview.html).
