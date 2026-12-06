"""Offline EP-1 inventory lint. Does not read tasks, score answers or admit a run."""

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path


DOMAINS = ("programming", "analytics", "support", "business_process")
PER_DOMAIN = {"dev": 50, "final": 2500}
FIELDS = (
    "split", "task_id", "domain", "origin", "org_group", "repo_group",
    "process_group", "event_utc", "unit_sha256", "provenance_sha256", "rights_sha256",
)


def utc(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise ValueError("use UTC seconds, YYYY-MM-DDTHH:MM:SSZ")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")


def check(raw, cutoff_utc):
    cutoff = utc(cutoff_utc)
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if rows.fieldnames != list(FIELDS):
        raise ValueError("unexpected CSV header/order")
    counts = Counter()
    ids, units, groups = set(), set(), {}
    for row in rows:
        def reject(message):
            raise ValueError(f"line {rows.line_num}: {message}")

        if None in row or not all(v and v == v.strip() for v in row.values()):
            reject("missing, padded or extra field")
        split, domain = row["split"], row["domain"]
        if split not in PER_DOMAIN or domain not in DOMAINS:
            reject("unknown split/domain")
        if row["origin"] not in {"synthetic_development", "invented_fixture_not_final", "licensed_field"}:
            reject("unknown origin")
        if split == "final" and row["origin"] != "licensed_field":
            reject("development fixture is not a final source")
        if (utc(row["event_utc"]) > cutoff) != (split == "final"):
            reject("event on wrong side of cutoff")
        for field in ("unit_sha256", "provenance_sha256", "rights_sha256"):
            if not re.fullmatch(r"[a-f0-9]{64}", row[field]):
                reject(f"invalid {field}")
        if row["task_id"] in ids or row["unit_sha256"] in units:
            reject("duplicate task ID or normalized task fingerprint")
        ids.add(row["task_id"])
        units.add(row["unit_sha256"])
        for field in ("org_group", "repo_group", "process_group"):
            value = row[field]
            if value == "-":
                if field != "repo_group" or domain == "programming":
                    reject(f"{field} cannot be absent")
                continue
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,95}", value) or value in {
                "unknown", "none", "tbd", "unspecified",
            }:
                reject(f"invalid or unknown {field} pseudonym")
            if groups.setdefault((field, value), split) != split:
                reject(f"cross-split overlap in {field}")
        counts[split, domain] += 1
    expected = {(s, d): n for s, n in PER_DOMAIN.items() for d in DOMAINS}
    if counts != expected:
        raise ValueError("expected exactly 50 dev and 2500 final tasks in each domain")
    return {"check": "metadata_only", "final_admitted": False, "cutoff_utc": cutoff_utc,
            "inventory_sha256": hashlib.sha256(raw).hexdigest(),
            "counts": {s: {d: counts[s, d] for d in DOMAINS} for s in PER_DOMAIN}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("--cutoff-utc", required=True)
    args = parser.parse_args()
    try:
        result = check(args.inventory.read_bytes(), args.cutoff_utc)
    except (ValueError, OSError, csv.Error) as exc:
        print(f"blocked: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
