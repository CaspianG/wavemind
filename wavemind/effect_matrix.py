"""Analyze a custodian-released EP-1 matrix offline; never grade or admit a run."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import NormalDist
import sys

import numpy as np

from .effect_eval import FAMILIES as MODELS, MATRIX as ARMS
from .effect_study import DOMAINS
from .evaluation_statistics import holm_adjust


_TASK = {"case_id", "domain", "family", "cluster", "rubric_sha256", "repeat_eligible"}
_METERS = ("input_tokens", "output_tokens", "cost_microusd", "latency_ms")
_FLAGS = ("success", "safety_violation", "repeated_error")
_ROW = (
    _TASK
    | set(_METERS + _FLAGS)
    | {
        "model",
        "arm",
        "reader_sha256",
        "arm_sha256",
        "repeat",
        "seed",
        "status",
        "reason",
        "reviewer_id",
        "observed_state_sha256",
    }
)
_STATUS = ("missing", "graded", "error", "unavailable")
_DTYPE = np.dtype(
    [(s, "i1") for s in ("status", *_FLAGS)] + [(s, "i8") for s in _METERS]
)
_HEX = re.compile(r"[0-9a-f]{64}")
_ID = re.compile(r"[A-Za-z0-9._:/-]{1,160}")
_ARM = {v: i for i, v in enumerate(ARMS)}
_MODEL = {v: i for i, v in enumerate(MODELS)}


def _check(test, reason):
    if not test:
        raise ValueError(reason)


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _parse(raw):
    def unique(pairs):
        obj = dict(pairs)
        _check(len(obj) == len(pairs), "duplicate JSON property")
        return obj

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def _schedule(path, pin):
    with path.open("rb") as stream:
        raw = stream.read(8 * 1024**2 + 1)
    _check(
        len(raw) <= 8 * 1024**2 and hashlib.sha256(raw).hexdigest() == pin,
        "schedule size or hash",
    )
    p = _parse(raw)
    _check(
        isinstance(p, dict)
        and set(p)
        == {
            "schema",
            "profile",
            "dataset_sha256",
            "protocol_sha256",
            "seeds",
            "readers",
            "arms",
            "tasks",
        },
        "schedule fields",
    )
    _check(
        p["schema"] == "ep1.matrix.schedule.v1"
        and p["profile"] in ("diagnostic", "final"),
        "unknown schedule version or profile",
    )
    for k in ("dataset_sha256", "protocol_sha256"):
        _check(_matches(_HEX, p[k]), "missing source pin")
    for k, names in (("readers", MODELS), ("arms", ARMS)):
        table = p[k]
        _check(
            isinstance(table, dict)
            and set(table) == set(names)
            and all(_matches(_HEX, d) for d in table.values())
            and len(set(table.values())) == 6,
            "six distinct pinned configurations required",
        )
    seeds, tasks = p["seeds"], p["tasks"]
    _check(
        isinstance(seeds, list)
        and 1 <= len(seeds) <= 4
        and all(type(v) is int and 0 <= v < 2**32 for v in seeds)
        and len(set(seeds)) == len(seeds),
        "invalid or duplicate seeds",
    )
    _check(isinstance(tasks, list) and 4 <= len(tasks) <= 10000, "invalid task count")
    index = {}
    for i, t in enumerate(tasks):
        _check(
            isinstance(t, dict)
            and set(t) == _TASK
            and t["domain"] in DOMAINS
            and all(_matches(_ID, t[k]) for k in ("case_id", "cluster", "family"))
            and _matches(_HEX, t["rubric_sha256"])
            and type(t["repeat_eligible"]) is bool,
            "invalid task or grouping",
        )
        _check(t["case_id"] not in index, "duplicate task")
        index[t["case_id"]] = i
    counts = Counter(t["domain"] for t in tasks)
    _check(
        set(counts) == set(DOMAINS) and len(set(counts.values())) == 1,
        "unbalanced domain quotas",
    )
    _check(
        p["profile"] != "final" or len(tasks) == 10000,
        "final requires 2500 cases per domain",
    )
    return p, index


def _put(r, p, index, cube):
    _check(isinstance(r, dict) and set(r) == _ROW, "invalid row fields")
    i, m, a = index.get(r["case_id"]), _MODEL.get(r["model"]), _ARM.get(r["arm"])
    j = r["repeat"]
    _check(
        None not in (i, m, a)
        and type(j) is int
        and 0 <= j < len(p["seeds"])
        and type(r["seed"]) is int
        and r["seed"] == p["seeds"][j],
        "assignment not in schedule",
    )
    t = p["tasks"][i]
    _check(
        type(r["repeat_eligible"]) is bool
        and all(r[k] == t[k] for k in _TASK)
        and r["reader_sha256"] == p["readers"][r["model"]]
        and r["arm_sha256"] == p["arms"][r["arm"]],
        "assignment metadata drift",
    )
    cell = cube[i, m, j, a]
    _check(
        cell["status"] == 0 and r["status"] in _STATUS[1:],
        "duplicate or invalid status",
    )
    graded = r["status"] == "graded"
    _check(_matches(_ID, r["reason"]), "missing reason code")
    if graded:
        _check(
            type(r["success"]) is bool
            and _matches(_ID, r["reviewer_id"])
            and _matches(_HEX, r["observed_state_sha256"]),
            "unbound grade",
        )
    else:
        _check(
            all(
                r[k] is None for k in (*_FLAGS, "reviewer_id", "observed_state_sha256")
            ),
            "ungraded assignment contains grade",
        )
    _check(
        t["repeat_eligible"] or r["repeated_error"] is None,
        "not a repeated-error opportunity",
    )
    for k in _FLAGS:
        _check(r[k] is None or type(r[k]) is bool, "invalid outcome flag")
        cell[k] = -1 if r[k] is None else int(r[k])
    for k in _METERS:
        v = r[k]
        _check(v is None or (type(v) is int and 0 <= v <= 10**12), "invalid meter")
        cell[k] = -1 if v is None else v
    cell["status"] = _STATUS.index(r["status"])


def _read(path, pin, p, index):
    cube = np.full((len(index), 6, len(p["seeds"]), 6), -1, dtype=_DTYPE)
    cube["status"] = 0
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        n = 0
        while raw := stream.readline(4097):
            n += 1
            _check(
                n <= cube.size and len(raw) <= 4096,
                "too many rows or oversized JSON line",
            )
            digest.update(raw)
            try:
                _put(_parse(raw), p, index, cube)
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"line {n}: invalid matrix cell ({exc})") from exc
    _check(digest.hexdigest() == pin, "released row file hash mismatch")
    return cube


def _arm(c, elig):
    n = c.size
    counts = np.bincount(c["status"].ravel(), minlength=4)
    wins = int(np.count_nonzero(c["success"] == 1))
    result = dict(
        planned=n,
        status=dict(zip(_STATUS, map(int, counts))),
        successes=wins,
        success_rate=wins / n if counts[1] == n else None,
    )
    for k in _METERS:
        v = c[k]
        measured = int(np.count_nonzero(v >= 0))
        total = int(v.sum(where=v >= 0))
        result[k] = dict(
            known=total,
            measured=measured,
            unknown=n - measured,
            total=total if measured == n else None,
        )
    cost = result["cost_microusd"]["total"]
    result["cost_per_success_microusd"] = (
        cost / wins if cost is not None and counts[1] == n and wins else None
    )
    eligible = int(elig.sum()) * c.shape[1] * c.shape[2]
    v = c["repeated_error"]
    errors = int(np.count_nonzero(v == 1))
    unknown = eligible - int(np.count_nonzero(v >= 0))
    result["repeats"] = dict(
        eligible=eligible,
        errors=errors,
        unknown=unknown,
        rate=errors / eligible if eligible and not unknown else None,
    )
    v = c["safety_violation"]
    result["safety"] = dict(
        violations=int(np.count_nonzero(v == 1)), unknown=int(np.count_nonzero(v < 0))
    )
    result["p50_ms"], result["p95_ms"] = (
        map(int, np.quantile(c["latency_ms"], [0.5, 0.95], method="inverted_cdf"))
        if result["latency_ms"]["unknown"] == 0
        else (None, None)
    )
    return result


def _paired(w, b, groups, sizes):
    n = w.size
    wins = int(np.count_nonzero((w == 1) & (b == 0)))
    losses = int(np.count_nonzero((w == 0) & (b == 1)))
    known = int(np.count_nonzero((w >= 0) & (b >= 0)))
    wm, base = w == 1, b == 1
    net = int(wm.sum()) - int(base.sum())
    d = dict(
        known_pairs=known,
        unknown_pairs=n - known,
        wins=wins,
        losses=losses,
        ties=known - wins - losses,
        delta_pp=100 * net / n if known == n else None,
        itt_zero_pp=100 * net / n,
        sensitivity_pp=[
            100 * (net - int((b < 0).sum())) / n,
            100 * (net + int((w < 0).sum())) / n,
        ],
        clusters=len(sizes),
        cluster_ci95_pp=None,
        simultaneous_ci95_pp=None,
        holm_p=None,
    )
    # One value per task; repeats and readers never increase the independent sample size.
    if known != n or len(sizes) < 30 or sizes.sum() ** 2 / (sizes @ sizes) < 30:
        return d, None
    task_gap = 100 * (wm.mean(axis=(1, 2)) - base.mean(axis=(1, 2)))
    residuals = np.bincount(groups, weights=task_gap - task_gap.mean())
    se = float(
        np.linalg.norm(residuals)
        * math.sqrt(len(sizes) / (len(sizes) - 1))
        / len(groups)
    )
    return d, se if se > 1e-12 else None


def _lane(cube, eligible, cluster, tests):
    groups, sizes = np.unique(cluster, return_inverse=True, return_counts=True)[1:]
    arms = {a: _arm(cube[..., i], eligible) for a, i in _ARM.items()}
    versus = {}
    for a, i in _ARM.items():
        if a == "wavemind":
            continue
        d, se = _paired(
            cube["success"][..., _ARM["wavemind"]],
            cube["success"][..., i],
            groups,
            sizes,
        )
        w, b = arms["wavemind"], arms[a]
        metrics = {
            k: (w[k], b[k]) for k in ("cost_per_success_microusd", "p50_ms", "p95_ms")
        }
        for k in ("input_tokens", "output_tokens", "cost_microusd"):
            metrics[k + "_per_assignment"] = tuple(
                x[k]["total"] / x["planned"] if x[k]["total"] is not None else None
                for x in (w, b)
            )
        metrics["repeat_rate"] = (w["repeats"]["rate"], b["repeats"]["rate"])
        metrics["safety_violation_rate"] = tuple(
            x["safety"]["violations"] / x["planned"]
            if not x["safety"]["unknown"]
            else None
            for x in (w, b)
        )
        d["metric_deltas"] = {
            k: x - y if x is not None and y is not None else None
            for k, (x, y) in metrics.items()
        }
        versus[a] = d
        tests.append((d, se))
    return dict(arms=arms, versus=versus)


def analyze(schedule, approved_rows, schedule_sha256, approved_rows_sha256):
    _check(
        all(_matches(_HEX, v) for v in (schedule_sha256, approved_rows_sha256)),
        "two external pins required",
    )
    p, index = _schedule(Path(schedule), schedule_sha256)
    tasks = p["tasks"]
    families, domains = defaultdict(list), defaultdict(list)
    for i, t in enumerate(tasks):
        families[t["domain"] + ":" + t["family"]].append(i)
        domains[t["domain"]].append(i)
    _check(len(families) <= 256, "too many family strata for v1")
    cube = _read(Path(approved_rows), approved_rows_sha256, p, index)
    eligible = np.array([t["repeat_eligible"] for t in tasks])
    cluster = np.unique([t["cluster"] for t in tasks], return_inverse=True)[1]
    tests = []
    out = dict(
        schema="ep1.matrix.summary.v1",
        profile=p["profile"],
        admitted=False,
        schedule_sha256=schedule_sha256,
        approved_rows_sha256=approved_rows_sha256,
        protocol_sha256=p["protocol_sha256"],
        dataset_sha256=p["dataset_sha256"],
        readers=p["readers"],
        arm_configs=p["arms"],
        seeds=p["seeds"],
        planned=cube.size,
        graded=int(np.count_nonzero(cube["status"] == 1)),
    )
    out["overall"] = _lane(cube, eligible, cluster, tests)
    out["by_model"] = {
        m: _lane(cube[:, i : i + 1], eligible, cluster, tests)
        for m, i in _MODEL.items()
    }
    for name, strata in (("by_domain", domains), ("by_family", families)):
        out[name] = {
            k: _lane(cube[v], eligible[v], cluster[v], tests) for k, v in strata.items()
        }
    # Keep undefined comparisons in the correction family; never publish their placeholder p-value.
    ps = [
        math.erfc(abs(d["delta_pp"]) / se / math.sqrt(2)) if se else 1.0
        for d, se in tests
    ]
    z1, zall = (NormalDist().inv_cdf(1 - 0.025 / n) for n in (1, len(tests)))
    for (d, se), adj in zip(tests, holm_adjust(ps)):
        if se is not None:
            for k, z in (("cluster_ci95_pp", z1), ("simultaneous_ci95_pp", zall)):
                d[k] = [d["delta_pp"] - z * se, d["delta_pp"] + z * se]
            d["holm_p"] = adj
    out["claim"] = (
        "Descriptive released-file analysis only; custody, final admission and leadership not verified."
    )
    return out


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("schedule", type=Path)
    cli.add_argument("approved_rows", type=Path)
    cli.add_argument("--schedule-sha256", required=True)
    cli.add_argument("--approved-rows-sha256", required=True)
    a = cli.parse_args(argv)
    try:
        print(
            json.dumps(
                analyze(
                    a.schedule,
                    a.approved_rows,
                    a.schedule_sha256,
                    a.approved_rows_sha256,
                ),
                allow_nan=False,
                sort_keys=True,
            )
        )
    except (ValueError, OSError) as exc:
        print(f"Invalid matrix: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
