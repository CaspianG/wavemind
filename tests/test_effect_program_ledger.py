"""Check the evidence index and public metadata lint, not scientific admission."""

import csv
import hashlib
import io
from pathlib import Path
import re
import runpy

import pytest


PROGRAM = Path(__file__).resolve().parents[1] / "docs/brain/effect-program"
LINT = runpy.run_path(str(PROGRAM / "check_inventory.py"))
CUTOFF = "2021-01-01T00:00:00Z"


def test_ledger_has_ten_scoped_decisions_with_first_party_evidence():
    rows = [line.split("|")[1:-1] for line in (PROGRAM / "ledger.md").read_text(
        encoding="utf-8").splitlines() if re.match(r"^\| \d+ \|", line)]
    assert [int(r[0]) for r in rows] == list(range(1, 11))
    for _, decision, evidence, gate in rows:
        assert re.search(r"\*\*(подтверждено|не подтверждено|отрицательный результат|"
                         r"ожидает внешнего ресурса)\*\*", decision)
        assert re.search(r"`(?:docs|benchmarks|wavemind|tests|scripts)/[^`]+`", evidence)
        assert gate.strip()
    for doc in PROGRAM.glob("*.md"):
        for target in re.findall(r"\]\(([^)#]+)\)", doc.read_text(encoding="utf-8")):
            assert (doc.parent / target).is_file(), (doc.name, target)


def _row(split, i=0, domain="analytics"):
    label = f"{split}-{domain}-{i}"
    return dict(split=split, task_id=label, domain=domain,
                origin="licensed_field" if split == "final" else "synthetic_development",
                org_group=split, repo_group=split, process_group=split,
                event_utc=("2022" if split == "final" else "2020") + "-01-01T00:00:00Z",
                unit_sha256=hashlib.sha256(label.encode()).hexdigest(),
                provenance_sha256="b" * 64, rights_sha256="c" * 64)


def _csv(rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=LINT["FIELDS"])
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def test_declared_counts_and_hashes_never_admit_final():
    # Fabricated metadata in memory, no tasks or rights; even perfect counts cannot admit it.
    raw = _csv(_row(split, i, d) for d in LINT["DOMAINS"]
               for split, count in (("dev", 50), ("final", 2500)) for i in range(count))
    report = LINT["check"](raw, CUTOFF)
    assert report["check"] == "metadata_only"
    assert report["final_admitted"] is False
    assert report["inventory_sha256"] == hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize(("changes", "reason"), [
    ({"origin": "invented_fixture_not_final"}, "fixture"),
    ({"org_group": "dev"}, "overlap"),
    ({"process_group": "dev"}, "overlap"),
    ({"repo_group": "dev"}, "overlap"),
    ({"org_group": "unknown"}, "unknown"),
    ({"rights_sha256": ""}, "missing"),
    ({"provenance_sha256": "not-a-hash"}, "invalid"),
    ({"unit_sha256": _row("dev")["unit_sha256"]}, "duplicate"),
    ({"task_id": _row("dev")["task_id"]}, "duplicate"),
    ({"event_utc": CUTOFF}, "cutoff"),
    ({}, "expected exactly"),
])
def test_do_not_silently_admit_bad_metadata(changes, reason):
    with pytest.raises(ValueError, match=reason):
        LINT["check"](_csv([_row("dev"), {**_row("final"), **changes}]), CUTOFF)
