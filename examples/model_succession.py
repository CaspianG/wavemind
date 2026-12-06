"""Two independent local models, no shared transcript, keys, or external actions."""

import argparse
import json
import secrets
import sys
import tempfile
from pathlib import Path
from urllib.request import ProxyHandler, build_opener, Request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from wavemind.brain.auth import BrainAuth
from wavemind.brain.models import BrainError
from wavemind.brain.service import BrainService


def add_evidence(service, owner, brain, text):
    preview = service.preview_import(
        principal=owner,
        brain_id=brain,
        files=[{"name": "record.txt", "content": text.encode()}],
    )
    source = service.commit_import(
        principal=owner,
        brain_id=brain,
        preview_id=preview["id"],
        accepted_ids=[preview["files"][0]["id"]],
    )
    return source["sources"][0]


def experiment(directory, choose, *, before_resume=None):
    """The verifier is the synthetic dispatch desk, not either model."""
    auth = BrainAuth(directory)
    owner = auth.authenticate(auth.bootstrap_owner())
    service = BrainService(directory, bootstrap_owner=owner.identity)
    try:
        brain = service.create_brain(principal=owner, title="Example dispatch desk")[
            "id"
        ]
        scope = dict(
            principal=owner, brain_ids=[brain], operations=["read", "record_outcome"]
        )
        first = auth.issue_agent(**scope, label="Outgoing model")
        second = auth.issue_agent(**scope, label="Incoming model")
        a = auth.authenticate(first["token"])
        route = secrets.choice(["AMBER", "INDIGO", "JADE", "COPPER"])
        steps = [f"Route damaged parcels to the {route} desk"]
        policy = "Check damaged parcel routing before dispatch."
        origin = add_evidence(service, owner, brain, policy)
        cid = origin["citations"][0]["id"]
        service.propose_claims(
            principal=owner,
            brain_id=brain,
            claims=[
                dict(
                    id="dispatch",
                    kind="goal",
                    key="parcel",
                    content=policy,
                    citation_ids=[cid],
                )
            ],
        )
        service.review_claims(
            principal=owner, brain_id=brain, claim_ids=["dispatch"], action="approve"
        )
        query = dict(brain_id=brain, question="How should we route a damaged parcel?")
        # Reserve independent cases on the same governing basis before collecting results.
        receipts = []
        for i in range(3):
            packet = service.build_context(principal=a, **query)
            receipts.append(
                service.begin_action(
                    principal=a,
                    brain_id=brain,
                    packet_id=packet["id"],
                    run_id=f"dispatch-{i}",
                    action="Select a route for this case",
                )
            )

        def finish(principal, receipt, actual, case):
            passed = actual == route
            evidence = add_evidence(
                service,
                owner,
                brain,
                f"Dispatch desk {case}: route {actual}, {'accepted' if passed else 'rejected'}.",
            )
            eid = evidence["citations"][0]["id"]
            outcome = service.record_outcome(
                principal=principal,
                brain_id=brain,
                receipt_id=receipt["id"],
                outcome=dict(
                    idempotency_key=case,
                    summary=f"Selected {actual}",
                    procedure=[f"Route damaged parcels to the {actual} desk"],
                    evidence_citation_ids=[eid],
                ),
            )
            service.verify_outcome(
                principal=owner,
                brain_id=brain,
                outcome_id=outcome["id"],
                success=passed,
                evidence_citation_ids=[eid],
            )
            service.drain_outbox()
            return passed

        previous = [
            finish(a, rec, choose("outgoing", " ".join(steps), i), f"A-{i}")
            for i, rec in enumerate(receipts)
        ]
        if not all(previous):
            return dict(status="failed", stage="outgoing_task", outgoing=previous)
        packet = service.build_context(principal=a, **query)
        if len(packet["experiences"]) != 1:
            return dict(status="failed", stage="promotion", outgoing=previous)
        pid = packet["experiences"][0]["id"]
        ref = service.prepare_handoff(
            principal=a, brain_id=brain, packet_id=packet["id"], procedure_id=pid
        )
        auth.revoke_token(principal=owner, token_id=first["token_id"])
        service.close()
        service = BrainService(directory, bootstrap_owner=owner.identity)
        b = auth.authenticate(second["token"])
        if before_resume is not None:
            before_resume(service, brain)
        blind = choose("incoming", "", 4)
        from time import perf_counter

        started = perf_counter()
        handoff = service.resume_handoff(principal=b, **query, reference=ref)
        resume_ms = round((perf_counter() - started) * 1000, 3)
        receipt = service.begin_handoff_action(
            principal=b,
            brain_id=brain,
            packet_id=handoff["packet_id"],
            procedure_id=pid,
            run_id="replacement",
        )
        actual = choose("incoming", handoff["procedure"]["content"], 4)
        passed = finish(b, receipt, actual, "B-4")
        service.change_source(
            principal=owner, brain_id=brain, source_id=origin["id"], action="revoke"
        )
        try:
            service.resume_handoff(principal=b, **query, reference=ref)
        except BrainError as err:
            revoked = err.code in ("not_found", "context_pending")
        else:
            revoked = False
        return dict(
            status="pass" if passed and revoked and blind == "UNKNOWN" else "failed",
            outgoing=previous,
            expected=route,
            incoming_without_evidence=blind,
            incoming_with_evidence=actual,
            cited_sources=len(set(handoff["procedure"]["citation_ids"])),
            revoked_procedure_blocked=revoked,
            resume_ms=resume_ms,
        )
    finally:
        service.close()
        auth.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outgoing", required=True)
    parser.add_argument("--incoming", required=True)
    parser.add_argument("--port", type=int, default=11434)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("invalid local port")
    base = f"http://127.0.0.1:{args.port}/api/"
    http = build_opener(ProxyHandler({}))
    with http.open(base + "tags", timeout=10) as response:
        installed = {m["name"]: m["digest"] for m in json.load(response)["models"]}
    models = dict(outgoing=args.outgoing, incoming=args.incoming)
    if (
        any(m not in installed for m in models.values())
        or installed[args.outgoing] == installed[args.incoming]
    ):
        parser.error("select two installed models with different digests")
    options = dict(
        temperature=0, seed=7, num_ctx=1024, num_predict=48, num_gpu=0, num_thread=2
    )

    def choose(role, evidence, case):
        body = dict(
            model=models[role],
            messages=[
                dict(
                    role="user",
                    content=(
                        f"Case {case}: damaged parcel. Which routing desk does the procedure specify? "
                        "Return its single uppercase name. If no procedure is provided, return UNKNOWN. "
                        f"Supplied procedure: {evidence or '(none)'}"
                    ),
                )
            ],
            format=dict(
                type="object",
                properties=dict(desk=dict(type="string")),
                required=["desk"],
            ),
            stream=False,
            options=options,
            keep_alive=0,
        )
        if models[role].startswith("qwen3:"):
            body["think"] = False
        request = Request(
            base + "chat",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with http.open(request, timeout=120) as response:
            result = json.load(response)
        if not result.get("done") or result.get("model") != models[role]:
            raise RuntimeError("Incomplete or unexpected local model response")
        return json.loads(result["message"]["content"])["desk"].strip().upper()

    with tempfile.TemporaryDirectory() as directory:
        result = experiment(Path(directory), choose)
    result["models"] = {
        role: dict(name=m, digest=installed[m]) for role, m in models.items()
    }
    print(json.dumps(result, indent=2))
    return int(result["status"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
