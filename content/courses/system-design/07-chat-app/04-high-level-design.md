# The high-level design

Small frames and big files take different roads. Each device holds one
long-lived connection to a gateway, a server that only keeps connections
and passes frames on; files go through an object store and a CDN.

```text
            ┌──────────┐    ┌──────────┐  send   ┌───────────────┐
 devices ──►│ L4 load  ├───►│ gateways ├────────►│ chat service  │
 (one open  │ balancer │    │  (180)   │         │ seq, dedupe   │
 connection)└──────────┘    └─┬──────▲─┘         └───────┬───────┘
                     register │      │ deliver           │ commit
                              ▼      │                   ▼
                     ┌──────────┐  ┌─┴────────┐   ┌───────────────┐
                     │ session  │◄─┤ fan-out  │◄──┤ conversation  │
                     │ registry │  │ workers  │   │ store (SQL)   │
                     └──────────┘  └─┬──────┬─┘   └───────────────┘
                                     ▼      ▼
                           ┌──────────┐  ┌─────────┐
                           │  inbox   │  │  push   ├──► APNs, FCM
                           │  store   │  │ service │
                           └──────────┘  └─────────┘

 devices ──► key service: public keys and one-time prekeys
 devices ──► media service ──► upload URL ──► object store ──► CDN
```

The diagram shows devices reaching gateways through a layer 4 load balancer.
Gateways register each connection in the session registry and pass sends to
the chat service, which commits them to the conversation store. Fan-out
workers take each committed message, from the chat service or, if that
hand-off is lost, from the store. They write each recipient device's copy to
the inbox store, then deliver through the gateway the registry names, or ask
the push service to wake a phone that isn't connected. Page 7 adds the
path for big groups.

## A message to a connected recipient

```text
 1  phone A ──► gateway 7     send: conv c, cmid 2093, bodies
 2  gateway 7 ──► chat svc    forward the frame
 3  chat svc ──► conv store   one transaction: seq 4402; the senders,
                              sends and message rows (fanned_out = false)
 4  chat svc ──► phone A      sent, seq 4402                (one tick)
 5  chat svc ──► fan-out      c, 4402
 6  fan-out ──► inbox         one entry for each of B's devices
 7  fan-out ──► registry      B's laptop: gateway 31; B's phone: none
 8  fan-out ──► gateway 31    deliver; B's phone gets a push (page 6)
 9  laptop B ──► gateway 31   ack c through 4402
10  chat svc                  delete the laptop's entry; delivered_seq
                              = 4402; tell A's devices      (two ticks)
```

The sequence follows one message from phone A to B's laptop. Steps 1 to 4
decide when A sees "sent"; fan-out runs after. Writing the inbox entry
before delivering live means a gateway crash in between loses nothing. Page
2's second runs from step 1 to the frame leaving gateway 31 in step 8:

```text
gateway to chat service, chat service to fan-out   under 1 ms each
commit, waiting for a replica in another zone      a millisecond or a few
inbox write, waiting for 2 of 3 replicas           a millisecond or a few
registry lookup, hand-off to gateway 31            about 1 ms
queues at the busy hour, assumed                   tens of ms
```

The block adds up that path roughly, with round trips from topic 1,
Estimates and scaling basics: tens of milliseconds, leaving most of the
second for queues and retries. New Year is sized for, not excused: 70
shards of commits, and 1.25 million inbox writes and registry lookups a
second.

**Push providers are shared limits,** so the design makes pushes scale with
phones, not messages: a phone has at most one pending wake-up, meaning
queued and not yet sent, and gets one an hour at most until it connects. The
block states the rule and sets it against FCM's default:

```text
rule                       a message for a phone with no live connection
                           queues a wake-up unless one is pending or the
                           last went under T = 60 minutes ago; at T, if
                           the phone still hasn't connected, the next is
                           queued, with newer messages or, once, the last
                           again; connecting clears it all
FCM, as of December 2026   600,000 messages a minute per project; up to
                           25% more on request, not guaranteed; beyond
                           that, Firebase Support, by its scaling guide
wake-ups                   24 a day at most while a phone stays away;
                           on average 10 (page 2), with 5% of phones
                           at 24 (assumed)
  a day, Android           96 M x 10 = 960 M; the default allows at
                           most 600,000 x 1,440 = 864 M
  busy hour                2 M a minute: 3.3 times the default
  New Year                 6.7 M a minute: 11 times; both count phones
                           that connect and leave again, as phones that
                           stay away draw 96 M / 60 = 1.6 M at most
longest wait               one place per phone: 96 M / 600,000 = 160 min
```

