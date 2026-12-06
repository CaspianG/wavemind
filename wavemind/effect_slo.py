"""Grade externally collected minute buckets; cannot authenticate a deployment."""

import argparse
import json
from pathlib import Path
import sys


FIELDS = {
    "minute",
    "attempted",
    "succeeded",
    "read_attempted",
    "read_ok",
    "read_le_50ms",
    "read_le_100ms",
    "resident_records",
    "tenancy_violations",
}


def grade(rows, *, start, days, qps, read_qps):
    """Grade a frozen mixed workload over a half-open window of UTC Unix minutes."""
    if (
        type(start) is not int
        or start < 0
        or type(days) is not int
        or days not in (30, 90)
        or type(qps) is not int
        or type(read_qps) is not int
        or not 0 < read_qps < qps
    ):
        raise ValueError(
            "Select 30 or 90 days, a UTC start minute, and integral offered rates "
            "with 0 < read_qps < qps (the remainder must be writes)"
        )
    total = days * 1440
    write_qps = qps - read_qps
    seen = set()
    good = at_load = requests = successes = timely = fast = violations = 0
    read_attempts = successful_reads = 0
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
        # Reads and writes partition *all* offered operations. Reconcile both
        # classes; aggregate counters alone can hide impossible write successes.
        writes = r["attempted"] - r["read_attempted"]
        write_ok = r["succeeded"] - r["read_ok"]
        if not (
            r["read_le_50ms"]
            <= r["read_le_100ms"]
            <= r["read_ok"]
            <= r["read_attempted"]
            and 0 <= write_ok <= writes
        ):
            raise ValueError("Inconsistent request counters")
        offered = (
            r["read_attempted"] >= 60 * read_qps
            and writes >= 60 * write_qps
            and r["resident_records"] >= 100_000_000
        )
        at_load += offered
        good += bool(
            offered
            and r["read_ok"]
            and write_ok
            and r["succeeded"] * 10000 >= r["attempted"] * 9999
        )
        requests += r["attempted"]
        successes += r["succeeded"]
        read_attempts += r["read_attempted"]
        successful_reads += r["read_ok"]
        fast += r["read_le_50ms"]
        timely += r["read_le_100ms"]
        violations += r["tenancy_violations"]
    # Missing observations get no successful minutes. Do not silently drop them
    # or infer that the system was up. Incomplete load has no qualifying verdict.
    complete = at_load == total
    p95 = complete and timely * 100 >= read_attempts * 95
    bad = total - good
    budget = total // 10000
    return dict(
        schema="wavemind.effect.load_window.v2",
        start_minute=start,
        days=days,
        offered_qps=qps,
        offered_read_qps=read_qps,
        offered_write_qps=write_qps,
        expected_minutes=total,
        missing_minutes=total - len(seen),
        good_minutes=good,
        bad_minutes=bad,
        max_bad_minutes=budget,
        at_load_minutes=at_load,
        load_window_complete=complete,
        availability=good / total,
        requests=requests,
        successes=successes,
        attempted_reads=read_attempts,
        successful_reads=successful_reads,
        attempted_writes=requests - read_attempts,
        successful_writes=successes - successful_reads,
        read_p95_at_most_50ms=complete and fast * 100 >= read_attempts * 95,
        read_p95_at_most_100ms=p95,
        tenancy_violations=violations,
        numeric_targets_met=bool(
            complete
            and bad <= budget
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
    parser.add_argument(
        "--qps", type=int, required=True, help="frozen total offered read + write QPS"
    )
    parser.add_argument(
        "--read-qps", type=int, required=True, help="frozen offered read QPS"
    )
    a = parser.parse_args(argv)
    try:
        with a.buckets.open(encoding="utf-8") as f:
            r = grade(
                (json.loads(s) for s in f),
                start=a.start_minute,
                days=a.days,
                qps=a.qps,
                read_qps=a.read_qps,
            )
        print(json.dumps(r, indent=2))
        return int(not r["numeric_targets_met"])
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
