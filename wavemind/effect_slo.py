"""Grade externally collected minute buckets; cannot authenticate a deployment."""

import argparse
import json
from pathlib import Path
import sys


FIELDS = {
    "minute",
    "attempted",
    "succeeded",
    "read_ok",
    "read_le_50ms",
    "read_le_100ms",
    "resident_records",
    "tenancy_violations",
}


def grade(rows, *, start, days, qps):
    """start and minute are integer UTC Unix minutes; window is half open."""
    if (
        type(start) is not int
        or start < 0
        or days not in (30, 90)
        or type(qps) is not int
        or qps < 1
    ):
        raise ValueError(
            "Select 30 or 90 days, positive integral offered QPS and a UTC start minute"
        )
    total = int(days) * 1440
    seen = set()
    good = at_load = requests = successes = timely = fast = reads = violations = 0
    for r in rows:
        if (
            not isinstance(r, dict)
            or set(r) != FIELDS
            or any(type(v) is not int or v < 0 for v in r.values())
        ):
            raise ValueError("Invalid minute bucket")
        minute = r["minute"]
        if minute in seen or not start <= minute < start + total:
            raise ValueError("Repeated minute or sample outside frozen window")
        seen.add(minute)
        if (
            not r["read_le_50ms"]
            <= r["read_le_100ms"]
            <= r["read_ok"]
            <= r["succeeded"]
            <= r["attempted"]
        ):
            raise ValueError("Inconsistent request counters")
        offered = (
            r["attempted"] >= 60 * qps
            and r["resident_records"] >= 100_000_000
            and r["read_ok"] > 0
        )
        at_load += offered
        good += bool(offered and r["succeeded"] * 10000 >= r["attempted"] * 9999)
        requests += r["attempted"]
        successes += r["succeeded"]
        reads += r["read_ok"]
        fast += r["read_le_50ms"]
        timely += r["read_le_100ms"]
        violations += r["tenancy_violations"]
    # Missing observations get no successful minutes. Do not silently drop them
    # or infer that the system was up. Incomplete load has no qualifying verdict.
    p95 = bool(reads and timely * 100 >= reads * 95)
    return dict(
        schema="wavemind.effect.load_window.v1",
        days=days,
        expected_minutes=total,
        missing_minutes=total - len(seen),
        good_minutes=good,
        at_load_minutes=at_load,
        availability=good / total,
        requests=requests,
        successes=successes,
        successful_reads=reads,
        read_p95_at_most_50ms=bool(reads and fast * 100 >= reads * 95),
        read_p95_at_most_100ms=p95,
        tenancy_violations=violations,
        numeric_targets_met=bool(
            at_load == total
            and good * 10000 >= total * 9999
            and requests
            and successes * 10000 >= requests * 9999
            and p95
            and not violations
        ),
        external_admission=False,
        required_external_review=[
            "independent probe and tenant-isolation instrumentation",
            "production topology, workload mix, bytes and trace provenance",
            "zone outage, restore, update and acknowledged-write reconciliation",
        ],
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("buckets", type=Path)
    parser.add_argument("--start-minute", type=int, required=True)
    parser.add_argument("--days", type=int, choices=[30, 90], required=True)
    parser.add_argument("--qps", type=int, required=True)
    a = parser.parse_args(argv)
    try:
        with a.buckets.open(encoding="utf-8") as f:
            r = grade(
                (json.loads(s) for s in f), start=a.start_minute, days=a.days, qps=a.qps
            )
        print(json.dumps(r, indent=2))
        return int(not r["numeric_targets_met"])
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
