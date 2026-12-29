# Load balancers and CDNs

## Load balancers

A load balancer gives clients one address and sends each request or
connection to a server that passes its health checks (topic 4, Consistency
and reliability). It can also end TLS, and drain a server before a deploy:
no new requests, while those in flight finish.

**Layer 4 or layer 7.** An L4 balancer works at the transport layer: it sees
addresses and ports, picks a server for each TCP connection or UDP flow, and
passes the bytes through unread. It is fast, carries any TCP or UDP
protocol, and can leave TLS to the servers. But it balances connections, not
requests: a long-lived connection carrying thousands of requests stays on
one server. An L7 balancer, usually for HTTP, ends the connection and reads
each request, so it can route by host, path, header or cookie, balance
request by request, and retry. That costs more work per request, and it
holds the TLS keys. L7 wins for web apps and HTTP APIs; L4 for other
protocols, huge numbers of connections, or TLS that must reach the servers
untouched. Large sites often put an L4 tier in front of L7 proxies.

**Algorithms**, and when each wins:

- **Round robin:** servers in turn. Fine when requests and servers are
  alike. As of December 2026, NGINX and AWS's Application Load Balancer use
  it by default.
- **Weighted:** in proportion to weights, for mixed server sizes or a canary
  on 5% of traffic.
- **Least connections** (fewest open connections) **or least outstanding
  requests** (fewest requests in flight, which only an L7 balancer sees):
  wins when costs vary widely, say from 5 ms to 5 s. A broken server that
  fails fast looks idle and attracts traffic, so count errors too.
- **Hashing** a client address or a key, so the same key reaches the same
  server and its cache. Plain modulo hashing moves most keys when a server
  joins or leaves; consistent hashing moves few (topic 2, Data).
- **Two random choices:** the less busy of two servers picked at random. A
  2001 analysis of many busy servers found it cuts the expected time in the
  system exponentially compared with one random pick.

Run the balancer as a redundant pair or a managed service, never a single
point of failure.

## CDNs

A content delivery network keeps copies of responses on edge servers near
users. A hit saves the long round trip (page 2) and spares the origin (your
servers) the work and the bandwidth.

```text
 user ──► nearby edge ──► hit: answered from the edge's copy
               │
               ▼ miss
            origin ──► response cached at the edge until it expires
```

The diagram shows the nearest edge answering a hit itself and sending a miss
to the origin, then caching the reply.

- **Pull:** the edge fetches from the origin on a miss and keeps the copy
  for as long as the response's `Cache-Control` allows. Simple, with the
  origin as the source of truth; it wins for most web content.
- **Push:** you upload content to the CDN in advance and manage deletions.
  It wins for large files known ahead, such as a software release.

To change a cached file, publish it under a new, versioned name: a purge
clears the CDN's copies but not those in browsers, and a versioned file can
keep a long `max-age`.

A CDN helps little with responses that differ per user (marked `private`),
with writes, with content each edge sees too rarely to reuse, and with users
next to the origin. Page 1's recordings are a case: each is played twice,
often far apart, so most plays would miss. A near edge still speeds up
connection set-up (two round trips for TCP and TLS 1.3), but object storage
may serve almost as well.

Sources: [AWS load balancer routing](https://docs.aws.amazon.com/elasticloadbalancing/latest/userguide/how-elastic-load-balancing-works.html),
[ALB routing algorithms](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/edit-target-group-attributes.html),
[NGINX load balancing](https://nginx.org/en/docs/http/load_balancing.html),
[Google SRE, datacenter load balancing](https://sre.google/sre-book/load-balancing-datacenter/),
[Meta's Katran](https://engineering.fb.com/2018/05/22/open-source/open-sourcing-katran-a-scalable-network-load-balancer/),
[Mitzenmacher, The Power of Two Choices](https://www.eecs.harvard.edu/~michaelm/postscripts/tpds2001.pdf),
[MDN, HTTP caching](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Caching),
[How CloudFront delivers content](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/HowCloudFrontWorks.html),
[TLS 1.3, RFC 8446](https://www.rfc-editor.org/rfc/rfc8446.html).
