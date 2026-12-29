# Estimator

Early in a design interview someone asks how big the thing is. The answer comes from a few
multiplications: users, actions per user, bytes per action and how much busier the busiest
hour is than the average. Those give the requests a second the servers must take, the disk
the data fills in a year and the bandwidth it needs, and each of those decides something
about the design: one database or several, whether the data fits on one machine, whether
reads need a cache. The arithmetic is easy; what interviewers watch is whether you state
the assumptions, keep the units straight and say the result in a form people can picture,
such as "4.4 TB a year", not "4,380,000,000,000 bytes".

## Task

The starter gives you `SECONDS_PER_DAY` (86,400), `DAYS_PER_YEAR` (365), `UNITS` and a
frozen dataclass, `Estimate(average_qps, peak_qps, storage_per_year, bandwidth)`. Keep them
as they are: the tests use the same ones. Write two functions.

- `estimate(daily_users, actions_per_user, bytes_per_action, peak_factor)` returns an
  `Estimate` for one kind of action that stores data, such as posting a comment.
  - `average_qps` is `daily_users * actions_per_user / SECONDS_PER_DAY`: the day's actions
    spread evenly over its 86,400 seconds.
  - `peak_qps` is `average_qps * peak_factor`. The peak factor is how many times busier
    the busiest period is than the day's average.
  - `storage_per_year` is the bytes stored in a day times `DAYS_PER_YEAR`, rounded to the
    nearest whole byte (Python's `round()` does this), as an `int`.
  - `bandwidth` is `average_qps * bytes_per_action`: the bytes coming in each second,
    averaged over the day. The peak factor doesn't change it.
  - Don't round the two QPS figures or the bandwidth.
  - Zero is allowed for `daily_users`, `actions_per_user` and `bytes_per_action`. Raise
    `ValueError` if any of them is negative, or if `peak_factor` is below 1: the busiest
    period can't be quieter than the average. A `peak_factor` of exactly 1 is fine.
- `human_bytes(n)` returns a size in decimal units: B, KB, MB, GB, TB and PB, each 1,000
  times the one before (1 KB is 1,000 bytes, not 1,024).
  - Below 1,000 bytes, show the size rounded to the nearest whole byte (Python's `round()`
    does this): `"0 B"`, `"999 B"`.
  - From 1,000 bytes up, use the largest unit in which the value is at least 1, with one
    decimal place, as `f"{value:.1f}"` gives, and a space: `"1.0 KB"`, `"1.5 GB"`.
  - Choose the unit after rounding. A value that would show as 1000 of one unit moves up
    to the next: 999.6 bytes is `"1.0 KB"` and 999,950 bytes is `"1.0 MB"`, not
    `"1000.0 KB"`. 999,949 bytes stays `"999.9 KB"`.
  - PB is the largest unit. From 1,000 PB up the value stays in PB, with as many digits
    as it needs and no thousands separator: `"1000.0 PB"`, `"2500.0 PB"`.
  - Raise `ValueError` if `n` is negative.

## Examples

A habit-tracking app: 4 million people use it each day, each logs 5 check-ins, each
check-in stores 600 bytes, and the evening rush runs at 3 times the day's average.

```python
e = estimate(daily_users=4_000_000, actions_per_user=5,
             bytes_per_action=600, peak_factor=3)
e.average_qps        # 231.48...: 20,000,000 check-ins / 86,400 seconds
e.peak_qps           # 694.44...: 231.48 x 3
e.storage_per_year   # 4380000000000: 20,000,000 x 600 bytes x 365 days
e.bandwidth          # 138888.88...: 231.48 a second x 600 bytes

human_bytes(e.storage_per_year)  # '4.4 TB'
human_bytes(e.bandwidth)         # '138.9 KB' (a second)

human_bytes(999)                 # '999 B'
human_bytes(1_000)               # '1.0 KB'
human_bytes(999_950)             # '1.0 MB': 999.95 KB would show as 1000.0 KB
human_bytes(10**18)              # '1000.0 PB': nothing above PB
estimate(4_000_000, 5, 600, 0.8)  # raises ValueError
```

## Where this fits

The estimate is a first pass. The System design course's topic 1, Estimates and scaling
basics, adds copies and reads; the rest belong in a spoken estimate too:

- **Copies.** A database that keeps three replicas, or backups, multiplies the disk.
- **Overhead.** Indexes, metadata and the storage engine's own bookkeeping add to the raw
  bytes; compression takes some away. Neither is in `bytes_per_action`.
- **Reads.** The bandwidth here is data coming in. Many products read far more than they
  write, so the bandwidth going out is often the larger number, and it needs its own
  estimate.
- **Growth.** A product that doubles its users in a year fills more than 365 days at
  today's rate.
- **Bursts.** A peak factor spreads the busiest hour evenly. Within that hour, single
  seconds run hotter still, which is why a server is not run at 100% of its capacity.

## Constraints

- Apart from the inputs that must raise `ValueError`: `daily_users` and `bytes_per_action`
  are whole numbers up to 10 billion, `actions_per_user` is at most 10,000 and
  `peak_factor` is below 1,000.
- `human_bytes` gets a finite number below 10^21 (a million PB).
