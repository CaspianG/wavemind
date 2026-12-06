"""Opt-in detached Ed25519 verification. No signing or key discovery in Brain."""

import hashlib
import json
import re
import time
from dataclasses import dataclass, field

from .access import require_access
from .experience_records import (
    basis_origins,
    digest,
    encode,
    historical_receipt,
    live_basis,
    origins_for,
)
from .models import BrainError, Principal
from .store import record_change


SCHEMA = "wavemind.brain.signed-outcome.v1"
RENEWAL_SCHEMA = "wavemind.brain.signed-action-renewal.v1"
MAX_ENVELOPE_BYTES = 4096
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_NONCE = re.compile(r"[0-9a-f]{32}")
MAX_CRITICAL_SUPPORT = 64


def rejected():
    return BrainError("invalid_attestation", "Signed outcome attestation rejected.")


@dataclass(frozen=True)
class SignedOutcomePolicy:
    """Trusted host configuration for one Brain; the runner holds the private key."""

    tenant_id: str
    brain_id: str
    signer_id: str
    policy_sha256: str
    public_key: bytes = field(repr=False)
    max_age_seconds: int = 300
    _key: object = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        if not (
            all(
                type(v) is str and _ID.fullmatch(v)
                for v in (self.tenant_id, self.brain_id, self.signer_id)
            )
            and type(self.policy_sha256) is str
            and _SHA256.fullmatch(self.policy_sha256)
            and type(self.public_key) is bytes
            and len(self.public_key) == 32
            and type(self.max_age_seconds) is int
            and 1 <= self.max_age_seconds <= 3600
        ):
            raise ValueError("Invalid signed outcome trust policy.")
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import (
                Ed25519PublicKey,
            )
        except ImportError as exc:
            raise RuntimeError(
                "Signed outcomes require wavemind[signed-outcomes]."
            ) from exc
        object.__setattr__(
            self, "_key", Ed25519PublicKey.from_public_bytes(self.public_key)
        )


def outcome_subject(*, packet, receipt, outcome_id, report, evidence):
    """Reproducible binding for a producer and the authoritative Brain snapshot."""
    return {
        "brain_id": packet["brain_id"],
        "outcome_id": outcome_id,
        "receipt_id": receipt["id"],
        "receipt_sha256": digest(receipt),
        "task_sha256": digest(
            {
                "question": packet["question"],
                "project_id": packet["project_id"],
                "action": receipt["action"],
                "run_id": receipt["run_id"],
            }
        ),
        "report_sha256": digest(
            {
                k: report[k]
                for k in (
                    "reporter_id",
                    "idempotency_key",
                    "summary",
                    "procedure",
                    "evidence_citation_ids",
                )
            }
        ),
        "evidence_sha256": digest(sorted(evidence, key=lambda c: c["id"])),
    }


def _verify_detached(
    policy, *, subject, envelope, signature, earliest, now, schema=SCHEMA
):
    """Accept only the unique canonical representation of the expected flat object."""
    from cryptography.exceptions import InvalidSignature

    if not (
        type(envelope) is bytes
        and 0 < len(envelope) <= MAX_ENVELOPE_BYTES
        and type(signature) is bytes
        and len(signature) == 64
    ):
        raise rejected()
    try:
        policy._key.verify(signature, envelope)
        obj = json.loads(envelope.decode("ascii"))
        start, end = obj["issued_at"], obj["expires_at"]
        if not (
            type(start) is int
            and type(end) is int
            and int(earliest) <= start <= now < end <= start + policy.max_age_seconds
            and type(obj["success"]) is bool
            and type(obj["nonce"]) is str
            and _NONCE.fullmatch(obj["nonce"])
        ):
            raise rejected()
        expected = {
            **subject,
            "schema": schema,
            "signer_id": policy.signer_id,
            "tenant_id": policy.tenant_id,
            "policy_sha256": policy.policy_sha256,
            "issued_at": start,
            "expires_at": end,
            "nonce": obj["nonce"],
            "success": obj["success"],
        }
        # Comparing bytes, not Python objects, rejects duplicate keys, alternate
        # encodings, unknown fields and JSON booleans substituted for integers.
        if (
            subject["brain_id"] != policy.brain_id
            or encode(expected).encode() != envelope
        ):
            raise rejected()
    except (InvalidSignature, KeyError, TypeError, ValueError, RecursionError):
        raise rejected() from None
    return {
        "envelope": expected,
        "signature_hex": signature.hex(),
        "public_key_sha256": hashlib.sha256(policy.public_key).hexdigest(),
        "accepted_at": int(now),
    }


