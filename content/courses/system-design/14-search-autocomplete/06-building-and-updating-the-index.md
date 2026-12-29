# Deep dive: building and updating the index

## The daily build

Each night a batch job, in Spark or a data warehouse, builds each
country's file:

1. **Count** different shoppers (by `shopper_hash`) per normalised query,
   per day and over all 28 days: a script searching a million times from
   one account counts once.
2. **Keep** queries with 20 or more different shoppers in the 28 days.
3. **Filter** out queries that look like personal data (email addresses,
   phone numbers, long runs of digits), match a snapshot of the country's
   blocklist, or score as offensive or unsafe in a classifier. Trust and
   safety removes what slips through (page 4). Google described these two
   layers for its own predictions in 2020.
4. **Score** each query as the sum, over its days, of that day's shoppers
   times 0.5 ^ (age in days / 7): a day's searches count half as much a
   week later and about a fourteenth by the oldest day kept.
5. **Build** the radix tree (page 5) and write the file to the index
   store in both regions.
6. **Check:** size within 10% of the last, golden prefixes still led by
   their expected entries, nothing from step 3's snapshot; otherwise
   `rejected`. Newer blocks are filtered at request time.

## Publishing without races

Three actors change what is live: the rollout controller, an operator
rolling back and a sweeper. Each step is one transaction of updates that
name the state they expect, so whoever moves second changes nothing:

```text
-- One transaction per step. If any UPDATE matches 0 rows, the step
-- rolls back and the actor re-reads both tables. Updates to
-- index_versions also set changed_at. Live is 2026122701; 2026122801
-- is built.

-- 1. canary on 5% of servers: none running, and newer than live and
--    than any version rolled back
UPDATE index_versions SET state = 'canary'
 WHERE market = 'de' AND version = 2026122801 AND state = 'built';
UPDATE live_index SET canary = 2026122801, canary_since = now()
 WHERE market = 'de' AND canary IS NULL AND version < 2026122801
   AND (blocked_to IS NULL OR blocked_to < 2026122801);
-- 0 rows: a canary runs (retry in 10 minutes), or this version is no
-- newer than live or blocked_to (retire it, WHERE state = 'built')

-- 2. after 30 healthy minutes, promote
UPDATE index_versions SET state = 'live', live_since = now()
 WHERE market = 'de' AND version = 2026122801 AND state = 'canary';
UPDATE index_versions SET state = 'retired'
 WHERE market = 'de' AND version = 2026122701 AND state = 'live';
UPDATE live_index
   SET version = 2026122801, previous = 2026122701, canary = NULL
 WHERE market = 'de' AND version = 2026122701
   AND canary = 2026122801;
-- 0 rows: the canary was cancelled or live moved; stop

-- cancel a canary: the controller if it looks unhealthy, the sweeper
-- once it has run 2 hours
UPDATE index_versions SET state = 'rejected'
 WHERE market = 'de' AND version = 2026122801 AND state = 'canary';
UPDATE live_index SET canary = NULL
 WHERE market = 'de' AND canary = 2026122801;

-- an operator's rollback, from the live version the console showed to
-- a named target that was live once and is retired now, never
-- rejected; cancel any canary first
UPDATE index_versions SET state = 'rejected'
 WHERE market = 'de' AND version = 2026122801 AND state = 'live';
UPDATE index_versions SET state = 'live'
 WHERE market = 'de' AND version = 2026122701 AND state = 'retired'
   AND live_since IS NOT NULL;
UPDATE live_index
   SET version = 2026122701, previous = NULL,
       blocked_to = GREATEST(COALESCE(blocked_to, 0), 2026122801)
 WHERE market = 'de' AND version = 2026122801 AND canary IS NULL;
-- 0 rows: live changed, or the target isn't a retired, once-live
-- version; show the state
```

So rejected is final, `blocked_to` keeps anything as old from a canary,
and a fixed rerun, with a higher run number, can go at once. A controller
restarting after a crash reads its version's state and carries on from
there; a stale retry aborts. The sweeper also rejects a version `building`
for 3 hours and retires one `built` for 2 days. Servers swap only to a
file they have loaded and checked.

## Trending

A Flink or Kafka Streams job counts different shoppers per query in
20-minute windows that start every 5 minutes, so any 15 minutes lie inside
a window that closes within 5 minutes of their end. A query with 300 or
more in one country passes the same filters, with a stricter classifier
threshold, as nobody reviewed it, and joins an overlay file of at most
20,000 entries, scored as if the window's rate had held all 28 days and
expiring after 6 hours unless seen again. `live_trend` only moves forward
(`WHERE window_end < :new`), and servers merge the overlay's matches into
each list by score:

```text
detected     the window closes, plus the job's lag (assumed)  6 min
published    file written, live_trend moved                   1 min
loaded       servers poll every 15 s                          1 min
edge         cached lists expire (7 if the origin fails)      5 min
browser      its copy expires                                 1 min
total        within 30                                 14 (16) min
```

## Failures and alternatives

- **No new build:** yesterday's serves; alert after two days.
- **A bad index passes the checks:** the canary catches most (more empty
  lists, fewer picks); otherwise roll back to the file servers keep on
  disk and purge the whole edge: the origin can carry every request alone
  (page 7).
- **Region A is lost, or a job stops:** the jobs restart in B from the
  mirrored log in about 20 minutes (assumed), and servers drop overlays
  over an hour old meanwhile.
- **Updating counts in place** shows changes in seconds, but every server
  must apply the same events, and poisoned input has no version to roll
  back to. It suits one small machine.

## What a staff-level interviewer adds

- **"Sellers game the lists."** Count shoppers, not searches; cap what one
  network or new account adds; demand trends from many networks.
- **"How do you change the scoring safely?"** Build both, compare top-8
  lists offline, then run the new one as an experiment and watch picks.
- **"What do you alert on?"** Index age, version mix, canary rejections,
  empty lists, trending lag.

Sources: [Google, How Google autocomplete predictions are generated](https://blog.google/products-and-platforms/products/search/how-google-autocomplete-predictions-work/).
