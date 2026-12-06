"""Invented fixtures only. Nothing here is an admissible final dataset or run."""

import hashlib
import json
from copy import deepcopy

import pytest

from wavemind import effect_study as study


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def bundle(split):
    task = dict(id=split + "-example", domain="support", prompt=split + " example?")
    return {
        "split": split,
        "records": [dict(
            origin="invented_fixture_not_final", task=task,
            task_sha256=study.checksum(task), organization="org-" + split,
            repository="repo-" + split, process="process-" + split,
            source_ref="urn:fixture:" + split, source_sha256=sha(split), source_text=split,
            license="fixture-only", license_ref="urn:fixture:terms", rights_holder="fixture author",
            license_text="fixture tests only", license_sha256=sha("fixture tests only"),
            permitted_for_evaluation=True,
            source_time="2024-01-0" + ("1" if split == "dev" else "2") + "T00:00:00Z",
        )],
    }


def inspect(dev, final, **kwargs):
    return study.validate_dataset(dev, final, dev_sha256=study.checksum(dev),
                                  final_sha256=study.checksum(final), **kwargs)


def test_fixture_never_admitted_and_unknown_is_not_clean():
    dev, final = bundle("dev"), bundle("final")
    report = inspect(dev, final)
    assert not report["admitted"]
    assert set(report["problems"]) >= {"final_domain_quotas", "non_field_final_record"}
    assert report["required_per_domain"] == dict.fromkeys(
        ["support", "business_process", "programming", "analytics"], 2500
    )
    assert report["withheld_overlap"] == "unchecked"
    assert study.validate_dataset()["status"] == "unchecked"
    assert not study.validate_dataset()["admitted"]


@pytest.mark.parametrize("field", [
    "organization", "repository", "process", "source_sha256", "source_ref", "id", "prompt",
])
def test_each_split_axis_checked_independently(field):
    dev, final = bundle("dev"), bundle("final")
    d, f = dev["records"][0], final["records"][0]
    if field in {"id", "prompt"}:
        f["task"][field] = "   " + d["task"][field].upper() + " "
        f["task_sha256"] = study.checksum(f["task"])
    else:
        f[field] = d[field]
    assert "overlap_" + field in inspect(dev, final)["problems"]


def test_time_is_compared_as_instants_and_duplicates_detected():
    dev, final = bundle("dev"), bundle("final")
    final["records"][0]["source_time"] = "2024-01-01T04:00:00+04:00"
    final["records"] *= 2
    assert set(inspect(dev, final)["problems"]) >= {
        "non_forward_time_split", "duplicate_final_id", "duplicate_final_prompt",
        "duplicate_final_source_sha256",
    }


def test_source_and_license_checks_are_on_bytes_not_just_digest_shape():
    dev, final = bundle("dev"), bundle("final")
    f = final["records"][0]
    f.update(source_text="  DEV", license_text="altered", source_ref="unknown")
    assert set(inspect(dev, final)["problems"]) >= {
        "source_checksum", "license_checksum", "overlap_source_text", "invalid_source_ref",
    }


def test_quota_decision_on_aggregate_counts_only_not_a_final_corpus():
    counts = dict.fromkeys(study.DOMAINS, 2500)
    assert study._quota_met(counts, "final")
    for delta in (-1, 1):
        assert not study._quota_met(dict(counts, support=2500 + delta), "final")
    assert not study._quota_met(dict(counts, analytics=2499, support=2501), "final")
    assert not study._quota_met(dict(counts, invented_fixture_not_final=1), "final")


