import pytest

from wavemind.effect_slo import grade


def minutes(n=60):
    return [
        dict(
            minute=i,
            attempted=600,
            succeeded=600,
            read_ok=550,
            read_le_50ms=520,
            read_le_100ms=550,
            resident_records=100_000_000,
            tenancy_violations=0,
        )
        for i in range(n)
    ]


def test_missing_minute_is_unavailability_not_success():
    rows = minutes()
    del rows[4]
    r = grade(rows, start=0, days=30, qps=10)
    assert r["good_minutes"] == 59 and r["missing_minutes"] == 43200 - 59
    assert r["availability"] < 0.01 and not r["numeric_targets_met"]
    assert r["external_admission"] is False


def test_service_denials_and_p95_are_counted_and_load_measured():
    rows = minutes(30 * 1440)
    ok = grade(rows, start=0, days=30, qps=10)
    assert ok["numeric_targets_met"] and not ok["external_admission"]
    for r in rows[:3000]:
        r.update(succeeded=580, read_le_100ms=0, read_le_50ms=0)
    rows[-1]["tenancy_violations"] = 1
    bad = grade(rows, start=0, days=30, qps=10)
    assert not bad["numeric_targets_met"] and not bad["read_p95_at_most_100ms"]
    with pytest.raises(ValueError):
        grade(rows + [rows[-1]], start=0, days=30, qps=10)
