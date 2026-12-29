# Latency numbers

A design is shaped by how long its steps take compared with each other. A
step that costs a microsecond can run a thousand times in one request; a
step that crosses an ocean can barely run once. Learn the ladder as orders
of magnitude, not digits. The figures are approximate, as of December 2026,
and vary with hardware, cloud, distance, load and year: say "about", and
measure your own system.

## The ladder

- **A hit in the CPU's first-level cache:** about 1 nanosecond, a few clock
  cycles.
- **A read from main memory:** about 100 ns. This has hardly improved in a
  decade: one 2024 desktop processor measured just over 70 ns, about the
  same as one from 2013.
- **A random 4 KB read from a data-centre SSD:** about 100 microseconds. One
  2022 drive's datasheet gives 75 µs on average.
- **A round trip between two servers in the same data centre or zone:**
  under a millisecond, typically a few hundred microseconds.
- **A random read from a spinning disk:** several milliseconds. At 7,200
  revolutions a minute, waiting half a turn for the data takes 4.2 ms on
  average, and moving the head adds more.
- **A round trip between zones in one cloud region:** about a millisecond or
  a few. AWS calls it single-digit milliseconds.
- **A round trip between regions:** from about 10 ms to over 200 ms. Azure's
  published medians for July 2026 include 11 ms from UK South to West
  Europe, 83 ms from East US (Virginia) to West Europe (the Netherlands) and
  224 ms from East US to Southeast Asia.

The famous list of "numbers everyone should know" comes from talks Jeff Dean
gave in the late 2000s. Copies circulate with figures changed or lines
added, and Dean's has no SSD line, so check any version against a dated
source.

## The floor set by physics

Light in optical fibre travels at about 200,000 km a second: each 100 km of
fibre adds at least 1 ms to a round trip. Virginia and the Netherlands are
about 6,200 km apart in a straight line, so no ordinary fibre route can
carry a round trip between them in less than about 62 ms. Cables don't run
in straight lines and routers add time, hence the 83 ms measured. Faster
servers can't fix distance; only moving data or work closer to the user can.

## What the ladder tells a designer

- **Memory is about a thousand times quicker than an SSD,** which is roughly
  a hundred times quicker than a spinning disk for random reads. Hot data
  belongs in memory, which is why caches exist (topic 3, Caching and
  queues).
- **Round trips in a row add up.** A page that makes 20 database calls one
  after another, 1 ms each, waits 20 ms. Put the database 80 ms away in
  another region and the same page waits 1.6 seconds. Batch the calls, run
  them in parallel, or keep data and code in one region.
- **Averages hide the slow requests.** Measure percentiles: the median (p50)
  and the 99th percentile (p99), the time within which 99 in 100 requests
  finish. When one request waits for many servers, the slowest one decides.
  If each of 30 servers is slow 1% of the time, independently, a request
  that needs all 30 is slow 1 - 0.99^30, about 26%, of the time. Set targets
  on p99, and design for stragglers with timeouts and hedged requests, a
  second copy sent when the first is slow (topic 4, Consistency and
  reliability).

Sources: [Dean, Stanford talk slides](https://research.google.com/people/jeff/stanford-295-talk.pdf),
[Chips and Cheese on the Ryzen 9950X](https://chipsandcheese.com/p/amds-ryzen-9950x-zen-5-on-desktop),
[Seagate Nytro 5550 datasheet](https://www.seagate.com/content/dam/seagate/migrated-assets/www-content/datasheets/pdfs/nytro-5550-5350-ssd-DS2099-1-2204US-en_US.pdf),
[AWS on Availability Zone latency](https://aws.amazon.com/blogs/architecture/improving-performance-and-reducing-cost-using-availability-zone-affinity/),
[Azure round-trip latency](https://learn.microsoft.com/en-us/azure/networking/azure-network-latency),
[Azure regions](https://learn.microsoft.com/en-us/azure/reliability/regions-list),
[Optical fiber (Wikipedia)](https://en.wikipedia.org/wiki/Optical_fiber),
[The Tail at Scale](https://research.google/pubs/the-tail-at-scale/).
