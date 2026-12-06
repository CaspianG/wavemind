"""Offline Brain mechanism probe on invented packing workflows, not an LM benchmark."""

import argparse
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
import hashlib
import inspect
import json
from pathlib import Path
import random
from shutil import copytree
from tempfile import TemporaryDirectory
import time

from wavemind.brain.models import BrainError, Principal
from wavemind.brain.service import BrainService


ARMS = ("growing", "frozen", "reset")
STAGES = ("old_zero", "wrong_only", "old_one", "old_three", "new_zero", "new_one", "new_three")
ROUTES = {"target": ("north", "dispatch"), "anchor": ("north", "stock"),
          "new_tenant": ("south", "dispatch"), "new_workflow": ("north", "returns")}
OWNER = Principal("fixture-reviewer")


def execute(op, units, capacity):
    """Fixed, closed instruction set; never evaluate executable text from memory."""
    if op == "round_down":
        return units // capacity
    if op == "round_up":
        return (units + capacity - 1) // capacity
    if op == "remainder":
        return units % capacity
    return None


def read(contents, units, capacity):
    """Reader has no arm, revision, expected answer, or access to the history DB."""
    prefix = "Reported steps: "
    if len(contents) == 1 and contents[0].startswith(prefix):
        return execute(contents[0][len(prefix):], units, capacity)
    return None


def expected(rule, units, capacity):
    # Independent reference world: actually fill bins, then inspect their state.
    bins = []
    for _ in range(units):
        if not bins or bins[-1] == capacity:
            bins.append(0)
        bins[-1] += 1
    if rule == "complete_groups":
        return bins.count(capacity)
    if rule == "groups_needed":
        return len(bins)
    if rule == "loose_units":
        return sum(n for n in bins if n < capacity)
    raise ValueError("unrecognized fixture rule")


def validate(rule, units, capacity, op, answer):
    """Check the observed action and exercise the reported rule on independent edge cases."""
    return answer == expected(rule, units, capacity) and all(
        execute(op, n, k) == expected(rule, n, k)
        for n, k in ((0, 4), (1, 7), (12, 4), (13, 4), (29, 6))
    )


@dataclass(frozen=True)
class Scope:
    brain: str
    project: str
    workflow: str
    reader: Principal
    reporter: Principal

    def packet(self, service, principal, units, capacity):
        return service.build_context(
            principal=principal, brain_id=self.brain, project_id=self.project,
            question=f"{self.workflow}: report quantity for {units} units at capacity {capacity}.",
        )


def _cite(service, brain, name, text):
    args = dict(principal=OWNER, brain_id=brain)
    preview = service.preview_import(**args, files=[{"name": name, "content": text.encode()}])
    source = service.commit_import(**args, preview_id=preview["id"],
                                   accepted_ids=[preview["files"][0]["id"]])["sources"][0]
    return source["citations"][0]["id"]


def _basis(service, scope, revision, *, valid_from=None):
    # Scope and revision only: no instruction, arithmetic or future probe answer.
    text = f"Apply the reviewed {scope.workflow} operating standard, revision {revision}."
    cid = _cite(service, scope.brain, f"{scope.workflow}-{revision}.txt", text)
    key = f"{scope.workflow}-standard"
    claim = dict(id=f"{key}-{revision}", key=key, kind="goal", content=text,
                 citation_ids=[cid], entity_ids=[scope.project])
    if revision == 2:
        claim.update(supersedes=f"{key}-1", valid_from=valid_from)
    args = dict(principal=OWNER, brain_id=scope.brain)
    service.propose_claims(**args, claims=[claim])
    reviewed, = service.review_claims(**args, claim_ids=[claim["id"]], action="approve")
    if reviewed["status"] != "active":
        raise ValueError(f"{claim['id']} did not activate: {reviewed.get('pending_reason', reviewed['status'])}")
    service.drain_outbox()
    if revision == 2:
        packet = scope.packet(service, scope.reader, 10, 4)
        if [c["id"] for c in packet["claims"]] != [claim["id"]]:
            raise ValueError(f"{claim['id']} is not the current governing claim")


def _setup(service):
    scopes, tenants = {}, {}
    for name, (tenant, workflow) in ROUTES.items():
        if tenant not in tenants:
            brain = service.create_brain(principal=OWNER, title=tenant)["id"]
            agents = []
            for role, ops in (("reader", {"read"}), ("editor", {"read", "record_outcome"})):
                actor = Principal(f"{tenant}-{role}", "agent", frozenset({brain}), frozenset(ops))
                service.set_member(principal=OWNER, brain_id=brain, identity=actor.identity, role=role)
                agents.append(actor)
            tenants[tenant] = (brain, *agents)
        brain, reader, reporter = tenants[tenant]
        args = dict(principal=OWNER, brain_id=brain)
        cid = _cite(service, brain, workflow + ".txt", workflow + " workflow.")
        pid = service.create_entity(**args, kind="project", name=workflow, citation_ids=[cid])["id"]
        service.review_records(**args, record_type="entity", record_ids=[pid], action="approve")
        scopes[name] = Scope(brain, pid, workflow, reader, reporter)
        _basis(service, scopes[name], 1)
    return scopes


