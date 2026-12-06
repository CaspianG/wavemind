import hashlib
import json

import pytest

from wavemind.effect_field import calculate, main


def key(i):
    return f"{i:032x}"


def pack(obj):
    return json.dumps(obj).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def inputs(partners=3):
    # Fabricated metadata for unit tests only; no human or organization enrolled.
    p = dict(schema="field-plan-v1", frozen="2019-12-01T00:00:00Z",
             start="2020-01-01T00:00:00Z", months=3, currency="USD",
             orgs=[], pairs=[], slots=[])
    obs = dict(schema="field-outcomes-v1", plan_sha256="", withdrawals=[], rows=[])
    for i in range(partners):
        org = key(1+i)
        p["orgs"].append(dict(org=org, group=key(11+i), consent_sha256=digest(org.encode())))
        for j in range(2 if i == 0 else 1):
            control, memory = key(100+i*10+j*2), key(101+i*10+j*2)
            p["pairs"].append(dict(org=org, control=control, memory=memory,
                                   loaded_minor_per_hour=6000))
            for m, day in [(1, 31), (2, 29), (3, 31)]:
                due = f"2020-{m:02d}-{day}T18:00:00Z"
                for unit in (control, memory):
                    slot = key(1000+len(p["slots"]))
                    task = key(5000+len(obs["rows"]))
                    p["slots"].append(dict(slot=slot, task=task, unit=unit, due=due))
                    obs["rows"].append(dict(slot=slot, task=task,
                                            at=due, success=(i == 0 or unit == memory),
                                            employee_minutes=12, nonlabor_minor=50,
                                            repeat=(unit == control), escalated=False,
                                            incidents=0, override=(unit == control)))
    return p, obs


def run(p, obs, cutoff="2020-04-01T00:00:00Z"):
    raw = pack(p)
    obs["plan_sha256"] = digest(raw)
    return calculate(raw, pack(obs), expected_plan_sha256=digest(raw), cutoff_utc=cutoff)


def test_calendar_cost_and_equal_org_weight_not_tickets_or_number_of_pairs():
    p, obs = inputs()
    r = run(p, obs)
    assert r["window_end"] == "2020-04-01T00:00:00Z"
    assert not r["external_admitted"] and r["file_status"] == "accounted"
    # Two queue pairs in the first org with gap 0; one each in others with gap 1.
    ci = r["paired"]["success_rate"]
    assert ci["cluster_count"] == 3 and ci["row_count"] == 12
    assert ci["mean_difference"] == pytest.approx(2/3)
    s = r["arms"]["control"]
    assert (s["employee_minutes"], s["nonlabor_minor"], s["loaded_minor"]) == (144, 600, 15000)
    assert s["loaded_minor_per_success"] == 2500 and s["nonlabor_minor_per_success"] == 100
    assert s["repeat_rate"] == 1 and s["overrides"] == 12
    assert r["paired"]["loaded_minor_per_success"] is None  # zero-success cells
    assert len(r["cells"]) == 24


def test_partial_cutoff_withdrawal_and_gaps_are_not_zeros():
    p, obs = inputs()
    obs["rows"] = [r for r in obs["rows"] if r["at"] < "2020-02"]
    obs["rows"].pop()
    org = p["orgs"][0]["org"]
    obs["withdrawals"] = [dict(target=org, at="2020-02-01T00:00:00Z")]
    r = run(p, obs, "2020-03-01T00:00:00Z")
    assert r["file_status"] == "interim" and r["withdrawn_targets"] == [org]
    assert sum(c["missing"] for c in r["cells"]) == 5
    assert sum(c["pending"] for c in r["cells"]) == 4
    assert sum(c["dropout"] for c in r["cells"]) == 8
    assert all(v is None for v in r["paired"].values())
    cell = next(c for c in r["cells"] if c["missing"])
    assert cell["success_rate"] is None and cell["loaded_minor_per_success"] is None


def test_unknown_cost_preserves_other_endpoints_and_noneligible_repeat():
    p, obs = inputs()
    obs["rows"][0].update(nonlabor_minor=None, repeat=None, escalated=True, incidents=2)
    r = run(p, obs)
    s = r["arms"]["control"]
    assert s["nonlabor_measured"] == 11 and s["loaded_minor"] is None
    assert s["employee_minutes"] == 144 and s["repeat_opportunities"] == 11
    assert s["escalations"] == 1 and s["incidents"] == 2
    assert r["file_checks"]["incident_review_required"] and not r["file_checks"]["all_costs_measured"]
    assert r["paired"]["success_rate"] and r["paired"]["repeat_rate"] is None
    assert not r["external_admitted"]


