import json

import pytest

from wavemind.effect_eval import approve, estimate, fingerprint, quote, summarize


def test_full_estimate_counts_retries_and_separates_unknown_costs():
    plan = estimate("matrix", 10000, 2, 1000, 100)
    assert plan["task_executions"] == 720000
    assert plan["reader_input_tokens"] == 720000000
    assert plan["reader_output_tokens"] == 72000000
    assert plan["total_cost_usd"] is None
    assert plan["executable"] is False
    with pytest.raises(ValueError):
        approve(plan, fingerprint(plan), model_digest="0" * 64)


def test_approval_is_bound_to_exact_estimate_and_installed_digest():
    plan = estimate("dev", 8, 1, 1500, 64, model_digest="1" * 64)
    approve(plan, fingerprint(plan), model_digest="1" * 64)
    with pytest.raises(ValueError):
        approve(plan, "2" * 64, model_digest="1" * 64)
    with pytest.raises(ValueError):
        approve(plan, fingerprint(plan), model_digest="3" * 64)
    altered = {**plan, "arms": ["wavemind"]}
    with pytest.raises(ValueError):
        approve(altered, fingerprint(altered), model_digest="1" * 64)


def test_summary_retains_errors_and_reports_the_competitor_and_domain():
    rows = []
    for domain in ("support", "analytics"):
        for i in range(2):
            for arm in ("none", "rag", "wavemind"):
                rows.append(
                    dict(
                        id=f"{domain}-{i}",
                        domain=domain,
                        family=f"{domain}-f{i}",
                        arm=arm,
                        status="error" if arm == "rag" and i == 0 else "ok",
                        success=arm != "none" and not (arm == "rag" and i == 0),
                        input_tokens=8,
                        output_tokens=2,
                        latency_ms=3,
                    )
                )
    result = summarize(rows)
    assert result["arms"]["rag"]["success_rate"] == 0.5
    assert result["arms"]["rag"]["errors"] == 2
    assert result["domains"]["support"]["wavemind"]["success_rate"] == 1
    assert result["paired"]["wavemind_vs_rag"]["observed_effect"] is None
    assert result["paired"]["wavemind_vs_rag"]["completed_pairs"] == 2
    assert result["arms"]["rag"]["executed_success_rate"] == 1
    assert result["arms"]["rag"]["executed"] == 2
    rows[0]["status"] = "unexecuted"
    no_pair = summarize(rows)["paired"]["wavemind_vs_none"]
    assert no_pair["observed_effect"] is None and no_pair["completed_pairs"] == 3
    assert "NaN" not in json.dumps(result, allow_nan=False)
    with pytest.raises(ValueError):
        summarize(rows + [rows[0]])


def test_offline_quote_includes_non_reader_costs_and_refuses_unpriced_rows():
    plan = estimate("matrix", 10000, 1, 2000, 200)
    card = dict(
        reader_usd_per_million={m: [1, 5] for m in plan["models"]},
        memory_usd_per_execution={a: 0.001 for a in plan["arms"]},
        infra_usd=80,
        other_usd=20,
    )
    result = quote(plan, card)
    assert result["total_usd"] == 1540
    assert result["scenario_only"]
    del card["memory_usd_per_execution"]["zep"]
    with pytest.raises(ValueError, match="every"):
        quote(plan, card)
