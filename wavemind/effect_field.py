"""Offline field-pilot accounting. File consistency never authenticates a pilot."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

from .evaluation_statistics import paired_cluster_bootstrap


ARMS = ("control", "memory")
METRICS = ("success_rate", "minutes_per_task", "nonlabor_minor_per_success",
           "loaded_minor_per_success", "repeat_rate", "escalation_rate",
           "incidents_per_task", "override_rate")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def fields(obj, names):
    require(isinstance(obj, dict) and set(obj) == set(names.split()), "unexpected schema fields")


def load(raw):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate JSON property")
        return obj

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def ident(value, width=32):
    require(isinstance(value, str) and re.fullmatch(rf"[a-f0-9]{{{width}}}", value),
            "expected opaque lowercase hex identifier or digest")
    return value


def number(value):
    require(type(value) is int and 0 <= value <= 10**12, "invalid nonnegative integer")
    return value


def instant(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9]{4}(-[0-9]{2}){2}T[0-9]{2}(:[0-9]{2}){2}Z", value),
            "expected UTC timestamp with seconds and Z")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def month(start, offset):
    year, m = divmod(start.year * 12 + start.month - 1 + offset, 12)
    return start.replace(year=year, month=m+1)


def enrollment(plan, cutoff):
    fields(plan, "schema frozen start months currency orgs pairs slots")
    start, count = instant(plan["start"]), number(plan["months"])
    require(plan["schema"] == "field-plan-v1" and plan["currency"] in ("USD", "EUR", "RUB", "GBP"),
            "unsupported plan or accounting currency")
    require(start.day == 1 and not (start.hour or start.minute or start.second)
            and instant(plan["frozen"]) < start <= cutoff and 3 <= count <= 6, "invalid frozen calendar window")
    require(all(isinstance(plan[k], list) for k in ("orgs", "pairs", "slots")), "expected enrollment lists")
    periods = [month(start, m).strftime("%Y-%m") for m in range(count)]
    orgs, groups, consents, units, slots = set(), set(), set(), {}, {}
    for r in plan["orgs"]:
        fields(r, "org group consent_sha256")
        org, group, receipt = ident(r["org"]), ident(r["group"]), ident(r["consent_sha256"], 64)
        require(org not in orgs and group not in groups and receipt not in consents, "duplicate enrollment")
        orgs.add(org)
        groups.add(group)
        consents.add(receipt)
    require(len(orgs) >= 3, "need at least three distinct declared organizations and ownership groups")
    for p in plan["pairs"]:
        fields(p, "org control memory loaded_minor_per_hour")
        require(ident(p["org"]) in orgs and number(p["loaded_minor_per_hour"]) > 0, "invalid queue pair")
        for arm in ARMS:
            unit = ident(p[arm])
            require(unit not in units and unit not in orgs, "queue must be globally distinct")
            units[unit] = (p["org"], p["control"], arm, p["loaded_minor_per_hour"])
    require({u[0] for u in units.values()} == orgs, "organization without a matched queue pair")
    cells, tasks = set(), set()
    for r in plan["slots"]:
        fields(r, "slot task unit due")
        slot, unit, due = ident(r["slot"]), ident(r["unit"]), instant(r["due"])
        task = ident(r["task"])
        period = r["due"][:7]
        require(slot not in slots and task not in tasks and unit in units and period in periods,
                "invalid scheduled slot or repeated task assignment")
        slots[slot] = (unit, period, due, task)
        tasks.add(task)
        cells.add((unit, period))
    require(len(cells) == len(units)*count, "each queue needs scheduled work in every month")
    return start, month(start, count), orgs, units, slots


def observations(data, frozen, end, cutoff, orgs, units, slots):
    require(isinstance(data["withdrawals"], list) and isinstance(data["rows"], list), "expected outcome lists")
    withdrawals, rows = {}, {}
    for w in data["withdrawals"]:
        fields(w, "target at")
        target, at = ident(w["target"]), instant(w["at"])
        require((target in orgs or target in units) and target not in withdrawals
                and frozen <= at < end and at <= cutoff, "invalid withdrawal")
        withdrawals[target] = at
    for r in data["rows"]:
        fields(r, "slot task at success employee_minutes nonlabor_minor repeat escalated incidents override")
        slot, task, at = ident(r["slot"]), ident(r["task"]), instant(r["at"])
        require(slot in slots and slot not in rows, "unknown or reused slot")
        unit, period, due, assigned = slots[slot]
        require(task == assigned, "task does not match frozen assignment")
        require(r["at"][:7] == period and at <= min(due, cutoff), "outcome outside scheduled period or cutoff")
        require(all(k not in withdrawals or at < withdrawals[k] for k in (unit, units[unit][0])),
                "observation at or after withdrawal")
        require(all(type(r[k]) is bool for k in ("success", "escalated", "override"))
                and (r["repeat"] is None or type(r["repeat"]) is bool), "invalid outcome flag")
        number(r["incidents"])
        for k in ("employee_minutes", "nonlabor_minor"):
            if r[k] is not None:
                number(r[k])
        rows[slot] = r
    return withdrawals, rows


def summarize(entries):
    counts = Counter(state for state, _, _ in entries)
    obs = [(r, rate) for _, r, rate in entries if r is not None]
    n, planned = len(obs), len(entries)
    success = sum(r["success"] for r, _ in obs)
    elig = sum(r["repeat"] is not None for r, _ in obs)
    minutes = [r["employee_minutes"] for r, _ in obs if r["employee_minutes"] is not None]
    costs = [r["nonlabor_minor"] for r, _ in obs if r["nonlabor_minor"] is not None]
    loaded60 = sum(r["employee_minutes"]*rate for r, rate in obs if r["employee_minutes"] is not None)
    loaded = (loaded60 / 60 + sum(costs)) if len(minutes) == len(costs) == planned else None
    fee = sum(costs) if len(costs) == planned else None
    repeats = sum(r["repeat"] is True for r, _ in obs)
    esc, inc, over = (sum(r[k] for r, _ in obs) for k in ("escalated", "incidents", "override"))
    return dict(planned=planned, observed=n, missing=counts["missing"], dropout=counts["dropout"],
                pending=counts["pending"], successes=success, success_rate=success/n if n else None,
                minutes_measured=len(minutes), known_minutes=sum(minutes), known_nonlabor_minor=sum(costs),
                employee_minutes=sum(minutes) if len(minutes) == planned else None,
                minutes_per_task=sum(minutes)/planned if len(minutes) == planned else None,
                nonlabor_measured=len(costs), nonlabor_minor=fee, loaded_minor=loaded,
                nonlabor_minor_per_success=fee/success if fee is not None and success else None,
                loaded_minor_per_success=loaded/success if loaded is not None and success else None,
                repeat_opportunities=elig, repeats=repeats, repeat_rate=repeats/elig if elig else None,
                escalations=esc, escalation_rate=esc/n if n else None, incidents=inc,
                incidents_per_task=inc/n if n else None, overrides=over, override_rate=over/n if n else None)


def calculate(plan_raw, outcomes_raw, *, expected_plan_sha256, cutoff_utc):
    pin = hashlib.sha256(plan_raw).hexdigest()
    require(pin == ident(expected_plan_sha256, 64), "frozen plan byte digest mismatch")
    plan, data = load(plan_raw), load(outcomes_raw)
    fields(data, "schema plan_sha256 withdrawals rows")
    require(data["schema"] == "field-outcomes-v1" and data["plan_sha256"] == pin, "outcome plan mismatch")
    cutoff = instant(cutoff_utc)
    require(cutoff <= datetime.now(timezone.utc), "future cutoff is not observed time")
    _, end, orgs, units, slots = enrollment(plan, cutoff)
    withdrawals, rows = observations(data, instant(plan["frozen"]), end, cutoff, orgs, units, slots)
    by_cell, by_arm = defaultdict(list), defaultdict(list)
    for slot, (unit, period, due, _) in slots.items():
        org, pair, arm, rate = units[unit]
        if slot in rows:
            state = "observed"
        elif any(k in withdrawals and withdrawals[k] <= due for k in (org, unit)):
            state = "dropout"
        else:
            state = "pending" if due > cutoff else "missing"
        entry = (state, rows.get(slot), rate)
        by_cell[org, pair, period, arm, unit].append(entry)
        by_arm[arm].append(entry)
    cells, matched = [], defaultdict(dict)
    for (org, pair, period, arm, unit), entries in sorted(by_cell.items()):
        summary = summarize(entries)
        cells.append(dict(org=org, pair=pair, period=period, arm=arm, unit=unit, **summary))
        matched[org, pair, period][arm] = summary
    status = "interim" if cutoff < end else ("gaps" if len(rows) < len(slots) or withdrawals else "accounted")
    paired = {}
    for metric in METRICS:
        pairs = [{"org": org, **{a: values[a][metric] for a in ARMS}}
                 for (org, _, _), values in matched.items()]
        paired[metric] = (paired_cluster_bootstrap(pairs, cluster_key="org", baseline_key="control",
                          treatment_key="memory") if status == "accounted"
                          and all(p[a] is not None for p in pairs for a in ARMS) else None)
    arms = {a: summarize(by_arm[a]) for a in ARMS}
    checks = dict(calendar_elapsed=cutoff >= end, all_slots_observed=len(rows) == len(slots),
                  all_costs_measured=all(s["loaded_minor"] is not None for s in arms.values()),
                  withdrawal_recorded=bool(withdrawals), incident_review_required=any(s["incidents"] for s in arms.values()))
    return dict(file_status=status, file_checks=checks, external_admitted=False, plan_sha256=pin,
                outcomes_sha256=hashlib.sha256(outcomes_raw).hexdigest(), cutoff_utc=cutoff_utc,
                window_end=end.strftime("%Y-%m-%dT%H:%M:%SZ"), declared_orgs=len(orgs),
                currency=plan["currency"], withdrawn_targets=sorted(withdrawals), cells=cells,
                arms=arms, paired=paired)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("outcomes", type=Path)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--cutoff-utc", required=True)
    args = parser.parse_args(argv)
    try:
        report = calculate(args.plan.read_bytes(), args.outcomes.read_bytes(),
                           expected_plan_sha256=args.plan_sha256, cutoff_utc=args.cutoff_utc)
    except (ValueError, OSError) as exc:
        print(f"Invalid field input: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, allow_nan=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
