"""Detached signatures enter Brain through the same authoritative outcome transaction."""

import builtins
import hashlib
import json
import secrets
import time
from types import SimpleNamespace

import pytest

from wavemind.brain.attestations import SignedOutcomePolicy, outcome_subject
from wavemind.brain.models import BrainError, Principal
from wavemind.brain.service import BrainService
from .test_experience_bridge import (
    action_fixture as action_fixture,
    import_text,
    payload,
)


def canonical(obj):
    # Independent producer encoding, not the verifier's serialization routine.
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()


@pytest.fixture
def harness(action_fixture):
    ed = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
    s, owner, agent, brain, _, _ = action_fixture
    key = ed.Ed25519PrivateKey.generate()
    policy_hash = hashlib.sha256(b"runner-policy-v1").hexdigest()

    def configure(service=s, signer="result-runner"):
        service.configure_signed_outcomes(
            SignedOutcomePolicy(
                tenant_id="tenant-A",
                brain_id=brain,
                signer_id=signer,
                public_key=key.public_key().public_bytes_raw(),
                policy_sha256=policy_hash,
            )
        )

    def prepare(*, reporter=agent, success=True, nonce=None, run=None, steps=True):
        run = run or secrets.token_hex(8)
        p = s.build_context(principal=agent, brain_id=brain, question="orchard")
        r = s.begin_action(
            principal=agent,
            brain_id=brain,
            packet_id=p["id"],
            run_id=run,
            action="Check orchard",
        )
        cid = import_text(s, owner, brain, "Runner log " + secrets.token_hex(8))[
            "citations"
        ][0]["id"]
        report = payload(cid)
        if not steps:
            report["procedure"] = []
        o = s.record_outcome(
            principal=reporter, brain_id=brain, receipt_id=r["id"], outcome=report
        )
        c = s.read_citation(principal=owner, brain_id=brain, citation_id=cid)

        def sha(value):
            return hashlib.sha256(canonical(value)).hexdigest()

        report = {**report, "reporter_id": reporter.identity}
        subject = dict(
            brain_id=brain,
            outcome_id=o["id"],
            receipt_id=r["id"],
            task_sha256=sha(
                dict(
                    question="orchard",
                    project_id=None,
                    action="Check orchard",
                    run_id=run,
                )
            ),
            receipt_sha256=sha(r),
            report_sha256=sha(report),
            evidence_sha256=sha([c]),
        )
        assert subject == outcome_subject(
            packet=p, receipt=r, outcome_id=o["id"], report=report, evidence=[c]
        )
        now = int(time.time())
        body = dict(
            subject,
            schema="wavemind.brain.signed-outcome.v1",
            tenant_id="tenant-A",
            signer_id="result-runner",
            policy_sha256=policy_hash,
            issued_at=now,
            expires_at=now + 90,
            nonce=nonce or secrets.token_hex(16),
            success=success,
        )
        args = dict(
            principal=owner,
            brain_id=brain,
            outcome_id=o["id"],
            evidence_citation_ids=[cid],
        )
        return body, args

    def submit(body, args, *, service=s, signature=None):
        wire = canonical(body) if isinstance(body, dict) else body
        sig = key.sign(wire) if signature is None else signature
        return service.verify_signed_outcome(**args, envelope=wire, signature=sig)

    return SimpleNamespace(
        s=s,
        owner=owner,
        agent=agent,
        brain=brain,
        ed=ed,
        key=key,
        configure=configure,
        prepare=prepare,
        submit=submit,
    )


@pytest.mark.parametrize("success", [True, False])
def test_real_signature_to_outbox_and_audit(harness, success):
    h = harness
    body, args = h.prepare(success=success)
    with pytest.raises(BrainError):
        h.submit(body, args)  # opt-in, no ambient key trust
    h.configure()
    result = h.submit(body, args)
    assert result["status"] == ("verified" if success else "failed")
    verification = result["verification"]
    assert verification["mode"] == "signed_attestation"
    assert verification["success"] is success
    audit = verification["attestation"]
    h.key.public_key().verify(
        bytes.fromhex(audit["signature_hex"]), canonical(audit["envelope"])
    )
    assert audit["envelope"] == body
    assert result["integration_status"] == "pending"
    assert h.s.drain_outbox()["pending"] == 0
    reviewed = h.s.review_experience(principal=h.owner, brain_id=h.brain)["outcomes"]
    assert reviewed[0]["integration_status"] == "completed"
    with pytest.raises(BrainError):
        h.submit(body, args)


