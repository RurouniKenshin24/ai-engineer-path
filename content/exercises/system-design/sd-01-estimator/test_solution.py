import dataclasses

import pytest
from solution import DAYS_PER_YEAR, SECONDS_PER_DAY, Estimate, estimate, human_bytes

# Arithmetic only: no network, no clock. Floats are compared with pytest.approx, since the
# order of the multiplications may change the last digit.

# 4,000,000 users log 5 check-ins a day, 600 bytes each; the evening runs at 3 times average.
HABITS = {
    "daily_users": 4_000_000,
    "actions_per_user": 5,
    "bytes_per_action": 600,
    "peak_factor": 3,
}


def test_constants_are_as_given():
    assert SECONDS_PER_DAY == 86_400, "keep the starter's SECONDS_PER_DAY: the tests use 86,400"
    assert DAYS_PER_YEAR == 365, "keep the starter's DAYS_PER_YEAR: the tests use 365"


# estimate


def test_the_worked_example():
    # 20,000,000 check-ins a day / 86,400 s = 231.48 a second; x 3 = 694.44 at the peak
    # storage: 20,000,000 x 600 bytes x 365 days = 4,380,000,000,000 bytes (4.4 TB)
    # bandwidth: 231.48 a second x 600 bytes = 138,888.9 bytes a second
    result = estimate(**HABITS)
    assert result.average_qps == pytest.approx(20_000_000 / 86_400)
    assert result.peak_qps == pytest.approx(20_000_000 / 86_400 * 3)
    assert result.storage_per_year == 4_380_000_000_000
    assert result.bandwidth == pytest.approx(20_000_000 * 600 / 86_400)


def test_estimate_returns_a_frozen_estimate():
    result = estimate(**HABITS)
    assert isinstance(result, Estimate), "return the starter's Estimate dataclass"
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.peak_qps = 0  # type: ignore[misc]


def test_a_day_has_86400_seconds():
    result = estimate(daily_users=86_400, actions_per_user=1, bytes_per_action=10, peak_factor=1)
    assert result.average_qps == pytest.approx(1.0), (
        "86,400 actions spread over a day of 86,400 seconds is 1 a second"
    )


def test_the_average_is_not_rounded():
    result = estimate(daily_users=2_000_000, actions_per_user=3, bytes_per_action=1, peak_factor=1)
    # 6,000,000 / 86,400 = 69.444... a second
    assert result.average_qps == pytest.approx(69.4444444, rel=1e-6), (
        "keep the fraction: 6,000,000 a day is 69.44 a second, not 69 or 70"
    )


def test_actions_per_user_can_be_a_fraction():
    result = estimate(daily_users=172_800, actions_per_user=0.5, bytes_per_action=1, peak_factor=1)
    # 172,800 users x 0.5 = 86,400 actions a day: 1 a second
    assert result.average_qps == pytest.approx(1.0)


def test_the_peak_is_the_average_times_the_peak_factor():
    result = estimate(
        daily_users=864_000, actions_per_user=2, bytes_per_action=100, peak_factor=2.5
    )
    # 1,728,000 a day / 86,400 = 20 a second; x 2.5 = 50
    assert result.average_qps == pytest.approx(20.0)
    assert result.peak_qps == pytest.approx(50.0), "peak_qps is average_qps x peak_factor"


def test_a_peak_factor_of_one_is_a_flat_day():
    result = estimate(daily_users=864_000, actions_per_user=2, bytes_per_action=100, peak_factor=1)
    assert result.peak_qps == pytest.approx(result.average_qps), (
        "a peak factor of 1 means the busiest second is no busier than the average"
    )


def test_storage_counts_365_days():
    result = estimate(daily_users=1_000, actions_per_user=2, bytes_per_action=500, peak_factor=1)
    # 1,000 x 2 x 500 = 1,000,000 bytes a day; x 365 = 365,000,000 bytes
    assert result.storage_per_year == 365_000_000, (
        "a year is DAYS_PER_YEAR = 365 days: 1,000,000 bytes a day is 365,000,000 a year"
    )


def test_storage_is_a_whole_number_of_bytes():
    # 0.25 actions x 3 bytes x 365 days = 273.75 bytes: a fraction before rounding
    result = estimate(daily_users=1, actions_per_user=0.25, bytes_per_action=3, peak_factor=1)
    assert isinstance(result.storage_per_year, int), (
        "storage_per_year is an int: round(x) gives one, but round(x, 0) gives a float"
    )