@pytest.mark.parametrize("support,analytics,quota_ok", [
    (49, 50, False), (49, 51, False), (51, 50, False), (50, 50, True),
])
def test_complete_development_export_required_even_without_overlap(support, analytics, quota_ok):
    dev, final = bundle("dev"), bundle("final")
    template = dev["records"].pop()
    counts = dict(programming=50, business_process=50, support=support, analytics=analytics)
    for domain, count in counts.items():
        for i in range(count):
            key = f"dev-{domain}-{i}"
            task = dict(id=key, domain=domain, prompt=key + "?")
            dev["records"].append(dict(template, task=task, task_sha256=study.checksum(task),
                                       source_ref="urn:fixture:" + key, source_text=key,
                                       source_sha256=sha(key)))
    withheld = {"records": [dict.fromkeys(("id_sha256", "prompt_sha256", "source_sha256"), sha("other"))]}
    report = inspect(dev, final, withheld=withheld, withheld_sha256=study.checksum(withheld))
    assert report["withheld_overlap"] == "no_match_in_supplied_inventory"
    assert report["required_dev_per_domain"] == dict.fromkeys(counts, 50)
    expected = {"non_field_final_record", "final_domain_quotas"}  # intentionally non-final fixture
    if not quota_ok:
        expected.add("dev_domain_quotas")
    assert set(report["problems"]) == expected
    assert not report["admitted"]


def test_expected_answer_keys_nested_payload_bad_license_and_checksums_rejected():
    dev, final = bundle("dev"), bundle("final")
    f = final["records"][0]
    for update in ({"expected_answer": "private"}, {"metadata": {"gold": "private"}},
                   {"prompt": {"text": "public", "answer": "private"}}):
        broken = deepcopy(final)
        broken["records"][0]["task"].update(update)
        with pytest.raises(ValueError):
            inspect(dev, broken)
    f["task"]["prompt"] += " changed"
    f["permitted_for_evaluation"] = False
    assert set(inspect(dev, final)["problems"]) >= {"task_checksum", "license_permission"}
    with pytest.raises(ValueError, match="checksum"):
        study.validate_dataset(dev, final, dev_sha256=study.checksum(dev), final_sha256=sha("stale"))


def test_withheld_evidence_is_pinned_and_overlap_blocks():
    dev, final = bundle("dev"), bundle("final")
    evidence = {"records": [{"id_sha256": sha("unrelated"), "prompt_sha256": sha("final example?"),
                             "source_sha256": sha("another source")}]}
    result = inspect(dev, final, withheld=evidence, withheld_sha256=study.checksum(evidence))
    assert result["withheld_overlap"] == "match" and not result["admitted"]
    assert "overlap_withheld_prompt" in result["problems"]
    evidence["records"][0]["prompt_sha256"] = sha("unrelated prompt")
    nonmatch = inspect(dev, final, withheld=evidence, withheld_sha256=study.checksum(evidence))
    assert nonmatch["withheld_overlap"] == "no_match_in_supplied_inventory"
    assert not nonmatch["admitted"]
    with pytest.raises(ValueError, match="checksum"):
        inspect(dev, final, withheld=evidence)
    with pytest.raises(ValueError):
        inspect(dev, final, withheld={"records": []}, withheld_sha256=study.checksum({"records": []}))


def trial_fixture(mode):
    empty = sha("empty")
    plan = dict(mode=mode, label="invented_fixture_not_final", model_sha256=sha("successor"),
                protocol_sha256=sha("locked config"), empty_state_sha256=empty,
                snapshots={}, tasks=[])
    if mode == "transfer":
        plan["predecessor_model_sha256"] = sha("predecessor")
    rows = []
    for cluster in ("a", "b"):
        for step in range(2 if mode == "temporal" else 1):
            snapshot = dict(state_sha256=sha(cluster + str(step)), episodes=1 + step,
                            created_at=f"2024-05-0{step+1}T00:00:00Z")
            snaps = plan["snapshots"].setdefault(cluster, [])
            snaps.append(snapshot)
            for kind in ("fresh", "regression"):
                name = cluster + kind + (str(step) if kind == "fresh" else "")
                task = dict(cluster=cluster, checkpoint=step, task_id=name,
                            task_sha256=sha(name), kind=kind)
                plan["tasks"].append(task)
                states = ({"growing": snapshot["state_sha256"], "frozen": snaps[0]["state_sha256"],
                           "reset": empty} if mode == "temporal" else
                          {"inherited": snapshot["state_sha256"], "fresh": empty})
                for arm, state in states.items():
                    # Checkpoint zero begins tied; growing later regresses on every task.
                    success = (arm != "inherited" and (arm != "growing" or step == 0))
                    rows.append(dict(cluster=cluster, checkpoint=step, task_id=name,
                                     task_sha256=sha(name), arm=arm, state_sha256=state,
                                     model_sha256=plan["model_sha256"],
                                     protocol_sha256=plan["protocol_sha256"],
                                     evaluated_at=f"2024-05-0{step+1}T03:00:00Z",
                                     status="ok", success=success, cost_usd=1.5 if success else 2.5))
                    if mode == "transfer":
                        rows[-1]["handoff_from_sha256"] = (
                            plan["predecessor_model_sha256"] if arm == "inherited" else None
                        )
    return plan, rows