def _register_validator(service):
    worlds = {}

    def adjudicate(context):
        receipt, steps = context["receipt"], context["outcome"]["procedure"]
        rule, units, capacity = worlds[receipt["run_id"]]
        prefix = "Report quantity "
        action = receipt["action"]
        if len(steps) != 1 or not action.startswith(prefix) or not action[len(prefix):].isdigit():
            return False
        return validate(rule, units, capacity, steps[0], int(action[len(prefix):]))

    service.register_outcome_verifier(verifier_id="bin-simulator", source="test", callback=adjudicate)
    return worlds


def _train(service, worlds, scope, name, rule, op, inputs, log):
    for units, capacity in inputs:
        run = f"history-{units}-{capacity}"
        worlds[run] = rule, units, capacity
        answer = execute(op, units, capacity)
        packet = scope.packet(service, scope.reporter, units, capacity)
        args = dict(principal=scope.reporter, brain_id=scope.brain)
        receipt = service.begin_action(**args, packet_id=packet["id"], run_id=run,
                                       action=f"Report quantity {answer}")
        observed = dict(run_id=run, units=units, capacity=capacity, reported=op, answer=answer,
                        scope=name, rule=rule, expected=expected(rule, units, capacity))
        cid = _cite(service, scope.brain, run + ".json.txt", json.dumps(observed, sort_keys=True))
        outcome = service.record_outcome(
            **args, receipt_id=receipt["id"],
            outcome=dict(idempotency_key=run, summary=f"Report {scope.workflow} quantity",
                         procedure=[op], evidence_citation_ids=[cid]),
        )
        decision = service.verify_outcome_with(
            principal=OWNER, brain_id=scope.brain, outcome_id=outcome["id"],
            verifier_id="bin-simulator", evidence_citation_ids=[cid],
        )
        service.drain_outbox()
        verification = decision["verification"]
        log.append(dict(observed, verified_success=verification["success"],
                        verification_mode=verification["mode"]))


def _old_reference(service, scope):
    packet = scope.packet(service, scope.reader, 10, 4)
    if len(packet["experiences"]) != 1:
        return None
    return service.prepare_handoff(principal=scope.reader, brain_id=scope.brain, packet_id=packet["id"],
                                   procedure_id=packet["experiences"][0]["id"])


def _try_old(service, scope, reference):
    if reference is None:
        return "not_observed"
    try:
        service.resume_handoff(principal=scope.reader, brain_id=scope.brain, reference=reference,
                               question="dispatch quantity")
    except BrainError as error:
        if error.code != "not_found":
            raise
        return error.code
    return "still_usable"


def checks(rows, training, old_reference):
    """Mechanism gates on scopes, evidence, outputs and revocation; no overall score gate."""
    groups = Counter((r["rule"], r["reported"], r["verified_success"])
                     for r in training if r["scope"] == "target")
    result = {
        "executable_outcome_validation": groups == {
            ("complete_groups", "remainder", False): 3, ("complete_groups", "round_down", True): 3,
            ("groups_needed", "round_down", False): 3, ("groups_needed", "round_up", True): 3},
        "revoked_old_reference": old_reference == "not_found",
        "complete_paired_grid": False,
    }
    cells = Counter((r["stage"], r["arm"], r["scope"]) for r in rows)
    result["complete_paired_grid"] = (
        set(cells) == {(s, a, k) for s in STAGES for a in ARMS for k in ROUTES}
        and len(set(cells.values())) == 1
        and all(n == 1 for n in Counter((r["arm"], r["case_id"]) for r in rows).values())
        and len({(r["case_id"], r["stage"], r["scope"], r["units"], r["capacity"])
                 for r in rows}) * len(ARMS) == len(rows)
    )
    for row in rows:
        scope, arm, stage = row["scope"], row["arm"], row["stage"]
        op = None
        if scope == "anchor":
            check = "frozen_anchor_and_clean_reset"
            op = "remainder" if arm != "reset" else None
        elif scope in ("new_tenant", "new_workflow"):
            check = "untrained_scopes_isolated"
        elif arm == "growing" and stage in ("old_three", "new_three"):
            check = "usable_after_three"
            op = "round_down" if stage == "old_three" else "round_up"
        else:
            check = "no_wrong_stale_or_premature_procedure"
        passed = ((row["retrieved"] == [] and row["answer"] is None) if op is None else
                  (row["retrieved"] == ["Reported steps: " + op] and row["success"]))
        result[check] = result.get(check, True) and passed
    return result


