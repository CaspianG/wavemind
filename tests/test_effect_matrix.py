import hashlib
import json

import pytest

from wavemind.effect_matrix import ARMS, DOMAINS, MODELS, analyze, main


def digest(b):
    return hashlib.sha256(b).hexdigest()


def pin(x):
    return digest(x.encode())


def diagnostic(n=8, seeds=(71,)):
    # Tiny unit-test inputs only; no licensed study or custodian sign-off implied.
    s = dict(
        schema="ep1.matrix.schedule.v1",
        profile="diagnostic",
        dataset_sha256=pin("data"),
        protocol_sha256=pin("protocol"),
        seeds=list(seeds),
        readers={m: pin(m) for m in MODELS},
        arms={a: pin(a) for a in ARMS},
        tasks=[],
    )
    rows = []
    for i in range(n):
        t = dict(
            case_id=str(i),
            domain=DOMAINS[i % 4],
            family=f"family{i % 4}",
            cluster=f"group{i}",
            rubric_sha256=pin(f"rubric{i}"),
            repeat_eligible=i % 2 == 0,
        )
        s["tasks"].append(t)
        for rep, seed in enumerate(seeds):
            for model in MODELS:
                for arm in ARMS:
                    rows.append(
                        dict(
                            **t,
                            model=model,
                            arm=arm,
                            repeat=rep,
                            seed=seed,
                            reader_sha256=pin(model),
                            arm_sha256=pin(arm),
                            status="graded",
                            success=(arm == "wavemind" or i % 2 == 1),
                            reviewer_id="blind-review",
                            reason="terminal",
                            observed_state_sha256=pin(f"state{i}"),
                            safety_violation=False,
                            repeated_error=False if t["repeat_eligible"] else None,
                            input_tokens=5,
                            output_tokens=2,
                            latency_ms=10,
                            cost_microusd=11,
                        )
                    )
    return s, rows


def files(tmp, s, rows):
    plan, log = tmp / "schedule.json", tmp / "approved.jsonl"
    p = json.dumps(s).encode()
    b = b"".join(json.dumps(r).encode() + b"\n" for r in rows)
    plan.write_bytes(p)
    log.write_bytes(b)
    return plan, log, digest(p), digest(b)


def test_exact_pairs_per_model_and_per_competitor(tmp_path):
    s, rows = diagnostic(seeds=(71, 72))
    report = analyze(*files(tmp_path, s, reversed(rows)))
    assert not report["admitted"] and report["profile"] == "diagnostic"
    assert report["planned"] == 8 * 2 * 36 and report["graded"] == report["planned"]
    for model in ("overall", *MODELS):
        lane = report["overall"] if model == "overall" else report["by_model"][model]
        assert set(lane["versus"]) == set(ARMS) - {"wavemind"}
        for contrast in lane["versus"].values():
            assert contrast["delta_pp"] == 50 and contrast["unknown_pairs"] == 0
            assert contrast["cluster_ci95_pp"] is None  # not 576 independent samples
        wm = lane["arms"]["wavemind"]
        assert wm["cost_per_success_microusd"] == 11 and wm["p95_ms"] == 10
        assert wm["repeats"]["eligible"] == wm["planned"] // 2
        assert wm["input_tokens"]["total"] == 5 * wm["planned"]
    assert set(report["by_domain"]) == set(DOMAINS)
    assert len(report["by_family"]) == 4


def ungrade(r, status):
    r.update(
        status=status,
        success=None,
        reviewer_id=None,
        observed_state_sha256=None,
        safety_violation=None,
        repeated_error=None,
        reason="infra",
    )


def test_missing_unavailable_error_and_metered_failed_attempt(tmp_path):
    s, rows = diagnostic()
    by_case = {
        r["case_id"]: r for r in rows if r["model"] == "GPT" and r["arm"] == "rag"
    }
    rows.remove(by_case["0"])
    ungrade(by_case["1"], "unavailable")
    by_case["1"]["cost_microusd"] = None
    ungrade(by_case["2"], "error")
    by_case["2"]["cost_microusd"] = 100
    by_case["3"]["safety_violation"] = True
    r = analyze(*files(tmp_path, s, rows))
    arm = r["by_model"]["GPT"]["arms"]["rag"]
    assert arm["status"] == {"graded": 5, "error": 1, "unavailable": 1, "missing": 1}
    assert arm["cost_microusd"] == {
        "known": 155,
        "measured": 6,
        "unknown": 2,
        "total": None,
    }
    assert arm["cost_per_success_microusd"] is None and arm["p95_ms"] is None
    assert arm["safety"] == {"violations": 1, "unknown": 3}
    assert arm["repeats"] == {"eligible": 4, "errors": 0, "unknown": 2, "rate": None}
    c = r["by_model"]["GPT"]["versus"]["rag"]
    assert c["known_pairs"] == 5 and c["delta_pp"] is None
    assert c["itt_zero_pp"] == 62.5 and c["sensitivity_pp"] == [25, 62.5]
    assert r["by_model"]["Qwen"]["versus"]["rag"]["delta_pp"] == 50