def test_temporal_change_is_difference_of_paired_gaps_not_terminal_score():
    plan, rows = trial_fixture("temporal")
    # One trajectory starts at -1, so its gap does not change; the other loses one.
    rows[0]["success"] = False
    report = study.analyze_trials(plan, list(reversed(rows)), repeats=100)
    assert report["label"] == "invented_fixture_not_final"
    for control in ("frozen", "reset"):
        result = report["comparisons"][control]
        assert result["interval"]["mean_difference"] == -0.5
        assert result["interval"]["confidence_level"] == 0.975
        assert result["holm_p"] >= result["p_two_sided"]
        assert result["checkpoints"][1]["fresh"]["mean_paired_gap"] == -1
        assert result["checkpoints"][1]["regression"]["mean_paired_gap"] == -1
        assert result["observed_gap_slope_per_day"] == -0.5
    assert len(report["rows"]) == len(rows) and report["coverage"]["missing"] == []
    assert report["costs"]["growing"]["known_usd"] > report["costs"]["frozen"]["known_usd"]


def test_transfer_same_successor_negative_effect_and_unknown_cost_not_zero():
    plan, rows = trial_fixture("transfer")
    rows[0].update(status="error", success=False, cost_usd=None)
    result = study.analyze_trials(plan, rows, repeats=100)
    comp = result["comparisons"]["fresh"]
    assert comp["interval"]["mean_difference"] == -1
    assert comp["p_two_sided"] == comp["holm_p"] == 0.5
    assert result["costs"]["inherited"] == {"known_usd": 7.5, "metered": 3, "planned": 4}
    assert result["coverage"]["statuses"]["error"] == 1
    assert result["rows"] == rows


def test_transfer_wrong_handoff_origin_and_optional_raw_metering():
    plan, rows = trial_fixture("transfer")
    rows[0].update(latency_ms=1.7, input_tokens=8, output_tokens=2)
    assert study.analyze_trials(plan, rows, repeats=100)["rows"][0] == rows[0]
    rows[0]["input_tokens"] = -1
    with pytest.raises(ValueError):
        study.analyze_trials(plan, rows)
    rows[0]["input_tokens"] = 8
    rows[0]["handoff_from_sha256"] = sha("another predecessor")
    with pytest.raises(ValueError):
        study.analyze_trials(plan, rows)


def test_unequal_probe_counts_weight_trajectories_not_task_rows():
    plan, rows = trial_fixture("transfer")
    extra = dict(plan["tasks"][0], task_id="added", task_sha256=sha("added"))
    plan["tasks"].append(extra)
    rows.extend([dict(r, task_id="added", task_sha256=sha("added"), success=True)
                 for r in rows[:2]])
    comp = study.analyze_trials(plan, rows, repeats=100)["comparisons"]["fresh"]
    assert comp["observed_cluster_changes"] == {"a": -0.5, "b": -1}
    assert comp["interval"]["mean_difference"] == -0.75


def test_missing_control_does_not_remove_test_from_holm_family():
    plan, rows = trial_fixture("temporal")
    del rows[1]  # missing frozen; reset still has two fully paired trajectories
    comps = study.analyze_trials(plan, rows, repeats=100)["comparisons"]
    assert comps["frozen"]["p_two_sided"] is comps["frozen"]["holm_p"] is None
    assert comps["reset"]["p_two_sided"] == 0.5
    assert comps["reset"]["holm_p"] == 1


@pytest.mark.parametrize("damage", ["task_sha256", "model_sha256", "protocol_sha256", "state_sha256",
                                     "duplicate", "stale_time", "bad_cost", "false_error"])
