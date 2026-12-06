"""Opt-in detached Ed25519 verification. No signing or key discovery in Brain."""

import hashlib
import json
import re
import time
from dataclasses import dataclass, field

from .experience_records import digest, encode, live_basis
from .models import BrainError


SCHEMA = "wavemind.brain.signed-outcome.v1"
MAX_ENVELOPE_BYTES = 4096
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_NONCE = re.compile(r"[0-9a-f]{32}")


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


def _verify_detached(policy, *, subject, envelope, signature, earliest, now):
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
            "schema": SCHEMA,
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
    for c in evidence:
        if not conn.execute(
            "SELECT 1 FROM source_versions v JOIN sources s ON "
            "s.brain_id=v.brain_id AND s.id=v.source_id WHERE v.brain_id=? "
            "AND v.source_id=? AND v.version=? AND v.status='active' AND s.status='active'",
            (row["brain_id"], c["source_id"], c["version"]),
        ).fetchone():
            raise rejected()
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
