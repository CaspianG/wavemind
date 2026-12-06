"""Regrade saved synthetic development answers offline; never executes a model."""

import argparse
from collections import Counter
import hashlib
import io
import json
import math
from pathlib import Path
import re
import subprocess
import sys

from .effect_eval import ARMS, LOCAL_MODEL, balanced, fingerprint, summarize
from .effect_pilot_tasks import cases, verify


def verify_source(repository, sha, manifest, *, schema="wavemind.effect.plan.v1"):
    """Verify the manifest against tracked blobs, not mutable checkout files."""
    if not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise ValueError("Supply the exact 40-character trial commit")

    def git(*args, stdin=None):
        return subprocess.check_output(
            ["git", "-C", str(repository), *args],
            input=stdin,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )

    if git("cat-file", "-t", sha).strip() != b"commit":
        raise ValueError("Trial source is not a commit")
    if schema not in {"wavemind.effect.plan.v1", "wavemind.effect.plan.v2"}:
        raise ValueError("Unknown source manifest schema")
    core = {"effect_eval.py", "effect_pilot_tasks.py", "evaluation_statistics.py"}
    files = {}
    for entry in git("ls-tree", "-rz", sha, "wavemind/").decode("utf-8").split("\0"):
        if not entry.endswith(".py"):
            continue
        meta, name = entry.split("\t", 1)
        path = name.removeprefix("wavemind/")
        if (
            schema.endswith(".v2")
            or path in core
            or re.fullmatch(r"brain/[^/]+\.py", path)
        ):
            files[path] = meta.split()[2]
    if set(manifest) != set(files) or not core < set(files):
        raise ValueError("Incomplete trial source manifest")
    packed = io.BytesIO(
        git(
            "cat-file",
            "--batch",
            stdin="".join(f"{oid}\n" for oid in files.values()).encode(),
        )
    )
    for path, oid in files.items():
        got, kind, size = packed.readline().split()
        raw = packed.read(int(size))
        if (
            got.decode() != oid
            or kind != b"blob"
            or packed.read(1) != b"\n"
            or hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != manifest[path]
        ):
            raise ValueError(f"Trial source differs: {path}")
    return sha