def verify_for_outcome(
    conn, policy, *, principal, row, data, receipt, packet, evidence, signed
):
    """Signed admission is stricter than historical owner/callback verification."""
    participants = (packet["principal_id"], data["reporter_id"])
    now = time.time()
    if (
        policy is None
        or policy.signer_id in participants
        or principal.identity in participants
        or row["status"] != "unverified"
        or data["verification"] is not None
        or not evidence
        or not set(data["evidence_citation_ids"]) <= {c["id"] for c in evidence}
        or packet["expires_at"] <= now
        or not live_basis(
            conn, principal=principal, brain_id=row["brain_id"], data=data, moment=now
        )[0]
    ):
        raise rejected()
    _require_current_evidence(conn, row["brain_id"], evidence)
    return _verify_detached(
        policy,
        subject=outcome_subject(
            packet=packet,
            receipt=receipt,
            outcome_id=row["id"],
            report=data,
            evidence=evidence,
        ),
        envelope=signed[0],
        signature=signed[1],
        earliest=row["created_at"],
        now=now,
    )


def _require_current_evidence(conn, brain_id, evidence):
    for c in evidence:
        if not conn.execute(
            "SELECT 1 FROM source_versions v JOIN sources s ON "
            "s.brain_id=v.brain_id AND s.id=v.source_id WHERE v.brain_id=? "
            "AND v.source_id=? AND v.version=? AND v.status='active' AND s.status='active'",
            (brain_id, c["source_id"], c["version"]),
        ).fetchone():
            raise rejected()


def _check_support(
    bridge, conn, policy, principal, brain_id, oid, now, renewal_history
):
    from .experience_bridge import citations

    row, data = bridge._outcome(conn, principal, brain_id, oid)
    verification = data.get("verification")
    if (
        row["status"] != "verified"
        or data["integration_status"] != "completed"
        or not isinstance(verification, dict)
        or verification.get("mode") != "signed_attestation"
        or verification.get("success") is not True
        or verification.get("source") != "tool"
    ):
        raise rejected()
    receipt, packet, parents = historical_receipt(
        conn, principal=principal, brain_id=brain_id, receipt_id=row["receipt_id"]
    )
    reporter_and_actor = {data["reporter_id"], packet["principal_id"]}
    if (
        policy.signer_id in reporter_and_actor
        or row["verifier_id"] in reporter_and_actor
        or packet["experiences"]
        or any(kind in ("outcome", "receipt") for kind, _, _ in parents)
    ):
        raise rejected()
    try:
        proof = verification["attestation"]
        pins = (policy, *(renewal_history or ()))
        historical = next(
            (
                pin
                for pin in pins
                if verification["verifier"] == pin.signer_id
                and proof["public_key_sha256"]
                == hashlib.sha256(pin.public_key).hexdigest()
            ),
            None,
        )
        if historical is None or historical.signer_id in reporter_and_actor:
            raise rejected()
        submitter = Principal(**data["_verifier_principal"])
        if submitter.identity != row["verifier_id"]:
            raise rejected()
        support_sources = {
            sid for _, _, sid in origins_for(conn, brain_id, "outcome", oid)
        }
        require_access(conn, submitter, brain_id, "verify_outcome", support_sources)
        require_access(conn, submitter, brain_id, "read", support_sources)
        evidence = citations(
            conn, principal, brain_id, verification["evidence_citation_ids"]
        )
        if not evidence or not set(data["evidence_citation_ids"]) <= {
            c["id"] for c in evidence
        }:
            raise rejected()
        _require_current_evidence(conn, brain_id, evidence)
        wire = encode(proof["envelope"]).encode()
        sig = proof["signature_hex"]
        accepted = proof["accepted_at"]
        if (
            type(sig) is not str
            or len(sig) != 128
            or type(accepted) is not int
            or not accepted <= data["_verified_at"] <= now
        ):
            raise rejected()
        checked = _verify_detached(
            historical,
            subject=outcome_subject(
                packet=packet,
                receipt=receipt,
                outcome_id=oid,
                report=data,
                evidence=evidence,
            ),
            envelope=wire,
            signature=bytes.fromhex(sig),
            earliest=row["created_at"],
            now=accepted,
        )
        envelope = checked["envelope"]
        if (
            proof != checked
            or envelope["success"] is not True
            or (
                renewal_history is None
                and not envelope["issued_at"] <= now < envelope["expires_at"]
            )
        ):
            raise rejected()
        keys = [
            digest(
                [
                    "signed-outcome-nonce-v1",
                    historical.tenant_id,
                    historical.signer_id,
                    envelope["nonce"],
                ]
            ),
            digest(["run", receipt["run_id"]]),
            digest(["receipt", receipt["id"]]),
            *(digest(["citation", c["id"]]) for c in evidence),
            *(digest(["evidence_content", c["text"]]) for c in evidence),
        ]
        placeholders = ",".join("?" for _ in keys)
        owned = conn.execute(
            f"SELECT count(*) FROM brain_experience_evidence WHERE brain_id=? AND outcome_id=? AND key IN ({placeholders})",
            (brain_id, oid, *keys),
        ).fetchone()[0]
        if owned != len(set(keys)):
            raise rejected()
        return data["procedure"], checked
    except (KeyError, TypeError, ValueError, RecursionError):
        raise rejected() from None