def test_incomparable_or_invalid_trial_rejected(damage):
    plan, rows = trial_fixture("transfer")
    if damage == "duplicate":
        rows.append(rows[0])
    elif damage == "stale_time":
        rows[0]["evaluated_at"] = "2020-01-01T00:00:00Z"
    elif damage == "bad_cost":
        rows[0]["cost_usd"] = float("nan")
    elif damage == "false_error":
        rows[0].update(status="error", success=True)
    else:
        rows[0][damage] = sha("wrong")
    with pytest.raises(ValueError):
        study.analyze_trials(plan, rows, repeats=100)


@pytest.mark.parametrize("damage", ["recycled", "backwards", "no_growth", "unchanged_state"])
def test_temporal_chronology_freshness_and_growth(damage):
    plan, rows = trial_fixture("temporal")
    first, second = plan["snapshots"]["a"]
    if damage == "recycled":
        plan["tasks"][2]["task_sha256"] = plan["tasks"][0]["task_sha256"]
    elif damage == "backwards":
        rows[0]["evaluated_at"] = "2024-05-03T00:00:00Z"
    elif damage == "no_growth":
        second["episodes"] = first["episodes"]
    else:
        second["state_sha256"] = first["state_sha256"]
    with pytest.raises(ValueError):
        study.analyze_trials(plan, rows, repeats=100)


def test_missing_entire_task_and_unexecuted_rows_are_not_negative_or_dropped():
    plan, rows = trial_fixture("temporal")
    rows = rows[3:]
    rows[0].update(status="unexecuted", success=None, evaluated_at=None, cost_usd=None)
    result = study.analyze_trials(plan, rows, repeats=100)
    assert len(result["coverage"]["missing"]) == 3
    assert result["coverage"]["statuses"]["unexecuted"] == 1
    comp = result["comparisons"]["frozen"]
    assert comp["interval"] is comp["holm_p"] is None
    assert comp["mean_change"] is None
    assert comp["observed_mean_change"] == -1
    assert comp["inference_status"] == "incomplete_fresh_coverage"
    assert comp["checkpoints"][0]["fresh"]["paired"] == 1
    assert comp["checkpoints"][0]["fresh"]["planned"] == 2


def test_one_cluster_descriptive_only_and_empty_log_unchecked():
    plan, rows = trial_fixture("transfer")
    plan["snapshots"].pop("b")
    plan["tasks"] = plan["tasks"][:2]
    report = study.analyze_trials(plan, rows[:4], repeats=100)
    assert report["comparisons"]["fresh"]["mean_change"] == -1
    assert report["comparisons"]["fresh"]["interval"] is None
    blank = study.analyze_trials(plan, [], repeats=100)
    assert blank["comparisons"]["fresh"]["mean_change"] is None
    assert len(blank["coverage"]["missing"]) == 4


def test_module_cli_reads_local_json_and_rejects_duplicate_keys(tmp_path, capsys):
    assert study.main(["admit"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "unchecked"
    plan, rows = trial_fixture("transfer")
    p, r = tmp_path / "plan.json", tmp_path / "rows.jsonl"
    p.write_text(json.dumps(plan), encoding="utf-8")
    r.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    args = ["analyze", "--plan", str(p), "--rows", str(r), "--repeats", "100"]
    assert study.main(args) == 0
    assert json.loads(capsys.readouterr().out)["comparisons"]["fresh"]["mean_change"] == -1
    assert study.main(args + ["--plan-sha256", sha("different plan")]) == 2
    assert "checksum" in capsys.readouterr().err
    r.write_text('{"success": true, "success": false}', encoding="utf-8")
    assert study.main(args) == 2
    assert "duplicate" in capsys.readouterr().err.lower()


def test_admission_cli_checks_supplied_pins_without_printing_source(tmp_path, capsys):
    args = ["admit"]
    for split in ("dev", "final"):
        data = bundle(split)
        path = tmp_path / (split + ".json")
        path.write_text(json.dumps(data), encoding="utf-8")
        args.extend(["--" + split, str(path), "--" + split + "-sha256", study.checksum(data)])
    assert study.main(args) == 1
    output = capsys.readouterr().out
    assert "fixture tests only" not in output
    assert "non_field_final_record" in json.loads(output)["problems"]