@pytest.mark.parametrize("change", [
    lambda p,o: p.update(months=2),
    lambda p,o: p.update(months=7),
    lambda p,o: p.update(start="2020-01-02T00:00:00Z"),
    lambda p,o: p.update(frozen=p["start"]),
    lambda p,o: p["orgs"][1].update(group=p["orgs"][0]["group"]),
    lambda p,o: p["orgs"][0].update(consent_sha256="signed"),
    lambda p,o: p["pairs"][1].update(memory=p["pairs"][0]["control"]),
    lambda p,o: p["slots"].pop(),
    lambda p,o: p["slots"][0].update(task=p["slots"][1]["task"]),
    lambda p,o: p["slots"][0].update(due="2019-12-31T23:59:59Z"),
    lambda p,o: o["rows"][0].update(at="2020-02-01T00:00:00Z"),
    lambda p,o: o["rows"][0].update(employee_minutes=True),
    lambda p,o: o["rows"][0].update(nonlabor_minor=-1),
    lambda p,o: o["rows"][1].update(task=o["rows"][0]["task"]),
    lambda p,o: o["rows"][1].update(task=key(929292)),
    lambda p,o: o["rows"].append(o["rows"][0].copy()),
    lambda p,o: o["rows"][0].update(customer_email="disallowed"),
    lambda p,o: o["withdrawals"].append(dict(target=p["pairs"][0]["control"], at=p["start"])),
])
def test_reject_bad_enrollment_timeline_and_observations(change):
    p, obs = inputs()
    change(p, obs)
    with pytest.raises(ValueError):
        run(p, obs)


def test_freeze_as_of_time_and_distinct_partners():
    p, obs = inputs()
    for cutoff in ("2099-01-01T00:00:00Z", "2020-02-02T00:00:00Z", "2020-04-01"):
        with pytest.raises(ValueError):
            run(p, obs, cutoff)
    with pytest.raises(ValueError):
        run(*inputs(partners=2))
    with pytest.raises(ValueError):
        calculate(pack(p), pack(obs), expected_plan_sha256="0"*64, cutoff_utc=p["start"])
    with pytest.raises(ValueError):
        calculate(pack(p), pack(obs), expected_plan_sha256=digest(pack(p)), cutoff_utc=p["start"])


def test_six_months_across_year_and_withdrawal_before_start():
    p, obs = inputs()
    p.update(frozen="2019-09-01T00:00:00Z", start="2019-10-01T00:00:00Z", months=6)
    before = [{"slot": key(6000+i), "unit": s["unit"], "task": key(7000+i),
               "due": f"2019-{9+int(s['due'][5:7])}-15T18:00:00Z"}
              for i, s in enumerate(p["slots"])]
    p["slots"].extend(before)
    org = p["orgs"][0]["org"]
    obs.update(rows=[], withdrawals=[dict(target=org, at="2019-09-30T00:00:00Z")])
    assert run(p, obs, "2020-03-31T23:59:59Z")["file_status"] == "interim"
    report = run(p, obs)
    assert report["window_end"] == "2020-04-01T00:00:00Z"
    assert report["file_status"] == "gaps" and report["arms"]["memory"]["dropout"] == 12


def test_cli_valid_and_reject_duplicate_json_key(tmp_path, capsys):
    p, obs = inputs()
    plan_path, rows_path = tmp_path / "p.json", tmp_path / "o.json"
    plan_path.write_bytes(pack(p))
    obs["plan_sha256"] = digest(pack(p))
    rows_path.write_bytes(pack(obs))
    argv = [str(plan_path), str(rows_path), "--plan-sha256", obs["plan_sha256"],
            "--cutoff-utc", "2020-04-01T00:00:00Z"]
    assert main(argv) == 0
    assert json.loads(capsys.readouterr().out)["external_admitted"] is False
    rows_path.write_bytes(pack(obs).replace(b'"rows":', b'"rows": [], "rows":'))
    assert main(argv) != 0
