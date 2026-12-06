import pytest

from wavemind.effect_slo import grade, main


START = 123456
MIX = {"qps": 10, "read_qps": 9}
HEALTHY = dict(
    attempted=600,
    succeeded=600,
    read_attempted=540,
    read_ok=540,
    read_le_50ms=512,
    read_le_100ms=540,
    resident_records=100_000_000,
    tenancy_violations=0,
)


def minutes(n, **overrides):
    row = HEALTHY | overrides
    return (dict(row, minute=START + i) for i in range(n))


def test_missing_minute_is_not_a_latency_or_uptime_pass():
    r = grade(minutes(59), start=START, days=30, **MIX)
    assert r["good_minutes"] == r["at_load_minutes"] == 59
    assert r["missing_minutes"] == 43200 - 59
    assert r["availability"] < 0.01
    assert not r["read_p95_at_most_100ms"] and not r["numeric_targets_met"]
    assert not r["external_admission"]


@pytest.mark.parametrize("reads", [1, 541, 600])
def test_total_qps_does_not_replace_either_side_of_frozen_mix(reads):
    rows = minutes(
        30 * 1440,
        read_attempted=reads,
        read_ok=reads,
        read_le_50ms=reads,
        read_le_100ms=reads,
    )
    r = grade(rows, start=START, days=30, **MIX)
    assert r["at_load_minutes"] == r["good_minutes"] == 0
    assert not r["read_p95_at_most_50ms"] and not r["numeric_targets_met"]


def test_failed_reads_do_not_reduce_offered_load_or_disappear_from_latency():
    # All writes succeed; fewer than 95% of attempted reads return, all of them fast.
    r = grade(
        minutes(43200, succeeded=564, read_ok=504, read_le_50ms=504, read_le_100ms=504),
        start=START,
        days=30,
        **MIX,
    )
    assert r["at_load_minutes"] == 43200 and r["good_minutes"] == 0
    assert r["attempted_reads"] == 540 * 43200 and r["successful_reads"] == 504 * 43200
    assert r["attempted_writes"] == r["successful_writes"] == 60 * 43200
    assert not r["read_p95_at_most_100ms"] and not r["numeric_targets_met"]


@pytest.mark.parametrize("failed,read_qps", [("reads", 1), ("writes", 9999)])
def test_total_operation_class_outage_is_not_a_good_minute(failed, read_qps):
    # Aggregate 99.99% would hide a complete outage of the low-volume operation.
    reads = read_qps * 60
    ok = 0 if failed == "reads" else reads
    r = grade(
        minutes(
            1,
            attempted=600000,
            succeeded=599940,
            read_attempted=reads,
            read_ok=ok,
            read_le_50ms=ok,
            read_le_100ms=ok,
        ),
        start=START,
        days=30,
        qps=10000,
        read_qps=read_qps,
    )
    assert r["at_load_minutes"] == 1 and r["good_minutes"] == 0


@pytest.mark.parametrize("days,budget", [(30, 4), (90, 12)])
@pytest.mark.parametrize("over_budget", [False, True])
def test_exact_whole_minute_error_budget_with_attempts_through_outage(
    days, budget, over_budget
):
    n = days * 1440
    bad = budget + int(over_budget)

    def rows():
        for i, row in enumerate(minutes(n)):
            if i < bad:
                row.update(succeeded=0, read_ok=0, read_le_50ms=0, read_le_100ms=0)
            yield row

    r = grade(rows(), start=START, days=days, **MIX)
    assert r["at_load_minutes"] == n and r["good_minutes"] == n - bad
    assert r["max_bad_minutes"] == budget and r["bad_minutes"] == bad
    assert r["numeric_targets_met"] is (not over_budget)
    assert r["read_p95_at_most_100ms"] and not r["read_p95_at_most_50ms"]
    assert not r["external_admission"]


@pytest.mark.parametrize(
    "changes",
    [
        {"read_attempted": 601},
        {"read_attempted": 539},
        {"succeeded": 599, "read_ok": 538, "read_le_50ms": 538, "read_le_100ms": 538},
        {"read_le_100ms": 541},
        {"read_attempted": True},
        {"attempted": -1},
    ],
)
def test_counter_partition_rejects_impossible_measurements(changes):
    with pytest.raises(ValueError):
        grade(minutes(1, **changes), start=START, days=30, **MIX)


def test_old_bucket_or_missing_frozen_read_qps_is_not_upgraded():
    row = next(minutes(1))
    with pytest.raises(TypeError):
        grade([row], start=START, days=30, qps=10)
    del row["read_attempted"]
    with pytest.raises(ValueError):
        grade([row], start=START, days=30, **MIX)
    with pytest.raises(SystemExit) as exc:
        main(["unopened.jsonl", "--start-minute", "0", "--days", "30", "--qps", "10"])
    assert exc.value.code == 2


@pytest.mark.parametrize(
    "changes",
    [
        {"days": 30.0},
        {"days": 31},
        {"days": 89},
        {"read_qps": 0},
        {"read_qps": 10},
        {"read_qps": 11},
        {"read_qps": True},
        {"read_qps": 0.5},
        {"qps": True},
    ],
)
def test_invalid_window_or_non_mixed_load(changes):
    with pytest.raises(ValueError):
        grade([], **({"start": START, "days": 30, **MIX} | changes))


@pytest.mark.parametrize("second", [START, START - 1, START + 43200])
def test_no_duplicate_or_out_of_window_minutes(second):
    row = next(minutes(1))
    with pytest.raises(ValueError):
        grade([row, dict(row, minute=second)], start=START, days=30, **MIX)


def test_record_floor_and_tenancy_violation_still_gate():
    low = grade(minutes(1, resident_records=99_999_999), start=START, days=30, **MIX)
    assert low["at_load_minutes"] == 0
    rows = minutes(43200)

    def with_violation():
        yield dict(next(rows), tenancy_violations=1)
        yield from rows

    r = grade(with_violation(), start=START, days=30, **MIX)
    assert r["good_minutes"] == 43200 and not r["numeric_targets_met"]


@pytest.mark.parametrize("timely,passes", [(513, True), (512, False)])
def test_latency_gate_at_exact_95_percent_with_no_outages(timely, passes):
    r = grade(
        minutes(43200, read_le_50ms=timely, read_le_100ms=timely),
        start=START,
        days=30,
        **MIX,
    )
    assert r["good_minutes"] == 43200 and r["availability"] == 1
    assert r["read_p95_at_most_50ms"] is passes
    assert r["read_p95_at_most_100ms"] is passes and r["numeric_targets_met"] is passes
    assert (r["offered_qps"], r["offered_read_qps"], r["offered_write_qps"]) == (
        10,
        9,
        1,
    )


def test_passing_minute_budget_does_not_replace_request_success_gate():
    def rows():
        yield from minutes(43199)
        yield dict(
            HEALTHY,
            minute=START + 43199,
            attempted=3000,
            succeeded=0,
            read_attempted=2700,
            read_ok=0,
            read_le_50ms=0,
            read_le_100ms=0,
        )

    r = grade(rows(), start=START, days=30, **MIX)
    assert r["load_window_complete"] and r["bad_minutes"] == 1
    assert r["read_p95_at_most_100ms"] and not r["numeric_targets_met"]
