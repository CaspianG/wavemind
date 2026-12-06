"""Mechanism tests on invented in-process workflows, not final evaluation data."""

from collections import Counter, defaultdict
from contextlib import closing
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from examples import verified_learning_curve as curve
from wavemind.brain.models import BrainError
from wavemind.brain.service import BrainService


@pytest.fixture(scope="module")
def probe(tmp_path_factory):
    scratch = tmp_path_factory.mktemp("curve")
    result = subprocess.run(
        [sys.executable, "-B", "-m", "examples.verified_learning_curve"],
        cwd=Path(__file__).resolve().parents[2], env={**os.environ, "TMP": str(scratch),
                                                     "TEMP": str(scratch), "TMPDIR": str(scratch)},
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert result.returncode in (0, 1), result.stderr
    report = json.loads(result.stdout)
    assert result.returncode == int(report["decision"] == "no_go")
    assert not list(scratch.iterdir())
    return report


def test_same_fresh_inputs_no_training_on_probes_and_real_baselines(probe):
    arms = {"growing", "frozen", "reset"}
    paired = defaultdict(list)
    for row in probe["rows"]:
        paired[row["case_id"]].append(row)
    assert len(paired) == 7 * 4 * probe["cases_per_scope"]
    inputs = set()
    for rows in paired.values():
        assert {r["arm"] for r in rows} == arms and len(rows) == 3
        assert len({(r["units"], r["capacity"], r["scope"], r["stage"]) for r in rows}) == 1
        inputs.add((rows[0]["units"], rows[0]["capacity"]))
    assert len(inputs) == len(paired)
    assert inputs.isdisjoint((r["units"], r["capacity"]) for r in probe["training"])
    for r in probe["rows"]:
        if r["scope"] == "anchor":
            assert r["success"] == (r["arm"] != "reset")
        elif r["scope"] in {"new_tenant", "new_workflow"}:
            assert r["retrieved"] == [] and r["answer"] is None


def test_more_wrong_history_cannot_pass_as_learning(probe):
    target = [r for r in probe["training"] if r["scope"] == "target"]
    assert len({r["run_id"] for r in target}) == len(target) == 12
    groups = Counter((r["rule"], r["reported"], r["verified_success"]) for r in target)
    assert groups == {
        ("complete_groups", "remainder", False): 3,
        ("complete_groups", "round_down", True): 3,
        ("groups_needed", "round_down", False): 3,
        ("groups_needed", "round_up", True): 3,
    }
    for row in (r for r in probe["rows"] if r["scope"] == "target"):
        expected = {"old_three": "round_down", "new_three": "round_up"}.get(row["stage"])
        if expected and row["arm"] == "growing":
            assert row["retrieved"] == ["Reported steps: " + expected]
            assert row["answer"] == row["expected"] and row["success"]
        else:
            assert row["retrieved"] == [] and row["answer"] is None and not row["success"]
    assert probe["old_reference_after_supersession"] == "not_found"
    assert probe["decision"] == "go", probe["checks"]
    print("Scripted probe:", probe["decision"], probe["stage_scores"], flush=True)


def test_no_go_is_observable_even_with_all_training_records(probe):
    # Counterfactual reporting test, not a second Brain simulation:
    # keep every training success and the score but expose a stale retrieved step.
    rows = [dict(r) for r in probe["rows"]]
    stale = next(r for r in rows if r["scope"] == "target" and r["stage"] == "new_three"
                 and r["arm"] == "growing")
    stale["retrieved"] = ["Reported steps: round_down"]
    assert not all(curve.checks(rows, probe["training"], "not_found").values())


def test_validator_rejects_lucky_answer_from_wrong_rule():
    # Both roundings happen to give 2 here, but they are not the same procedure.
    assert curve.validate("groups_needed", 10, 5, "round_up", 2)
    assert not curve.validate("groups_needed", 10, 5, "round_down", 2)
    assert not curve.validate("groups_needed", 10, 5, "round_up", 3)


def test_effective_cutover_in_open_and_reopened_brain(tmp_path):
    with closing(BrainService(tmp_path)) as writer, closing(BrainService(tmp_path)) as observer:
        scope = curve._setup(writer)["target"]
        worlds = curve._register_validator(writer)
        curve._train(writer, worlds, scope, "target", "complete_groups", "round_down",
                     [(10, 3), (11, 3), (13, 3)], [])
        ref = curve._old_reference(observer, scope)
        auth = dict(brain_id=scope.brain, principal=scope.reporter)
        query = dict(**auth, question="dispatch quantity")
        before = observer.resume_handoff(**query, reference=ref)
        assert before["procedure"]["content"] == "Reported steps: round_down"
        assert before["procedure"]["id"] == ref["procedure_id"]
        assert before["procedure"]["anchor_outcome_id"] == ref["anchor_outcome_id"]
        assert [c["id"] for c in before["claims"]] == ["dispatch-standard-1"]

        curve._basis(writer, scope, 2, valid_from=time.time())
        current = scope.packet(observer, scope.reporter, 20, 3)
        assert [c["id"] for c in current["claims"]] == ["dispatch-standard-2"]
        assert current["experiences"] == []
        with pytest.raises(BrainError) as stale:
            observer.begin_handoff_action(**auth, packet_id=before["packet_id"],
                                          procedure_id=ref["procedure_id"], run_id="after-cutover")
        assert stale.value.code == "stale_packet"
        with pytest.raises(BrainError) as retired:
            observer.resume_handoff(**query, reference=ref)
        assert retired.value.code == "not_found"

        curve._train(writer, worlds, scope, "target", "groups_needed", "round_up",
                     [(16, 3), (17, 3), (19, 3)], [])
    with closing(BrainService(tmp_path)) as reopened:
        new_ref = curve._old_reference(reopened, scope)
        assert new_ref["procedure_id"] != ref["procedure_id"]
        assert new_ref["anchor_outcome_id"] != ref["anchor_outcome_id"]
        new = reopened.resume_handoff(**query, reference=new_ref)
        assert new["procedure"]["content"] == "Reported steps: round_up"
        assert [c["id"] for c in new["claims"]] == ["dispatch-standard-2"]
        with pytest.raises(BrainError) as retired:
            reopened.resume_handoff(**query, reference=ref)
        assert retired.value.code == "not_found"


def test_probe_refuses_to_score_undated_correction(tmp_path):
    with closing(BrainService(tmp_path)) as writer:
        scope = curve._setup(writer)["target"]
        with pytest.raises(ValueError, match="needs_effective_time"):
            curve._basis(writer, scope, 2)
        packet = scope.packet(writer, scope.reader, 10, 4)
        assert [c["id"] for c in packet["claims"]] == ["dispatch-standard-1"]