def _review_action(
    bridge,
    conn,
    policy,
    *,
    principal,
    brain_id,
    receipt_id,
    expected_run_id,
    expected_procedure_id,
    renewal_history=None,
):
    """Rebuild a signed-only dispatch decision, never promote a generic packet label."""
    from .context import validate_persisted_packet
    from .handoff import select_procedure

    receipt, _, parents = historical_receipt(
        conn, principal=principal, brain_id=brain_id, receipt_id=receipt_id
    )
    packet = validate_persisted_packet(
        conn, principal=principal, brain_id=brain_id, packet_id=receipt["packet_id"]
    )
    pid = receipt.get("procedure_id")
    if (
        policy is None
        or (renewal_history is not None and policy.signer_id == principal.identity)
        or type(pid) is not str
        or type(expected_procedure_id) is not str
        or pid != expected_procedure_id
        or type(expected_run_id) is not str
        or receipt["run_id"] != expected_run_id
        or receipt["action"] != "Apply verified procedure " + pid
        or not packet.get("handoff_anchor")
        or len(packet["experiences"]) != 1
    ):
        raise rejected()
    selected, _ = select_procedure(packet, pid)
    anchor = packet["handoff_anchor"]
    created = conn.execute(
        "SELECT created_at FROM packets WHERE brain_id=? AND id=?",
        (brain_id, packet["id"]),
    ).fetchone()[0]
    if (
        anchor != selected.get("anchor_outcome_id")
        or created != packet["moment"]
        or any(
            kind in ("receipt", "outcome")
            for kind, _, _ in basis_origins(
                conn, principal=principal, brain_id=brain_id, packet=packet
            )
        )
    ):
        raise rejected()
    # Bound proof work before asking the existing compiler for the live procedure.
    # An anchor selects a namespace; it is not itself the complete support set.
    direct_ids = {
        row[0]
        for row in conn.execute(
            "SELECT DISTINCT outcome_id FROM brain_experience_links WHERE brain_id=? AND namespace IN "
            "(SELECT namespace FROM brain_experience_links WHERE brain_id=? AND outcome_id=?) LIMIT ?",
            (brain_id, brain_id, anchor, MAX_CRITICAL_SUPPORT + 1),
        )
    }
    if not 3 <= len(direct_ids) <= MAX_CRITICAL_SUPPORT or anchor not in direct_ids:
        raise rejected()
    now = time.time()
    candidates = bridge.eligible_experiences(
        conn,
        principal,
        brain_id,
        packet["question"],
        now,
        project_id=packet["project_id"],
        anchor_outcome_id=anchor,
    )
    matches = [c for c in candidates if c["id"] == pid and c["applicable"]]
    if len(matches) != 1:
        raise rejected()
    live = matches[0]
    if {
        k: v
        for k, v in live.items()
        if k not in ("origins", "transitions", "applicable")
    } != selected:
        raise rejected()
    ids = {oid for kind, oid, _ in live["origins"] if kind == "outcome"}
    if ids != direct_ids or ids != {
        oid for kind, oid, _ in parents if kind == "outcome"
    }:
        raise rejected()
    steps = None
    deadline = packet["expires_at"]
    support = []
    for oid in sorted(ids):
        reported, proof = _check_support(
            bridge, conn, policy, principal, brain_id, oid, now, renewal_history
        )
        if not reported or (steps is not None and steps != reported):
            raise rejected()
        steps = reported
        if renewal_history is None:
            deadline = min(deadline, proof["envelope"]["expires_at"])
        else:
            support.append({"outcome_id": oid, "proof": proof})
    reported_content = "Reported steps: " + " -> ".join(steps)
    if time.time() >= deadline or selected["content"] != reported_content:
        raise rejected()
    decision = dict(
        schema="wavemind.brain.signed-action-check.v1",
        tenant_id=policy.tenant_id,
        brain_id=brain_id,
        receipt_id=receipt_id,
        packet_id=packet["id"],
        run_id=receipt["run_id"],
        procedure_id=pid,
        steps=steps,
        outcome_ids=sorted(ids),
        signer_id=policy.signer_id,
        policy_sha256=policy.policy_sha256,
    )
    return decision, support, receipt, deadline


