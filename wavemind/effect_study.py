"""Offline admission checks and optional analyses of investigator-supplied trials."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import mean
import sys
import unicodedata
from urllib.parse import urlsplit

from .evaluation_statistics import holm_adjust, paired_cluster_bootstrap


DOMAINS = ("programming", "analytics", "support", "business_process")
_PER_DOMAIN = {"dev": 50, "final": 2500}
_ORIGINS = ("licensed_field", "invented_fixture_not_final", "synthetic_development")
_TASK = {"id", "domain", "prompt"}
_PROVENANCE = {
    "origin", "task", "task_sha256", "organization", "repository", "process",
    "source_ref", "source_time", "source_text", "source_sha256", "license", "license_ref",
    "rights_holder", "license_text", "license_sha256", "permitted_for_evaluation",
}


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def checksum(value):
    """SHA-256 of sorted, compact, ASCII-escaped UTF-8 JSON (not file bytes)."""
    return _sha(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False))


def _fields(obj, keys, label):
    if not isinstance(obj, dict) or set(obj) != keys:
        raise ValueError(f"{label}: missing or unsupported fields")


def _string(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"expected nonempty text for {label}")
    return value


def _norm(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _digest(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ValueError("invalid lowercase SHA-256 checksum")
    return value


def _pinned(obj, pin, label):
    if _digest(pin) != checksum(obj):
        raise ValueError(f"{label} checksum mismatch")


def _instant(value):
    value = _string(value, "timestamp")
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)", value):
        raise ValueError("timestamp requires an explicit ISO 8601 date, time and offset")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _records(obj, label):
    records = obj["records"]
    if not isinstance(records, list) or not records:
        raise ValueError(f"{label} requires a nonempty records array")
    return records


def _quota_met(counts, split):
    return dict(counts) == dict.fromkeys(DOMAINS, _PER_DOMAIN[split])


def _locator(value):
    uri = urlsplit(value)
    if any(c.isspace() for c in value):
        return False
    namespace, _, identifier = uri.path.partition(":")
    return ((uri.scheme == "https" and bool(uri.hostname))
            or (uri.scheme == "urn" and bool(namespace and identifier)))


def _inventory(bundle, split, problems):
    _fields(bundle, {"split", "records"}, split)
    if bundle["split"] != split:
        raise ValueError(f"expected {split} split")
    axes = defaultdict(set)
    domains, times = Counter(), []
    for row in _records(bundle, split):
        _fields(row, _PROVENANCE, "record")
        task = row["task"]
        _fields(task, _TASK, "public task")
        for field in _TASK:
            _string(task[field], field)
        if task["domain"] not in DOMAINS or row["origin"] not in _ORIGINS:
            raise ValueError("unknown domain or record origin")
        if split == "final" and row["origin"] != "licensed_field":
            problems.add("non_field_final_record")
        if _digest(row["task_sha256"]) != checksum(task):
            problems.add("task_checksum")
        source_hash = _digest(row["source_sha256"])
        source_text = _string(row["source_text"], "source_text")
        if source_hash != _sha(source_text):
            problems.add("source_checksum")
        if _digest(row["license_sha256"]) != _sha(_string(row["license_text"], "license_text")):
            problems.add("license_checksum")
        if type(row["permitted_for_evaluation"]) is not bool:
            raise ValueError("permission must be boolean")
        if not row["permitted_for_evaluation"]:
            problems.add("license_permission")
        for field in ("license", "license_ref", "rights_holder", "organization", "repository",
                      "process", "source_ref"):
            value = _norm(_string(row[field], field))
            if value in {"unknown", "none", "n/a", "tbd", "unlicensed", "unspecified"}:
                problems.add("missing_" + field)
            if field in {"source_ref", "license_ref"} and not _locator(row[field]):
                problems.add("invalid_" + field)
            if field in {"organization", "repository", "process"}:
                axes[field].add(value)
        for field, value in (("id", _norm(task["id"])), ("prompt", _norm(task["prompt"])),
                             ("source_ref", _norm(row["source_ref"])),
                             ("source_text", _sha(_norm(source_text))),
                             ("source_sha256", source_hash)):
            if value in axes[field]:
                problems.add(f"duplicate_{split}_{field}")
            axes[field].add(value)
        domains[task["domain"]] += 1
        times.append(_instant(row["source_time"]))
    return axes, domains, (min(times), max(times))


def _withheld_overlap(withheld, pin, inventories, problems):
    if withheld is None:
        if pin is not None:
            raise ValueError("withheld checksum without evidence")
        return "unchecked"
    _pinned(withheld, pin, "withheld")
    _fields(withheld, {"records"}, "withheld inventory")
    fields = ("id", "prompt", "source")
    known = {f: set() for f in fields}
    for axes, _, _ in inventories.values():
        for field in ("id", "prompt"):
            known[field].update(map(_sha, axes[field]))
        known["source"].update(axes["source_sha256"])
    matched = False
    for row in _records(withheld, "withheld"):
        _fields(row, {k + "_sha256" for k in fields}, "withheld fingerprint")
        for field in fields:
            if _digest(row[field + "_sha256"]) in known[field]:
                problems.add("overlap_withheld_" + field)
                matched = True
    return "match" if matched else ("no_match_in_supplied_inventory" if len(inventories) == 2 else "unchecked")


def validate_dataset(dev=None, final=None, *, dev_sha256=None, final_sha256=None,
                     withheld=None, withheld_sha256=None):
    """Check supplied records and pins only. No path, URL, verifier or model is opened."""
    problems, inventories = set(), {}
    for split, bundle, pin in (("dev", dev, dev_sha256), ("final", final, final_sha256)):
        if bundle is None:
            if pin is not None:
                raise ValueError(f"{split} checksum without data")
            problems.add("missing_" + split)
        else:
            _pinned(bundle, pin, split)
            inventories[split] = _inventory(bundle, split, problems)
            if not _quota_met(inventories[split][1], split):
                problems.add(f"{split}_domain_quotas")
    if len(inventories) == 2:
        dev_axes, _, dev_times = inventories["dev"]
        final_axes, _, final_times = inventories["final"]
        for axis in dev_axes:
            if not dev_axes[axis].isdisjoint(final_axes[axis]):
                problems.add("overlap_" + axis)
        if dev_times[1] >= final_times[0]:
            problems.add("non_forward_time_split")
    overlap = _withheld_overlap(withheld, withheld_sha256, inventories, problems)
    if overlap == "unchecked":
        problems.add("withheld_unchecked")
    return {
        "status": "unchecked" if len(inventories) < 2 else ("not_admitted" if problems else "admitted"),
        "admitted": not problems, "required_per_domain": dict.fromkeys(DOMAINS, _PER_DOMAIN["final"]),
        "required_dev_per_domain": dict.fromkeys(DOMAINS, _PER_DOMAIN["dev"]),
        "domain_counts": {k: dict(v[1]) for k, v in inventories.items()},
        "pins": {"dev": dev_sha256, "final": final_sha256, "withheld": withheld_sha256},
        "withheld_overlap": overlap, "problems": sorted(problems),
        "scope": "structural checks on supplied evidence; no semantic, legal or experiment verification",
    }


_ARMS = {"temporal": ("growing", "frozen", "reset"), "transfer": ("inherited", "fresh")}
_TRIAL_FIELDS = {
    "cluster", "checkpoint", "task_id", "task_sha256", "arm", "state_sha256",
    "model_sha256", "protocol_sha256", "evaluated_at", "status", "success", "cost_usd",
}


def _snapshots(plan, temporal):
    states = plan["snapshots"]
    empty = _digest(plan["empty_state_sha256"])
    if not isinstance(states, dict) or not states:
        raise ValueError("specify independent study clusters")
    checkpoints = None
    windows = {}
    for cluster, series in states.items():
        _string(cluster, "cluster")
        if not isinstance(series, list) or not (len(series) >= 2 if temporal else len(series) == 1):
            raise ValueError("temporal needs at least two checkpoints; transfer needs one handoff")
        if checkpoints is not None and len(series) != checkpoints:
            raise ValueError("use the same checkpoint grid in all trajectories")
        checkpoints = len(series)
        seen, previous_episodes, dates = set(), -1, []
        for snapshot in series:
            _fields(snapshot, {"state_sha256", "episodes", "created_at"}, "snapshot")
            state = _digest(snapshot["state_sha256"])
            episodes = snapshot["episodes"]
            date = _instant(snapshot["created_at"])
            if (type(episodes) is not int or episodes <= previous_episodes or state in seen
                    or (episodes == 0) != (state == empty) or (not temporal and not episodes)
                    or (dates and date <= dates[-1])):
                raise ValueError("invalid or non-growing chronological snapshot history")
            previous_episodes = episodes
            seen.add(state)
            dates.append(date)
        windows[cluster] = dates
    return windows, checkpoints


def _schedule(plan):
    if not isinstance(plan, dict) or plan.get("mode") not in _ARMS:
        raise ValueError("select temporal or transfer analysis")
    temporal = plan["mode"] == "temporal"
    fields = {"mode", "label", "model_sha256", "protocol_sha256", "empty_state_sha256",
              "snapshots", "tasks"}
    _fields(plan, fields if temporal else fields | {"predecessor_model_sha256"}, "study plan")
    _digest(plan["model_sha256"])
    _digest(plan["protocol_sha256"])
    if not temporal and _digest(plan["predecessor_model_sha256"]) == plan["model_sha256"]:
        raise ValueError("predecessor and successor must be different pinned models")
    if plan["label"] not in ("invented_fixture_not_final", "development", "investigator_study"):
        raise ValueError("unsupported study label")
    windows, checkpoints = _snapshots(plan, temporal)
    if not isinstance(plan["tasks"], list):
        raise ValueError("expected planned task array")
    tasks, identities, by_hash, fresh_cells = {}, {}, {}, set()
    for task in plan["tasks"]:
        _fields(task, {"cluster", "checkpoint", "task_id", "task_sha256", "kind"}, "planned task")
        cluster, step = _string(task["cluster"], "cluster"), task["checkpoint"]
        tid, digest = _string(task["task_id"], "task_id"), _digest(task["task_sha256"])
        if cluster not in windows or type(step) is not int or not 0 <= step < checkpoints:
            raise ValueError("task outside declared cluster/checkpoint grid")
        key = (cluster, step, tid)
        if key in tasks or task["kind"] not in ("fresh", "regression"):
            raise ValueError("duplicate or unknown planned task kind")
        if identities.setdefault(tid, (cluster, digest)) != (cluster, digest):
            raise ValueError("task id reused across trajectories or with changed input")
        if by_hash.setdefault(digest, tid) != tid:
            raise ValueError("same task input supplied under multiple ids")
        tasks[key] = task
    seen = set()
    for (cluster, step, tid), task in sorted(tasks.items()):
        if task["kind"] == "fresh":
            if tid in seen:
                raise ValueError("fresh probe already seen in an earlier checkpoint")
            fresh_cells.add((cluster, step))
        seen.add(tid)
    if len(fresh_cells) != len(windows) * checkpoints:
        raise ValueError("plan fresh probes in every cluster at every checkpoint")
    return tasks, windows, checkpoints


def _expected_state(plan, cluster, step, arm):
    if arm in ("fresh", "reset"):
        return plan["empty_state_sha256"]
    return plan["snapshots"][cluster][0 if arm == "frozen" else step]["state_sha256"]


def _observations(plan, rows, tasks, windows, arms):
    indexed = {}
    required = _TRIAL_FIELDS
    if plan["mode"] == "transfer":
        required = required | {"handoff_from_sha256"}
    meters = {"input_tokens", "output_tokens", "latency_ms"}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("expected trial object")
        _fields(row, required | (meters & row.keys()), "trial")
        cluster, step, tid = row["cluster"], row["checkpoint"], row["task_id"]
        key = (cluster, step, tid)
        arm, status = row["arm"], row["status"]
        if (type(step) is not int or key not in tasks or arm not in arms
                or (*key, arm) in indexed):
            raise ValueError("unexpected or duplicate trial cell")
        if (row["task_sha256"] != tasks[key]["task_sha256"]
                or row["model_sha256"] != plan["model_sha256"]
                or row["protocol_sha256"] != plan["protocol_sha256"]
                or row["state_sha256"] != _expected_state(plan, cluster, step, arm)):
            raise ValueError("trial does not match planned task, pinned model/protocol or arm state")
        if plan["mode"] == "transfer":
            expected = plan["predecessor_model_sha256"] if arm == "inherited" else None
            if row["handoff_from_sha256"] != expected:
                raise ValueError("trial does not match planned predecessor for this successor")
        cost = row["cost_usd"]
        if cost is not None and (type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0):
            raise ValueError("cost must be finite nonnegative USD or null")
        for field in meters & row.keys():
            value = row[field]
            if value is not None and (
                status == "unexecuted" or type(value) not in (int, float)
                or not math.isfinite(value) or value < 0
                or (field.endswith("tokens") and type(value) is not int)
            ):
                raise ValueError(f"invalid trial metering: {field}")
        if status == "unexecuted":
            if any(row[k] is not None for k in ("success", "evaluated_at", "cost_usd")):
                raise ValueError("unexecuted cell cannot claim an outcome, timestamp or cost")
        elif status in ("ok", "error"):
            if type(row["success"]) is not bool or (status == "error" and row["success"]):
                raise ValueError("executions require boolean success; an error is unsuccessful")
            when = _instant(row["evaluated_at"])
            dates = windows[cluster]
            if when <= dates[step] or (step + 1 < len(dates) and when >= dates[step + 1]):
                raise ValueError("trial timestamp outside its chronological snapshot window")
        else:
            raise ValueError("unknown trial status")
        indexed[(*key, arm)] = row
    return indexed


def _block(pairs, planned):
    gaps = defaultdict(list)
    costs = []
    wins = losses = 0
    for treatment, control in pairs:
        delta = int(treatment["success"]) - int(control["success"])
        gaps[treatment["cluster"]].append(delta)
        wins += delta > 0
        losses += delta < 0
        if treatment["cost_usd"] is not None and control["cost_usd"] is not None:
            costs.append(treatment["cost_usd"] - control["cost_usd"])
    means = {k: mean(v) for k, v in gaps.items()}
    return {
        "planned": planned, "paired": len(pairs), "clusters_paired": len(gaps),
        "wins": wins, "losses": losses, "ties": len(pairs) - wins - losses,
        "mean_paired_gap": mean(means.values()) if means else None,
        "metered_pairs": len(costs), "mean_paired_cost_delta_usd": mean(costs) if costs else None,
    }, means


def _sign_test(changes):
    """Exact two-sided cluster sign test, conditional on non-ties."""
    wins = sum(d > 0 for d in changes)
    losses = sum(d < 0 for d in changes)
    n = wins + losses
    # Accumulate the smaller binomial tail without factorials or float overflow.
    term = total = 1
    for i in range(1, min(wins, losses) + 1):
        term = term * (n - i + 1) // i
        total += term
    return min(1.0, (2 * total) / (1 << n))


def _comparison(tasks, indexed, windows, checkpoints, arms, *, repeats, seed, temporal):
    treatment, control = arms
    paired = defaultdict(list)
    planned = Counter()
    for key, task in tasks.items():
        cell = (task["checkpoint"], task["kind"])
        planned[cell] += 1
        pair = [indexed.get((*key, arm)) for arm in (treatment, control)]
        if all(r is not None and r["status"] != "unexecuted" for r in pair):
            paired[cell].append(pair)
    curve, fresh_means = [], []
    covered = True
    for step in range(checkpoints):
        point = {"checkpoint": step}
        for kind in ("fresh", "regression"):
            key = (step, kind)
            point[kind], means = _block(paired[key], planned[key])
            if kind == "fresh":
                covered &= len(paired[key]) == planned[key]
                fresh_means.append(means)
        curve.append(point)
    start, end = fresh_means[0], fresh_means[-1]
    paired_clusters = [
        {"cluster": k, "baseline": start[k] if temporal else 0.0, "treatment": end[k]}
        for k in sorted(start.keys() & end.keys())
    ]
    changes = {r["cluster"]: r["treatment"] - r["baseline"] for r in paired_clusters}
    slopes = []
    if temporal and covered:
        # Descriptive OLS slope per trajectory; a long trajectory is not extra replicates.
        for cluster, dates in windows.items():
            x = [(d - dates[0]).total_seconds() / 86400 for d in dates]
            y = [point[cluster] for point in fresh_means]
            xbar, ybar = mean(x), mean(y)
            slopes.append(sum((t - xbar) * (v - ybar) for t, v in zip(x, y))
                          / sum((t - xbar) ** 2 for t in x))
    interval = p = None
    if covered and len(changes) >= 2:
        interval = paired_cluster_bootstrap(paired_clusters, cluster_key="cluster", baseline_key="baseline",
                                            treatment_key="treatment", repeats=repeats, seed=seed,
                                            confidence_level=0.975 if temporal else 0.95)
        p = _sign_test(changes.values())
    observed = mean(changes.values()) if changes else None
    return {
        "treatment": treatment, "control": control, "checkpoints": curve,
        "fresh_coverage_complete": covered, "observed_cluster_changes": changes,
        "mean_change": observed if covered else None, "observed_mean_change": observed,
        "inference_status": ("incomplete_fresh_coverage" if not covered else
                             "insufficient_independent_clusters" if interval is None else "estimated"),
        "observed_gap_slope_per_day": mean(slopes) if slopes else None,
        "interval": interval, "p_two_sided": p, "holm_p": None,
    }


def analyze_trials(plan, rows, *, repeats=2000, seed=17, plan_sha256=None):
    """Analyze a frozen schedule and raw probe rows. Never runs, tunes or admits a model."""
    if type(repeats) is not int or repeats < 100 or type(seed) is not int:
        raise ValueError("specify >=100 integer bootstrap repeats and an integer seed")
    if plan_sha256 is not None:
        _pinned(plan, plan_sha256, "plan")
    tasks, windows, checkpoints = _schedule(plan)
    rows = list(rows)
    arms = _ARMS[plan["mode"]]
    indexed = _observations(plan, rows, tasks, windows, arms)
    missing = [{"cluster": c, "checkpoint": s, "task_id": t, "arm": a}
               for c, s, t in sorted(tasks) for a in arms if (c, s, t, a) not in indexed]
    statuses = Counter(r["status"] for r in rows)
    comparisons = {
        control: _comparison(tasks, indexed, windows, checkpoints, (arms[0], control), repeats=repeats,
                             seed=seed, temporal=plan["mode"] == "temporal")
        for control in arms[1:]
    }
    # Keep unavailable tests in the declared family, but never publish a fabricated p-value.
    adjusted = holm_adjust([v["p_two_sided"] if v["p_two_sided"] is not None else 1.0
                            for v in comparisons.values()])
    for comparison, p in zip(comparisons.values(), adjusted):
        if comparison["p_two_sided"] is not None:
            comparison["holm_p"] = p
    costs = {}
    for arm in arms:
        known = [r["cost_usd"] for r in rows if r["arm"] == arm and r["cost_usd"] is not None]
        costs[arm] = {"known_usd": sum(known) if known else None, "metered": len(known),
                      "planned": len(tasks)}
    return {
        "status": "incomplete" if missing or statuses["unexecuted"] else "observed",
        "mode": plan["mode"], "label": plan["label"], "plan_sha256": checksum(plan),
        "rows_sha256": checksum(rows), "model_sha256": plan["model_sha256"],
        "protocol_sha256": plan["protocol_sha256"],
        "estimand": ("change in paired fresh-task success gap, last minus first checkpoint"
                     if plan["mode"] == "temporal" else "paired successor fresh-task success gap"),
        "coverage": {"planned": len(tasks) * len(arms), "observed_rows": len(rows),
                     "statuses": dict(statuses), "missing": missing},
        "costs": costs, "comparisons": comparisons, "rows": rows,
    }


def _json(text):
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("duplicate JSON object key")
            obj[key] = value
        return obj

    def nonfinite(_):
        raise ValueError("nonfinite JSON number")

    return json.loads(text, object_pairs_hook=unique, parse_constant=nonfinite)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, prog="python -m wavemind.effect_study")
    commands = parser.add_subparsers(dest="command", required=True)
    admit = commands.add_parser("admit", help="structural admission from pinned local evidence")
    for name in ("dev", "final", "withheld"):
        admit.add_argument("--" + name, type=Path, help=f"investigator-supplied {name} JSON")
        admit.add_argument("--" + name + "-sha256", help="independently recorded canonical JSON checksum")
    analyze = commands.add_parser("analyze", help="analyze a dated probe schedule and raw paired trials")
    analyze.add_argument("--plan", type=Path, required=True)
    analyze.add_argument("--plan-sha256", help="check the previously recorded canonical plan checksum")
    analyze.add_argument("--rows", type=Path, required=True, help="one JSON object per line")
    analyze.add_argument("--repeats", type=int, default=2000)
    analyze.add_argument("--seed", type=int, default=17)
    args = parser.parse_args(argv)
    try:
        if args.command == "admit":
            inputs = {}
            for name in ("dev", "final", "withheld"):
                path = getattr(args, name)
                inputs[name] = _json(path.read_text("utf-8-sig")) if path else None
                inputs[name + "_sha256"] = getattr(args, name + "_sha256")
            report = validate_dataset(**inputs)
            code = int(not report["admitted"])
        else:
            plan = _json(args.plan.read_text("utf-8-sig"))
            with args.rows.open(encoding="utf-8-sig") as file:
                report = analyze_trials(plan, (_json(line) for line in file), repeats=args.repeats,
                                        seed=args.seed, plan_sha256=args.plan_sha256)
            code = int(report["status"] == "incomplete")
        print(json.dumps(report, indent=2, allow_nan=False))
        return code
    except (OSError, ValueError, TypeError, OverflowError) as error:
        print(f"Study validation error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
