# Requirements and estimates

Turn the brief into requirements you can check, and say out loud what you
are leaving out, so the interviewer can object early.

## Functional requirements

1. Create a short link for an http or https URL, one at a time or up to
   1,000 in a call, with an optional expiry date. The service picks the
   code.
2. Send anyone who opens a link on to its target.
3. Let the owner disable a link or change its expiry, but not its target
   (page 7 says why).
4. Report clicks per link by hour, country, device type and referring site.
5. Let anyone report a link, and let trust and safety block it.

## Non-functional requirements

- **Redirects:** 99.99% succeed each month, a budget equal to about 4
  minutes of total outage in 30 days; under 20 ms at the 99th percentile
  inside our servers.
- **Durability:** a created link is never lost, and its code never goes to
  another link, even after it expires.
- **Privacy of codes:** a code reveals nothing about any other code.
- **Takedown:** a blocked link stops working within 5 minutes while the
  home region is up and reachable. Redirects come first, so a region cut
  off from the home region keeps serving and catches up when the cut heals,
  and while the home region is down no new block can be made (pages 6
  and 7).
- **Reports:** at most 5 minutes behind. Unique visitors may be estimated,
  but a retry must never count a click twice.
- **Everything else:** creating links and reports can make do with 99.9%.

## Scope cuts

- **Custom domains** such as `go.yourshop.example`: a later step. The key
  then becomes the domain plus the code.
- **Chosen aliases** such as `lnk.example/spring-sale`: later, in their own
  namespace. Generated codes never contain a hyphen, so an alias that must
  contain one can never clash with them.
- Editing targets, routing by country or device, QR codes and billing.

## Estimates

Only the numbers that decide something, with the arithmetic shown (topic 1,
Estimates and scaling basics, covers the method):

```text
creations, average   8,000,000 / 86,400          = about 93 a second
creations, burst     given in the brief          = 3,000 a second
redirects, average   400,000,000 / 86,400        = about 4,600 a second
redirects, peak      4,600 x 3                   = about 14,000 a second
design target        a spike triples the peak    = about 40,000 a second
links in 10 years    8,000,000 x 365 x 10        = 29.2 billion
plan for             double, for growth          = about 60 billion
link storage         60 billion x 400 bytes      = 24 TB, 72 TB in 3 copies
click events         400,000,000 x 200 bytes     = 80 GB a day, 29 TB a year
hot links            7 x 8,000,000 x 400 bytes   = about 22 GB
redirect traffic     40,000 x 500 bytes          = 20 MB/s, 160 Mbit/s
```

The table rests on four more assumptions: 400 bytes per link, all in (a
target URL of about 200 bytes with its campaign parameters, the other
fields, the index and storage overhead); 200 bytes per click event; 500
bytes per redirect response; and links from the last 7 days drawing 90% of
the clicks.

What each number decides:

- **Redirects outnumber creations 50 to 1** and carry the hard targets, so
  the read path gets its own service and a cache, while creation can stay
  ordinary.
- **40,000 redirects a second within 20 ms** need memory-speed lookups. The
  week's hot links fit in about 22 GB, so a cache can hold all of them. At a
  hit ratio of at least 90%, the store sees at most 4,000 reads a second at
  the design peak instead of 40,000.
- **60 billion links** set the length of a code: 7 characters (page 3).
- **24 TB of links,** kept in 3 copies, call for a store partitioned by code
  (topic 2, Data).
- **Click events grow about 25 times faster than links** (29 TB a year
  against 1.2 TB), so they get a pipeline and a store of their own. Keep raw
  events for, say, 90 days (7.2 TB) and counts for longer.
- **Bursts of 3,000 creations a second** rule out a slow global step for
  every link.
- **160 Mbit/s** is no constraint: the redirect tier is bound by requests,
  not bytes.