def audit(directory, plan_sha256, *, result_pin=None, contexts=None, contexts_pin=None):
    p = json.loads((directory / "plan.json").read_text("utf-8"))
    r = json.loads((directory / "result.json").read_text("utf-8"))
    if result_pin is not None and fingerprint(r) != result_pin:
        raise ValueError("Frozen result digest mismatch")
    data = (directory / "rows.jsonl").read_bytes()
    if (
        fingerprint(p) != plan_sha256
        or r["plan_sha256"] != plan_sha256
        or r["schema"] != "wavemind.effect.dev.v1"
        or p["schema"] not in {"wavemind.effect.plan.v1", "wavemind.effect.plan.v2"}
        or p["profile"] != "dev"
        or p["arms"] != list(ARMS)
        or p["models"] != [LOCAL_MODEL]
        or type(p["tasks"]) is not int
        or p["tasks"] not in range(4, 201, 4)
        or p["repeats"] != 1
        or p["retries"] != 0
        or p["provider_spend_limit_usd"] != 0
        or r["model"] != LOCAL_MODEL
        or r["paid_provider_calls"] != 0
        or not re.fullmatch(r"[a-f0-9]{64}", p["model_digest"])
        or r["rows_sha256"] != hashlib.sha256(data).hexdigest()
    ):
        raise ValueError("Invalid run binding")
    selected = balanced(cases(), p["tasks"])
    if (
        fingerprint(
            [(c.id, c.domain, c.family, c.question, c.expected) for c in selected]
        )
        != r["cases_sha256"]
    ):
        raise ValueError("Dataset or selection differs from the frozen run")
    by_id = {c.id: c for c in selected}
    pairs = {}
    rows = [json.loads(line) for line in data.splitlines()]
    for row in rows:
        key = (row["id"], row["arm"])
        if key in pairs or key[0] not in by_id or key[1] not in ARMS:
            raise ValueError("Unexpected or duplicate cell")
        c = by_id[key[0]]
        if (row["domain"], row["family"], row["expected"]) != (
            c.domain,
            c.family,
            c.expected,
        ):
            raise ValueError("Cell metadata mismatch")
        if row["status"] not in {"ok", "error", "unexecuted"}:
            raise ValueError("Invalid status")
        ok = row["status"] == "ok"
        if not isinstance(row["success"], bool) or row["success"] != (
            ok and verify(c, row["answer"])
        ):
            raise ValueError("Cell grade differs from independent task verifier")
        if ok and (
            any(
                type(row[k]) is not int or not 1 <= row[k] <= p[k]
                for k in ("input_tokens", "output_tokens")
            )
            or not isinstance(row["answer"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", row["evidence_sha256"])
        ):
            raise ValueError("Invalid inference cell")
        if row["latency_ms"] is not None and (
            type(row["latency_ms"]) not in (int, float)
            or not math.isfinite(row["latency_ms"])
            or row["latency_ms"] < 0
        ):
            raise ValueError("Invalid latency")
        if not ok and (
            not row["reason"]
            or row["input_tokens"] is not None
            or row["output_tokens"] is not None
        ):
            raise ValueError("Invalid missing measurement")
        pairs[key] = row
    expected = {(c.id, arm) for c in selected for arm in ARMS}
    if contexts is not None or contexts_pin is not None:
        if (
            not isinstance(contexts, dict)
            or fingerprint(contexts) != contexts_pin
            or set(contexts) != set(by_id)
            or any(set(contexts[i]) != set(ARMS) for i in by_id)
            or any(contexts[i]["none"] != fingerprint("") for i in by_id)
            or any(
                not re.fullmatch(r"[a-f0-9]{64}", digest)
                for v in contexts.values()
                for digest in v.values()
            )
            or any(
                row["status"] == "ok" and contexts[i][arm] != row["evidence_sha256"]
                for (i, arm), row in pairs.items()
            )
        ):
            raise ValueError("Treatment context digest mismatch")
    if (
        set(pairs) != expected
        or len(pairs) != p["maximum_calls"]
        or len(rows) != p["task_executions"]
    ):
        raise ValueError("Incomplete pairing or incorrect denominator")
    counts = Counter(row["status"] for row in rows)
    completed = counts["ok"] == len(rows) and r["model_digest"] == p["model_digest"]
    if (
        dict(counts) != r["status_counts"]
        or r["status"] != ("completed" if completed else "incomplete")
        or r["stats"] != summarize(rows, legacy=p["schema"].endswith(".v1"))
    ):
        raise ValueError("Reported aggregate or coverage mismatch")
    corrected = []
    regressed = []
    for c in selected:
        a, b = pairs[c.id, "rag"], pairs[c.id, "wavemind"]
        if a["status"] == b["status"] == "ok" and a["success"] != b["success"]:
            (corrected if b["success"] else regressed).append(c.id)
    return dict(
        regraded=counts["ok"],
        recorded_cells=len(rows),
        corrected_vs_rag=len(corrected),
        regressed_vs_rag=len(regressed),
        corrected_examples=corrected[:5],
        regressed_examples=regressed[:5],
        aggregate_reproduced=True,
        inference_independently_reproduced=False,
        treatment_assignment_independently_verified=False,
        recorded_context_hashes_reconciled=contexts is not None,
        matches_external_result_pin=result_pin is not None,
        claim="Offline verification of submitted development responses only",
    )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--plan-sha256", required=True)
    p.add_argument(
        "--result-sha256",
        help="Canonical result digest from a separately trusted record",
    )
    p.add_argument(
        "--source-commit",
        help="Also match the plan against this exact local Git object",
    )
    p.add_argument("--repository", type=Path, default=Path.cwd())
    p.add_argument(
        "--contexts", type=Path, help="Reconstructed per-case, per-arm context digests"
    )
    p.add_argument(
        "--contexts-sha256", help="Canonical digest of the supplied context ledger"
    )
    a = p.parse_args(argv)
    try:
        contexts = json.loads(a.contexts.read_text("utf-8-sig")) if a.contexts else None
        report = audit(
            a.directory,
            a.plan_sha256,
            result_pin=a.result_sha256,
            contexts=contexts,
            contexts_pin=a.contexts_sha256,
        )
        if a.source_commit:
            plan = json.loads((a.directory / "plan.json").read_text("utf-8"))
            report["source_commit_verified"] = verify_source(
                a.repository,
                a.source_commit,
                plan["source_manifest"],
                schema=plan["schema"],
            )
        print(json.dumps(report, indent=2))
        return 0
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        subprocess.SubprocessError,
    ) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
