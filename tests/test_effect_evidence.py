import hashlib
import json
from pathlib import Path

import pytest

from wavemind.effect_eval import ARMS, balanced, estimate, fingerprint, summarize
from wavemind.effect_evidence import audit, verify_source
from wavemind.effect_pilot_tasks import cases, verify


def test_archived_dev_observations_regrade_offline():
    folder = (
        Path(__file__).resolve().parents[1] / "docs/brain/effect-program/dev-evidence"
    )
    report = audit(
        folder,
        "6d7dc90d64d6db46dda67e548591069d88d94cdb7c90abaef5c0e51376583bc7",
        result_pin="6555eac062843d626205a31f85b7a206b5301066a0bc1eb0aea2371e09ac1d9a",
        contexts=json.loads((folder / "expected-contexts.json").read_text("utf-8-sig")),
        contexts_pin="4c6017b051ad0d0b7727457ab84faa95f4a9b7080d1d32168197301ae078116b",
    )
    assert report["regraded"] == 597 and report["recorded_cells"] == 600
    assert report["corrected_vs_rag"] == report["regressed_vs_rag"] == 0


def bundle(tmp_path):
    p = estimate("dev", 4, 1, 2000, 48, model_digest="1" * 64)
    sample = balanced(cases(), 4)
    rows = []
    for c in sample:
        for arm in ARMS:
            answer = c.expected if arm == "wavemind" else "UNKNOWN"
            rows.append(
                dict(
                    id=c.id,
                    domain=c.domain,
                    family=c.family,
                    expected=c.expected,
                    arm=arm,
                    answer=answer,
                    status="ok",
                    success=verify(c, answer),
                    input_tokens=2,
                    output_tokens=2,
                    latency_ms=1,
                    reason=None,
                    evidence_sha256=fingerprint("" if arm == "none" else arm),
                )
            )
    data = b"".join((json.dumps(row) + "\n").encode() for row in rows)
    result = dict(
        schema="wavemind.effect.dev.v1",
        status="completed",
        plan_sha256=fingerprint(p),
        model=p["models"][0],
        model_digest=p["model_digest"],
        cases_sha256=fingerprint(
            [(c.id, c.domain, c.family, c.question, c.expected) for c in sample]
        ),
        status_counts={"ok": len(rows)},
        paid_provider_calls=0,
        rows_sha256=hashlib.sha256(data).hexdigest(),
        stats=summarize(rows),
    )
    (tmp_path / "plan.json").write_text(json.dumps(p), encoding="utf-8")
    (tmp_path / "result.json").write_text(json.dumps(result), encoding="utf-8")
    (tmp_path / "rows.jsonl").write_bytes(data)
    return p, result, rows


def test_offline_audit_rechecks_outcomes_and_preserves_counterexamples(tmp_path):
    p, _, _ = bundle(tmp_path)
    report = audit(tmp_path, fingerprint(p))
    assert report["regraded"] == 12 and report["corrected_vs_rag"] == 4
    assert (
        report["regressed_vs_rag"] == 0
        and not report["inference_independently_reproduced"]
    )
    with pytest.raises(ValueError, match="result"):
        audit(tmp_path, fingerprint(p), result_pin="0" * 64)
    contexts = {
        c.id: {a: fingerprint("" if a == "none" else a) for a in ARMS}
        for c in balanced(cases(), 4)
    }
    assert audit(
        tmp_path, fingerprint(p), contexts=contexts, contexts_pin=fingerprint(contexts)
    )["recorded_context_hashes_reconciled"]
    contexts[next(iter(contexts))]["rag"] = fingerprint("wavemind")
    with pytest.raises(ValueError, match="context"):
        audit(
            tmp_path,
            fingerprint(p),
            contexts=contexts,
            contexts_pin=fingerprint(contexts),
        )


def test_audit_catches_fabricated_grade_even_with_updated_checksum(tmp_path):
    p, r, rows = bundle(tmp_path)
    rows[0]["success"] = not rows[0]["success"]
    data = b"".join((json.dumps(row) + "\n").encode() for row in rows)
    (tmp_path / "rows.jsonl").write_bytes(data)
    r["rows_sha256"] = hashlib.sha256(data).hexdigest()
    (tmp_path / "result.json").write_text(json.dumps(r), encoding="utf-8")
    with pytest.raises(ValueError, match="verifier"):
        audit(tmp_path, fingerprint(p))


def test_source_verification_reads_immutable_objects_not_working_files(tmp_path):
    import subprocess

    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args])

    git("init", "--quiet")
    root = tmp_path / "wavemind"
    (root / "brain").mkdir(parents=True)
    paths = [
        "effect_eval.py",
        "effect_pilot_tasks.py",
        "evaluation_statistics.py",
        "brain/test.py",
    ]
    for path in paths:
        (root / path).write_bytes(b"old\n")
    git("add", "wavemind")
    git(
        "-c",
        "user.name=fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "fixture",
    )
    sha = git("rev-parse", "HEAD").decode().strip()
    (root / "brain/test.py").write_bytes(b"different\n")
    manifest = dict.fromkeys(paths, hashlib.sha256(b"old\n").hexdigest())
    assert verify_source(tmp_path, sha, manifest) == sha
    with pytest.raises(ValueError):
        verify_source(
            tmp_path,
            sha,
            {k: v for k, v in manifest.items() if not k.startswith("brain/")},
        )
    with pytest.raises(ValueError):
        verify_source(tmp_path, sha, dict(manifest, **{"brain/test.py": "f" * 64}))
    with pytest.raises(ValueError):
        verify_source(tmp_path, "HEAD", manifest)
