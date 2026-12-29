# Requirements and estimates

Turn the brief into requirements you can check, and name what you leave
out.

## Functional requirements

1. Send text and files in one-to-one chats and in groups of up to 1,000
   members; create groups and add or remove members.
2. Deliver every message to every device of every recipient, and to the
   sender's own other devices, online now or within 21 days.
3. Show each message as sent, delivered and read; in groups over 50
   members, sent and read only (below). People may turn off their own
   read receipts.
4. Show online, last seen and typing, within each user's privacy settings.
5. Link up to five devices to a phone; they keep working while it is off.

## Non-functional requirements

- **Latency:** under 1 second at the 99th percentile each hour, from the
  gateway receiving a send to the frame leaving the recipient's gateway,
  in one region. Radio legs are watched separately.
- **Durability:** a message confirmed as sent survives the loss of a zone
  or a partition between zones, and no device shows it twice.
- **Order:** one order per conversation, on every device.
- **Availability:** 99.99% of minutes are good, about 4 bad minutes in 30
  days. A minute is bad if over 1% of sends fail or over 1% of devices
  can't connect.
- **Privacy:** servers see ciphertext and routing data only, and keep a
  message to a chat of up to 50 members only until every device has it,
  21 days at most.
- **Thrift:** small frames, no unasked files, no background chatter.

Where the brief costs too much, relax it and say why:

- **A region loss** stops chats homed there for up to 15 minutes, outside
  the 99.99%, and can lose their last second or so of confirmed sends until
  the sending devices resend them, on connecting at the latest, in an order
  that can differ between devices (page 4). Waiting for a second region
  would add 10 to over 200 ms a send (topic 1, Estimates and scaling basics)
  and stall sends whenever regions are cut off.
- **Big-group messages and files** are kept 21 days, not until every
  device has them: tracking 1,400 devices a group isn't worth it, and
  files are fetched on demand.
- **Big groups show "read by", not "delivered to":** delivered receipts
  would be most of the design's writes (below).
- **Notifications may be late or coalesced; messages are not lost.** A
  phone away gets a wake-up an hour at most, each waiting up to 160 minutes
  on Android at FCM's default quota; the message waits 21 days in the inbox
  (page 4).

## Scope cuts

- Calls; contact discovery, a privacy problem of its own.
- Statuses, payments, backups, and channels of over 1,000 followers
  (page 7 sketches the last).
- Search, which end-to-end encryption moves onto the device.

## Estimates

The numbers that decide something, with arithmetic, then assumptions:

```text
messages a day      120,000,000 x 25                = 3 billion
sends, average      3,000,000,000 / 86,400          = about 34,700 a second
sends, busy hour    34,700 x 3                      = about 104,000 a second
sends, New Year     34,700 x 10                     = about 347,000 a second
recipients a day    2.1 B x 1 + 0.8 B x 7 + 0.1 B x 200
                    = 2.1 B + 5.6 B + 20 B          = 27.7 billion
device copies       27.7 B x 1.4                    = about 38.8 billion
  in the busy hour  38.8 B / 86,400 x 3             = about 1.35 million/s
  small chats only  7.7 B x 1.4 / 86,400 x 3        = about 374,000/s
receipts, one per   27.7 B / 86,400 x 3             = about 962,000/s
  delivery to a user, busy hour
heartbeats          30,000,000 / 60 s               = 500,000 a second
  data, one device  1,440 a day x 150 bytes         = about 0.2 MB a day
wake-ups, busy hour 120 M phones x 10 / 86,400 x 3  = about 42,000/s
  to Android phones 42,000 x 80% x 60 s             = about 2 M a minute
files a day         3 B x 1/10 x 250 KB             = 75 TB
file downloads      75 TB x 5                       = 375 TB a day
  average           375 TB / 86,400 s               = 4.3 GB/s, 35 Gbit/s
waiting copies      38.8 B x 300 bytes x 21 days    = at most about 244 TB

assumed             a heartbeat a minute, 150 bytes a round trip with
                    headers; 5 downloads a file; 300 bytes a stored copy
                    of a text message with its IDs; copies for senders'
                    own devices, 1.2 B a day, left out as small; 10
                    wake-ups a phone a day, one an hour at most while
                    away; 80% Android
```

What each number decides:

- **104,000 sends a second,** 347,000 at New Year, each need an ordered,
  durable commit before "sent" (page 6).
- **1.35 million copies a second:** big groups, 3% of messages, make 72% of
  them and get their own path (page 7). That leaves 374,000 inbox writes and
  registry lookups a second (page 5).
- **962,000 receipts a second,** if every delivery wrote one: acks are
  merged, and big groups skip "delivered" (page 6).
- **30 million connections** need a tier that only holds them (page 5).
- **2 million Android wake-ups a minute,** 3.3 times FCM's default quota,
  queue one per phone (page 4).
- **35 Gbit/s of downloads** keep files off that tier: an object store and a
  CDN (page 4).
- **At most 244 TB of waiting copies,** most gone seconds after
  delivery.