def authorize_action(bridge, conn, policy, **intent):
    decision, _, _, _ = _review_action(
        bridge, conn, policy, renewal_history=None, **intent
    )
    return decision


def renew_action(bridge, conn, policy, *, history, signed, **intent):
    """Prepare a non-authorizing manifest or consume a newly signed whole-set decision."""
    decision, support, receipt, deadline = _review_action(
        bridge, conn, policy, renewal_history=history, **intent
    )
    subject = {
        "schema": RENEWAL_SCHEMA,
        "tenant_id": policy.tenant_id,
        "brain_id": policy.brain_id,
        "signer_id": policy.signer_id,
        "policy_sha256": policy.policy_sha256,
        "receipt_id": receipt["id"],
        "receipt_sha256": digest(receipt),
        "run_sha256": digest(receipt["run_id"]),
        "procedure_id": receipt["procedure_id"],
        "support_sha256": digest(support),
    }
    if signed is None:
        return {
            "schema": "wavemind.brain.renewal-review.v1",
            "subject": subject,
            "support": support,
        }

    created = conn.execute(
        "SELECT created_at FROM receipts WHERE brain_id=? AND id=?",
        (policy.brain_id, receipt["id"]),
    ).fetchone()[0]
    proof = _verify_detached(
        policy,
        schema=RENEWAL_SCHEMA,
        subject=subject,
        envelope=signed[0],
        signature=signed[1],
        earliest=created,
        now=time.time(),
    )
    body = proof["envelope"]
    if body["success"] is not True or time.time() >= min(deadline, body["expires_at"]):
        raise rejected()
    # Separate replay domain from original outcome admission. Both reservations
    # roll back together on conflict; never update an immutable historical proof.
    for key in (
        digest(["renewal-receipt-v1", receipt["id"]]),
        digest(["renewal-nonce-v1", policy.tenant_id, policy.signer_id, body["nonce"]]),
    ):
        inserted = conn.execute(
            "INSERT INTO brain_experience_evidence (brain_id,key,outcome_id) VALUES (?,?,?) "
            "ON CONFLICT(brain_id,key) DO NOTHING",
            (policy.brain_id, key, support[0]["outcome_id"]),
        )
        if inserted.rowcount != 1:
            raise rejected()
    record_change(
        conn,
        brain_id=policy.brain_id,
        kind="signed_action_renewed",
        record_id=receipt["id"],
        increment=False,
    )
    return {
        **decision,
        "schema": "wavemind.brain.renewed-action-check.v1",
        "renewal": proof,
    }