At the default, the queue holds most offline Android phones for much of the
day, so a wake-up can wait in it up to 160 minutes (page 2), never longer;
the providers' own delays come on top (page 6). A quota of about 2 million a
minute from Firebase Support, and a temporary event at New Year, would
remove most of the wait; the docs promise neither. A wake-up carries the
newest message and a count, and the app fetches the rest when it opens. APNs
publishes no quota; the same queue paces it, a leaky bucket as in topic 6,
Rate limiter as a service.

## Files

```text
1  app        compress; encrypt with a fresh key; hash
2  media svc  a short-lived signed upload URL, such as an S3 presigned URL
3  app        upload in parts, so a dropped connection resumes
4  app        an ordinary message: file ID, key, hash, encrypted thumbnail
5  recipient  download from the CDN, on Wi-Fi only if the user chooses;
              check the hash; decrypt
```

The sequence sends a file: the message carries only what a recipient needs
to fetch and check it. With a key per upload, the store can't keep one copy
of a photo that two people send separately.

Gateways are sized for connections, not page 2's 35 Gbit/s, and a 100 MB
video sent as one message on a connection would hold up every small frame
behind it. A CDN pays off for group files, fetched by many members; a file
sent to one person is fetched too rarely for most edges to keep.

## Zones, partitions and regions

Each region spreads every store over three zones. A conversation shard has a
primary and two replicas, one per zone, and commits once either replica has
the change: as of December 2026, PostgreSQL's quorum commit
(`synchronous_standby_names` set to `ANY 1`), or a Raft group. Topic 2,
Data, covers failover, fencing the old primary, and the quorums the
inbox uses.

```text
zone lost          shards whose primary was there promote the replica
                   furthest ahead, which holds every commit, in under
                   30 s (assumed); the others still have a replica;
                   devices there reconnect over 2 minutes (page 5);
                   no confirmed send lost; about 3 of the month's 4.3
                   bad minutes
zones cut apart    the side holding 2 of 3 copies commits; a primary
                   left alone can't, and is fenced and replaced
region lost        every store copies to a paired region within about
                   a second (assumed); within 15 minutes it fences the
                   old region and takes over its chats, raising each
                   one's epoch (page 3) and counting again from 1, so
                   new numbers sort after the old and repeat none; that
                   last second may be lost
after a takeover   devices keep what they hold and stop waiting for
                   the old epoch's gaps; every member device gets one
                   resend frame (page 3) naming, for each of its chats
                   there, the next cmid the region expects, 1 if it has
                   no row: up to 168 M frames of about 33 chats (100 a
                   user, assumed), 190,000 a second over 15 minutes; at
                   once or on connecting, it resends from there,
                   confirmed messages too; devices drop copies they
                   hold (page 6)
p99 in a failover  a third of sends wait up to 30 s: under 0.3% of the
                   hour's sends, so the hourly p99 holds
```

The block checks page 2's constraints against failures: one zone loss a
month fits the availability budget, two don't. A conversation's home
region is its creator's; sends commit there, and deliveries cross to
devices connected elsewhere.

```text
state               copies                       if it fails
conversation store  3 zones, commit on 2         the replica furthest
                                                 ahead takes over
inbox store         3 zones; writes and reads    the other two serve
                    each ask 2, so W + R > N
session registry    a replica in another zone    gateways re-write its
                                                 entries within minutes
                                                 (page 5); inbox and
                                                 push deliver meanwhile
gateways            connections only             clients reconnect
object store        encrypted files, 21 days
```

The table lists each store and what its failure costs.

Sources: [Amazon S3, presigned URL uploads](https://docs.aws.amazon.com/AmazonS3/latest/userguide/PresignedUrlUploadObject.html),
[Amazon S3, multipart upload](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mpuoverview.html),
[Cloud Storage, resumable uploads](https://cloud.google.com/storage/docs/resumable-uploads),
[FCM throttling and quotas](https://firebase.google.com/docs/cloud-messaging/throttling-and-quotas),
[FCM, scaling](https://firebase.google.com/docs/cloud-messaging/scale-fcm),
[PostgreSQL, synchronous_standby_names](https://www.postgresql.org/docs/current/runtime-config-replication.html).