def test_storage_is_rounded_to_the_nearest_byte():
    # 0.25 actions x 3 bytes = 0.75 bytes a day; x 365 = 273.75 bytes, nearest is 274
    up = estimate(daily_users=1, actions_per_user=0.25, bytes_per_action=3, peak_factor=1)
    assert up.storage_per_year == 274, "273.75 bytes rounds to 274, not down to 273"
    # 0.25 actions x 1 byte = 0.25 bytes a day; x 365 = 91.25 bytes, nearest is 91
    down = estimate(daily_users=1, actions_per_user=0.25, bytes_per_action=1, peak_factor=1)
    assert down.storage_per_year == 91, "91.25 bytes rounds to 91, not up to 92"


def test_bandwidth_is_the_average_bytes_a_second_not_the_peak():
    result = estimate(daily_users=864_000, actions_per_user=2, bytes_per_action=100, peak_factor=4)
    # 20 actions a second on average x 100 bytes = 2,000 bytes a second
    assert result.bandwidth == pytest.approx(2_000.0), (
        "bandwidth is average_qps x bytes_per_action: the peak factor doesn't change it"
    )


def test_zero_inputs_are_allowed():
    result = estimate(daily_users=0, actions_per_user=0, bytes_per_action=0, peak_factor=1)
    assert (result.average_qps, result.peak_qps) == (0, 0)
    assert (result.storage_per_year, result.bandwidth) == (0, 0)


@pytest.mark.parametrize(
    "field, value",
    [("daily_users", -1), ("actions_per_user", -0.5), ("bytes_per_action", -1)],
)
def test_a_negative_input_is_refused(field, value):
    with pytest.raises(ValueError):
        estimate(**{**HABITS, field: value})


@pytest.mark.parametrize("factor", [0.99, 0.5, 0, -2])
def test_a_peak_factor_below_one_is_refused(factor):
    with pytest.raises(ValueError):
        estimate(**{**HABITS, "peak_factor": factor})


# human_bytes


@pytest.mark.parametrize(
    "n, text",
    [
        (1_000, "1.0 KB"),
        (1_500, "1.5 KB"),
        (2_000_000, "2.0 MB"),
        (1_500_000_000, "1.5 GB"),
        (4_380_000_000_000, "4.4 TB"),
        (7_300_000_000_000_000, "7.3 PB"),
    ],
)
def test_each_decimal_unit(n, text):
    assert human_bytes(n) == text


def test_units_step_by_1000_not_1024():
    assert human_bytes(1_000_000) == "1.0 MB", "1 MB is 1,000,000 bytes here, not 1,048,576"
    assert human_bytes(1_073_741_824) == "1.1 GB", "1,073,741,824 bytes is 1.07 GB in 1,000s"


@pytest.mark.parametrize("n, text", [(0, "0 B"), (1, "1 B"), (999, "999 B")])
def test_whole_bytes_below_1000(n, text):
    assert human_bytes(n) == text


def test_fractions_of_a_byte_are_rounded_to_the_nearest_byte():
    assert human_bytes(12.4) == "12 B"
    assert human_bytes(12.6) == "13 B", "12.6 bytes rounds to 13, not down to 12"
    assert human_bytes(0.4) == "0 B"


def test_one_decimal_from_1000_bytes_up():
    assert human_bytes(1_000) == "1.0 KB", "show one decimal even when it is 0"
    assert human_bytes(987_654) == "987.7 KB"
    assert human_bytes(1_234_567) == "1.2 MB"
    assert human_bytes(138_888.9) == "138.9 KB"


def test_a_value_that_rounds_to_1000_moves_up_a_unit():
    assert human_bytes(999_949) == "999.9 KB"
    assert human_bytes(999_950) == "1.0 MB", "999.95 KB would show as 1000.0 KB: use MB"
    assert human_bytes(999_950_000) == "1.0 GB"
    assert human_bytes(999.4) == "999 B"
    assert human_bytes(999.6) == "1.0 KB", "999.6 bytes would show as 1000 B: use KB"


def test_pb_is_the_largest_unit():
    assert human_bytes(10**18) == "1000.0 PB", "there is no unit above PB here"
    assert human_bytes(2_500_000_000_000_000_000) == "2500.0 PB"
    assert human_bytes(999_960_000_000_000_000) == "1000.0 PB"


@pytest.mark.parametrize("n", [-1, -0.5])
def test_a_negative_size_is_refused(n):
    with pytest.raises(ValueError):
        human_bytes(n)


def test_an_estimate_in_units():
    result = estimate(**HABITS)
    assert human_bytes(result.storage_per_year) == "4.4 TB"
    assert human_bytes(result.bandwidth) == "138.9 KB"