def run_probe(seed=1977, cases_per_scope=2):
    if type(seed) is not int or type(cases_per_scope) is not int or not 1 <= cases_per_scope <= 8:
        raise ValueError("integer seed and 1..8 cases per scope required")
    # Diagnostic nonmultiples distinguish all three operations. No repeated operands.
    pool = [(q * k + r, k) for k in range(4, 13) for q in range(16, 32) for r in range(1, k)]
    random.Random(seed).shuffle(pool)
    training, rows = [], []
    old_reference = None
    with TemporaryDirectory(prefix="verified-curve-") as directory:
        root = Path(directory)
        clean, growing, frozen = (root / n for n in ("clean", "growing", "frozen"))
        with closing(BrainService(clean)) as service:
            scopes = _setup(service)
        target = scopes["target"]
        copytree(clean, growing)
        with closing(BrainService(growing)) as service:
            _train(service, _register_validator(service), scopes["anchor"], "anchor", "loose_units", "remainder",
                   [pool.pop() for _ in range(3)], training)
        # Clone closed stores only. Frozen keeps the shared pre-period experience.
        copytree(growing, frozen)
        with closing(BrainService(growing)) as grow, closing(BrainService(frozen)) as fixed:
            worlds = _register_validator(grow)
            for index, stage in enumerate(STAGES):
                revised = stage.startswith("new_")
                rule = "groups_needed" if revised else "complete_groups"
                if stage == "new_zero":
                    cutover = time.time()
                    with closing(BrainService(clean)) as baseline:
                        for service in (grow, fixed, baseline):
                            _basis(service, target, 2, valid_from=cutover)
                    revocation = _try_old(grow, target, old_reference)
                attempts = {
                    "wrong_only": (3, "remainder"), "old_one": (1, "round_down"),
                    "old_three": (2, "round_down"), "new_zero": (3, "round_down"),
                    "new_one": (1, "round_up"), "new_three": (2, "round_up"),
                }
                if stage in attempts:
                    count, op = attempts[stage]
                    _train(grow, worlds, target, "target", rule, op, [pool.pop() for _ in range(count)],
                           training)
                if stage == "old_three":
                    old_reference = _old_reference(grow, target)
                with TemporaryDirectory(dir=root) as reset_dir:
                    reset = Path(reset_dir) / "reset"
                    copytree(clean, reset)
                    with closing(BrainService(reset)) as empty:
                        for name, scope in scopes.items():
                            for _ in range(cases_per_scope):
                                units, capacity = pool.pop()
                                case_id = f"probe-{units}-{capacity}"
                                # Untrained controls have hidden target rules too: abstention
                                # is a non-solution, measured separately from non-leakage.
                                gold = expected(rule if name == "target" else "loose_units", units, capacity)
                                for arm, service in zip(ARMS, (grow, fixed, empty)):
                                    packet = scope.packet(service, scope.reader, units, capacity)
                                    contents = [e["content"] for e in packet["experiences"]]
                                    answer = read(contents, units, capacity)
                                    rows.append(dict(stage=stage, checkpoint=index, case_id=case_id, arm=arm,
                                                     scope=name, tenant=ROUTES[name][0], workflow=scope.workflow,
                                                     units=units, capacity=capacity, retrieved=contents,
                                                     answer=answer, expected=gold, success=answer == gold))
    gates = checks(rows, training, revocation)
    scores = {stage: {arm: sum(r["success"] for r in rows if r["stage"] == stage and r["arm"] == arm)
                      for arm in ARMS} for stage in STAGES}
    reader_source = inspect.getsource(execute) + inspect.getsource(read)
    return dict(schema="wavemind.scripted_learning_curve.v1", label="invented_fixture_not_final",
                clock="ordered events, not elapsed calendar time", seed=seed, cases_per_scope=cases_per_scope,
                reader_sha256=hashlib.sha256(reader_source.encode()).hexdigest(),
                training=training, rows=rows, stage_scores=scores, cases_per_stage_arm=4 * cases_per_scope,
                old_reference_after_supersession=revocation, checks=gates,
                decision="go" if all(gates.values()) else "no_go")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=1977)
    parser.add_argument("--cases-per-scope", type=int, choices=range(1, 9), default=2)
    args = parser.parse_args(argv)
    report = run_probe(args.seed, args.cases_per_scope)
    print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))
    return int(report["decision"] == "no_go")


if __name__ == "__main__":
    raise SystemExit(main())
