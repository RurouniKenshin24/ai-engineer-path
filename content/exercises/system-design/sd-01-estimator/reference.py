from dataclasses import dataclass

# Given: the calendar and the units the estimates use. Keep them as they are: the tests use
# the same values.

SECONDS_PER_DAY = 86_400
DAYS_PER_YEAR = 365  # leap days don't matter at this precision
UNITS = ("B", "KB", "MB", "GB", "TB", "PB")  # decimal: each is 1,000 times the one before


@dataclass(frozen=True)
class Estimate:
    """A back-of-the-envelope estimate for one kind of action that stores data.

    average_qps: actions a second, averaged over the whole day.
    peak_qps: actions a second in the busiest period: average_qps times the peak factor.
    storage_per_year: bytes the actions add in DAYS_PER_YEAR days, as a whole number.
    bandwidth: bytes a second the actions bring in, averaged over the day (not at the peak).
    """

    average_qps: float
    peak_qps: float
    storage_per_year: int
    bandwidth: float


def estimate(
    daily_users: int, actions_per_user: float, bytes_per_action: int, peak_factor: float
) -> Estimate:
    """Return the Estimate for daily_users people who each do actions_per_user actions a
    day, where each action stores bytes_per_action bytes.

    - average_qps: daily_users * actions_per_user / SECONDS_PER_DAY, not rounded.
    - peak_qps: average_qps * peak_factor, not rounded.
    - storage_per_year: the bytes stored in a day times DAYS_PER_YEAR, rounded to the
      nearest whole byte (Python's round() does this), as an int.
    - bandwidth: average_qps * bytes_per_action, in bytes a second, not rounded. The peak
      factor doesn't change it.

    Zero is allowed for daily_users, actions_per_user and bytes_per_action, and gives zeros.
    Raise ValueError if any of them is negative, or if peak_factor is below 1: the busiest
    period can't be quieter than the average. A peak_factor of exactly 1 is allowed.
    """
    if min(daily_users, actions_per_user, bytes_per_action) < 0:
        raise ValueError("daily_users, actions_per_user and bytes_per_action can't be negative")
    if peak_factor < 1:
        raise ValueError(f"peak_factor must be at least 1, not {peak_factor}")
    actions_per_day = daily_users * actions_per_user
    average_qps = actions_per_day / SECONDS_PER_DAY
    return Estimate(
        average_qps=average_qps,
        peak_qps=average_qps * peak_factor,
        storage_per_year=round(actions_per_day * bytes_per_action * DAYS_PER_YEAR),
        bandwidth=average_qps * bytes_per_action,
    )


def human_bytes(n: float) -> str:
    """Return n bytes as text in decimal units, B, KB, MB, GB, TB and PB (1 KB = 1,000 B).

    - Below 1,000 bytes: the size rounded to the nearest whole byte (Python's round() does
      this), as in "0 B", "13 B" or "999 B".
    - From 1,000 bytes: the largest unit in which the value is at least 1, with one decimal
      place (as f"{value:.1f}" gives, so "1.0 KB", not "1 KB") and a space before the unit.
    - The unit is chosen after rounding: a value that would show as 1000 of one unit moves
      up to the next. So 999.6 bytes is "1.0 KB", and 999,950 bytes (999.95 KB) is
      "1.0 MB", not "1000.0 KB"; 999,949 bytes stays "999.9 KB".
    - PB is the largest unit: from 1,000 PB up, the value stays in PB, with as many digits
      as it needs and no thousands separator, as in "1000.0 PB" or "2500.0 PB".

    Raise ValueError if n is negative.
    """
    if n < 0:
        raise ValueError(f"a size can't be negative, not {n}")
    if round(n) < 1_000:
        return f"{round(n)} B"
    power = 1  # KB
    # round(x, 1) rounds exactly as f"{x:.1f}" does, so this is the figure that would show.
    while power < len(UNITS) - 1 and round(n / 1_000**power, 1) >= 1_000:
        power += 1
    return f"{n / 1_000**power:.1f} {UNITS[power]}"
