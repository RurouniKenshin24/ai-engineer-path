# Connections, routing and presence

## Choosing the connection

The server needs an open connection to push at once:

- **WebSocket over TLS** (RFC 6455): two-way text or binary frames over one
  TCP connection, opened as an HTTP Upgrade on port 443, so most proxies
  pass it; ping and pong frames check the far end. This design's choice:
  phones and browsers can share it.
- **A custom binary protocol over TCP:** smallest frames, quickest
  resume, your own client libraries, no browsers. As of December 2026,
  WhatsApp's encryption overview says Noise Pipes, from the Noise Protocol
  Framework, encrypt its long-running connections.
- **MQTT:** publish/subscribe, pitched by its standard at constrained
  devices and costly bandwidth.
- **Long polling:** a request held until there is news: a fallback through
  almost any network.
- **QUIC** (RFC 9000): connection IDs let a connection survive the phone
  moving from Wi-Fi to mobile data, which ends a TCP connection.

Page 6 covers waking a phone in the background.

## Gateways and the session registry

```text
connections at the peak     given                         30,000,000
per gateway                 assumed                          250,000
gateways busy               30,000,000 / 250,000       =         120
lose 1 of 3 zones           2 zones carry all: 60 each  =        180
per gateway at the peak     30,000,000 / 180           =   about 167,000
heartbeats per gateway      500,000 / 180              = about 2,800/s
```

The block sizes the tier so two zones can carry everyone. One server can
hold far more (WhatsApp reported over 2 million connections on one in
January 2012), but fewer means fewer clients reconnecting after a crash. A
layer 4 balancer suits connections that last for hours (topic 1, Estimates
and scaling basics).

```text
session registry: Redis or Valkey, each shard replicated to another zone
  key      sess:{u42}:d3      {u42}: a user's devices share a hash slot
  value    gw-117, s9f2c, 41  gateway, session, the device's connect count
  write    at connect, only if the count is above the stored one
  delete   at disconnect, only if the session still matches
  expiry   a day, re-set by the gateway every 12 hours
  liveness alive:gw-117, expires after 30 s, renewed every 10 s;
           fan-out workers read all 180 such keys once a second
  failover a promoted replica may lack the latest writes, so gateways
           re-write that shard's 1.9 M entries with its spare capacity:
           under 30 s in the busy hour, about 2 minutes at New Year
sizing     30 M entries x about 200 bytes = about 6 GB
           New Year: 1.25 M lookups/s, and 83,000 connects/s after a
           zone loss; at an assumed 100,000 operations/s a shard: 14,
           so run 16
```

Fan-out sends the frame to the entry's gateway, or a push if there is no
entry or the gateway's liveness key has expired: a crashed gateway's
entries count as gone within 30 seconds. One key per gateway means 18
renewals a second, not 30 million a minute. The session and the count
guard against races:

```text
 1  laptop ──► gateway A     connects: session s1, count 40
 2  gateway A ──► registry   sess:{u42}:d3 = A, s1, 40
 3  the laptop's network drops; A has not noticed yet
 4  laptop ──► gateway B     reconnects: session s2, count 41
 5  gateway B ──► registry   sess:{u42}:d3 = B, s2, 41
 6  gateway A ──► registry   delete only if the session is still s1:
                             it isn't, so nothing changes
```

In the sequence, the laptop reconnects through B before gateway A
notices the old connection died. A plain delete in step 6 would hide the
online laptop until it reconnected, and the count stops a delayed write
from step 2 landing over step 5. Compare-and-delete is a short Lua script
in Redis or a conditional write in DynamoDB.

Alternatives: a publish/subscribe channel per connected user, in Redis
pub/sub or NATS, removes lookups but delivers at most once, fine while
the inbox holds the truth. Pinning users to gateways by consistent
hashing (topic 2, Data) needs no registry, but the L4 balancer can't
route by user, and a lost gateway's users all land on its neighbours.

**Failures.** A crashed gateway sends up to 250,000 clients reconnecting:
with full jitter over 30 seconds (topic 4, Consistency and reliability),
8,300 a second across 179 gateways. A lost zone sends 10 million: over 2
minutes, 700 a second for each of the 120 gateways left, within an
assumed 1,000 new TLS connections a second each, and 83,000 syncs a
second for the inbox. Without jitter they arrive, are refused and retry
together: a storm. Past its limit a gateway refuses with a retry delay.

## Presence and typing

Broadcasting every change to every contact, at 20 changes per user a day
and 200 contacts, is 120 million x 20 x 200 = 480 billion events a day,
about 5.6 million a second. Instead, "online" means some device holds a
session, and "last seen" is written at disconnect. Apps subscribe only to
contacts whose chats are on screen, and "offline" waits 15 seconds, to
ride out a tunnel. Typing goes only to connected devices, never stored,
and the server enforces privacy settings.

**Follow-ups:**

- *Deploys?* Restart a few gateways at a time, each draining clients
  over minutes.
- *Abuse?* Rate-limit connects per address and account (topic 6, Rate
  limiter as a service).
- *Operating it?* Alert on reconnect rate and connections per gateway: a
  sudden drop is the earliest sign of a network fault or bad deploy.

Sources: [RFC 6455, The WebSocket Protocol](https://www.rfc-editor.org/rfc/rfc6455.html),
[RFC 9000, QUIC](https://www.rfc-editor.org/rfc/rfc9000.html#name-connection-migration),
[MQTT 5.0](https://docs.oasis-open.org/mqtt/mqtt/v5.0/mqtt-v5.0.html),
[WhatsApp encryption overview (PDF)](https://www.whatsapp.com/security/WhatsApp-Security-Whitepaper.pdf),
[WhatsApp blog, 1 million is so 2011](https://blog.whatsapp.com/1-million-is-so-2011),
[Redis Cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/).