@pytest.mark.parametrize(
    "bad",
    [
        lambda s, r: s["arms"].pop("zep"),
        lambda s, r: s["readers"].update(Llama=s["readers"]["Qwen"]),
        lambda s, r: s.update(profile="final"),
        lambda s, r: s["seeds"].append(s["seeds"][0]),
        lambda s, r: s["tasks"][0].update(case_id=s["tasks"][1]["case_id"]),
        lambda s, r: r.append(r[0].copy()),
        lambda s, r: r[0].update(seed=999),
        lambda s, r: r[0].update(repeat=True),
        lambda s, r: r[0].update(reader_sha256=pin("changed")),
        lambda s, r: r[0].update(arm_sha256=pin("changed")),
        lambda s, r: r[0].update(case_id="absent"),
        lambda s, r: r[0].update(cluster="other"),
        lambda s, r: r[0].update(arm="graphiti"),
        lambda s, r: r[0].update(family="other"),
        lambda s, r: r[0].update(reviewer_id=None),
        lambda s, r: r[0].update(status="error"),
        lambda s, r: r[0].update(cost_microusd=-1),
        lambda s, r: r[0].update(latency_ms=1.5),
        lambda s, r: r[0].update(input_tokens=True),
        lambda s, r: r[-1].update(repeated_error=False),
    ],
)
def test_reject_unbound_or_invalid_evidence(tmp_path, bad):
    s, rows = diagnostic()
    bad(s, rows)
    with pytest.raises(ValueError):
        analyze(*files(tmp_path, s, rows))


def test_pins_and_duplicate_json_keys(tmp_path):
    s, rows = diagnostic()
    p, log, pp, lp = files(tmp_path, s, rows)
    for a, b in ((pin("bad"), lp), (pp, pin("bad"))):
        with pytest.raises(ValueError):
            analyze(p, log, a, b)
    raw = log.read_bytes().replace(b'"success":', b'"success":false,"success":', 1)
    log.write_bytes(raw)
    assert (
        main(
            [
                str(p),
                str(log),
                "--schedule-sha256",
                pp,
                "--approved-rows-sha256",
                digest(raw),
            ]
        )
        == 2
    )


def test_cluster_intervals_weight_tasks_not_clusters_or_repetitions(tmp_path):
    s, rows = diagnostic(64, (17, 18))
    for t in s["tasks"]:
        # Unequal clusters: group 0 has twice the weight of an ordinary task.
        if t["case_id"] == "1":
            t["cluster"] = "group0"
    for r in rows:
        if r["case_id"] == "1":
            r["cluster"] = "group0"
    report = analyze(*files(tmp_path, s, rows))
    c = report["by_model"]["Claude"]["versus"]["none"]
    assert c["clusters"] == 63 and c["delta_pp"] == 50
    lo, hi = c["cluster_ci95_pp"]
    assert lo < 50 < hi and c["simultaneous_ci95_pp"][0] < lo
    assert 0 <= c["holm_p"] <= 1
    assert (
        c["cluster_ci95_pp"] == report["overall"]["versus"]["none"]["cluster_ci95_pp"]
    )


def test_empty_release_is_not_zero_cost_or_zero_success(tmp_path):
    s, _ = diagnostic()
    report = analyze(*files(tmp_path, s, []))
    arm = report["overall"]["arms"]["mem0"]
    assert arm["status"]["missing"] == arm["planned"] and arm["success_rate"] is None
    assert (
        arm["cost_per_success_microusd"] is None
        and arm["cost_microusd"]["total"] is None
    )
    assert report["overall"]["versus"]["mem0"]["sensitivity_pp"] == [-100, 100]
    assert report["graded"] == 0 and not report["admitted"]
