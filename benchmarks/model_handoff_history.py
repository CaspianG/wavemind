"""Synthetic same-Brain history pressure, not a model-quality or production benchmark."""

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from examples.model_succession import experiment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=1000)
    args = parser.parse_args()
    if not 1 <= args.rows <= 1_000_000:
        parser.error("rows must be 1..1000000")
    report = {"synthetic_history_rows": args.rows, "kind": "indexed_handoff_lookup"}

    def populate(service, brain):
        if (
            shutil.disk_usage(service.store.path.parent).free
            < args.rows * 1000 + 500_000_000
        ):
            raise RuntimeError("Not enough space on temp volume; no history written")
        # Noise is structural, not claimed to be a million verified procedures.
        # Seed distinct receipts, outcomes and links in the real SQLite schema.
        with service.store.transaction(write=True) as db:
            packet = db.execute(
                "SELECT id FROM packets WHERE brain_id=? LIMIT 1", (brain,)
            ).fetchone()[0]
            for start in range(0, args.rows, 5000):
                db.execute("CREATE TEMP TABLE IF NOT EXISTS seq(i INTEGER PRIMARY KEY)")
                db.executemany(
                    "INSERT INTO seq VALUES (?)",
                    ((i,) for i in range(start, min(start + 5000, args.rows))),
                )
                db.execute(
                    """INSERT INTO receipts (brain_id,id,packet_id,principal_id,packet_digest)
                    SELECT ?, 'load-'||i, ?, 'load-only','synthetic' FROM seq""",
                    (brain, packet),
                )
                db.execute(
                    """INSERT INTO outcomes (brain_id,id,receipt_id,status)
                    SELECT ?, 'load-'||i,'load-'||i,'unverified' FROM seq""",
                    (brain,),
                )
                db.execute(
                    """INSERT INTO brain_experience_links
                    SELECT ?, 'load-'||i,'load-scope-'||(i % 2000),'load-proc-'||(i % 2000),i FROM seq""",
                    (brain,),
                )
                db.execute("DELETE FROM seq")
            report["actual_rows"] = db.execute(
                "SELECT COUNT(*) FROM outcomes WHERE brain_id=? AND id LIKE 'load-%'",
                (brain,),
            ).fetchone()[0]
        assert report["actual_rows"] == args.rows

    def scripted(role, evidence, case):
        return evidence.split(" desk")[0].split()[-1] if evidence else "UNKNOWN"

    with tempfile.TemporaryDirectory() as directory:
        result = experiment(Path(directory), scripted, before_resume=populate)
    print(json.dumps({**report, **result}, indent=2))
    return int(result["status"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