def test_signed_controls_leave_no_authority_until_valid(harness):
    h = harness
    h.configure()
    body, args = h.prepare()
    old_signature = h.key.sign(canonical(body))
    with pytest.raises(BrainError):
        h.submit(dict(body, success=False), args, signature=old_signature)
    rogue = h.ed.Ed25519PrivateKey.generate()
    with pytest.raises(BrainError):
        h.submit(body, args, signature=rogue.sign(canonical(body)))
    for bad_signature in (None, b"", b"x" * 65, "encoded-signature"):
        with pytest.raises(BrainError):
            h.s.verify_signed_outcome(
                **args, envelope=canonical(body), signature=bad_signature
            )
    changes = {
        "tenant_id": "tenant-B",
        "brain_id": "another",
        "outcome_id": "other",
        "receipt_id": "other",
        "receipt_sha256": "0" * 64,
        "task_sha256": "0" * 64,
        "report_sha256": "0" * 64,
        "evidence_sha256": "0" * 64,
        "policy_sha256": "0" * 64,
        "signer_id": "other",
        "issued_at": body["issued_at"] + 40,
        "expires_at": body["issued_at"],
        "success": 1,
        "nonce": "short",
        "schema": "v2",
        "unexpected": True,
    }
    for field, value in changes.items():
        with pytest.raises(BrainError):
            h.submit(dict(body, **{field: value}), args)
    with pytest.raises(BrainError):
        h.submit({k: v for k, v in body.items() if k != "success"}, args)
    for wire in (
        canonical(body) + b" ",
        b'{"a":0,' + canonical(body)[1:],
        b'{"success":false,' + canonical(body)[1:],
        b"{" * 5000,
        b"\xff",
        b"[]",
    ):
        with pytest.raises(BrainError):
            h.submit(wire, args)
    for principal in (h.agent, Principal("owner", source_refs=frozenset())):
        with pytest.raises(BrainError, match="Resource not found"):
            h.submit(body, dict(args, principal=principal))
    assert (
        h.s.review_experience(principal=h.owner, brain_id=h.brain)["outcomes"][0][
            "status"
        ]
        == "unverified"
    )
    assert h.submit(body, args)["status"] == "verified"


def test_fresh_signature_cannot_reuse_run_or_incomplete_nonce(harness):
    h = harness
    h.configure()
    body, args = h.prepare(run="one-run", steps=False)
    assert h.submit(body, args)["integration_status"] == "incomplete"
    for options in ({"run": "one-run"}, {"nonce": body["nonce"]}):
        second, other = h.prepare(**options)
        with pytest.raises(BrainError):
            h.submit(second, other)


def test_nonce_is_durable_and_atomic_across_outcomes(harness, tmp_path):
    h = harness
    h.configure()
    first, a = h.prepare()
    second, b = h.prepare(nonce=first["nonce"])
    h.submit(first, a)
    reopened = BrainService(tmp_path)
    try:
        h.configure(reopened)
        with pytest.raises(BrainError):
            h.submit(second, b, service=reopened)
        assert (
            h.submit(dict(second, nonce=secrets.token_hex(16)), b, service=reopened)[
                "status"
            ]
            == "verified"
        )
    finally:
        reopened.close()


def test_reporter_cannot_self_verify_and_signer_cannot_be_actor(harness):
    h = harness
    body, args = h.prepare(reporter=h.owner)
    h.configure()
    with pytest.raises(BrainError):
        h.submit(body, args)
    body, args = h.prepare()
    h.configure(signer=h.agent.identity)
    with pytest.raises(BrainError):
        h.submit(dict(body, signer_id=h.agent.identity), args)


def test_missing_optional_dependency_is_not_a_fallback(monkeypatch):
    original = builtins.__import__

    def no_crypto(name, *args, **kwargs):
        if name.startswith("cryptography"):
            raise ModuleNotFoundError(name)
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_crypto)
    with pytest.raises(RuntimeError, match=r"wavemind\[signed-outcomes\]"):
        SignedOutcomePolicy(
            tenant_id="t",
            brain_id="b",
            signer_id="s",
            public_key=b"k" * 32,
            policy_sha256="0" * 64,
        )


def test_stale_status_cannot_be_resurrected_by_a_valid_signature(harness):
    h = harness
    h.configure()
    body, args = h.prepare()
    c = h.s.read_citation(
        principal=h.owner,
        brain_id=h.brain,
        citation_id=args["evidence_citation_ids"][0],
    )
    h.s.set_source_access(
        principal=h.owner, brain_id=h.brain, source_id=c["source_id"], readers=[]
    )
    with pytest.raises(BrainError):
        h.submit(body, args)
    review = h.s.review_experience(principal=h.owner, brain_id=h.brain)
    assert review["outcomes"][0]["status"] == "revoked"
    assert review["outcomes"][0]["verification"] is None


def test_expired_proof_and_packet_checked_independently(harness, monkeypatch):
    h = harness
    h.configure()
    body, args = h.prepare()
    monkeypatch.setattr(time, "time", lambda: body["expires_at"])
    with pytest.raises(BrainError):
        h.submit(body, args)
    later = body["issued_at"] + 86400
    monkeypatch.setattr(time, "time", lambda: later)
    with pytest.raises(BrainError):
        h.submit(dict(body, issued_at=later, expires_at=later + 60), args)


def test_live_procedure_from_signed_runs_still_respects_revocation(harness):
    h = harness
    h.configure()
    for _ in range(3):
        body, args = h.prepare()
        h.submit(body, args)
        h.s.drain_outbox()
    query = dict(principal=h.agent, brain_id=h.brain, question="orchard")
    assert len(h.s.build_context(**query)["experiences"]) == 1
    c = h.s.read_citation(
        principal=h.owner,
        brain_id=h.brain,
        citation_id=args["evidence_citation_ids"][0],
    )
    h.s.set_source_access(
        principal=h.owner, brain_id=h.brain, source_id=c["source_id"], readers=[]
    )
    assert h.s.build_context(**query)["experiences"] == []
