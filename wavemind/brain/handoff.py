"""Provider-neutral references. Possession is not authority to read or act."""

from .access import _not_found
from .models import BrainError, bounded_text


REFERENCE = "wavemind.procedure_reference.v1"


def select_procedure(packet, procedure_id):
    bounded_text(procedure_id, maximum=128)
    if (
        packet["coverage"]["status"] == "pending"
        or packet["conflicts"]
        or "budget_truncated" in packet["warnings"]
    ):
        raise _not_found()
    for item in packet["experiences"]:
        if item["id"] == procedure_id and item["verification"] == "verified_procedure":
            ids = set(item["citation_ids"])
            citations = [c for c in packet["citations"] if c["id"] in ids]
            if ids and len(citations) == len(ids):
                return item, citations
    raise _not_found()


def reference_for(packet, procedure_id):
    item, _ = select_procedure(packet, procedure_id)
    if not item.get("anchor_outcome_id"):
        raise _not_found()
    return dict(
        schema=REFERENCE,
        brain_id=packet["brain_id"],
        project_id=packet["project_id"],
        procedure_id=procedure_id,
        anchor_outcome_id=item["anchor_outcome_id"],
    )


def resume(service, principal, brain_id, reference, question, max_bytes):
    if (
        not isinstance(reference, dict)
        or set(reference)
        != {"schema", "brain_id", "project_id", "procedure_id", "anchor_outcome_id"}
        or not isinstance(reference["anchor_outcome_id"], str)
        or not reference["anchor_outcome_id"]
        or reference["schema"] != REFERENCE
        or reference["brain_id"] != brain_id
    ):
        raise _not_found()
    bounded_text(reference["anchor_outcome_id"], maximum=128)
    bounded_text(reference["procedure_id"], maximum=128)
    if type(max_bytes) is not int or not 512 <= max_bytes <= 262144:
        raise BrainError("invalid_input", "Invalid handoff context budget.")
    packet = service.context.build_context(
        principal=principal,
        brain_id=brain_id,
        project_id=reference["project_id"],
        question=question,
        anchor_outcome_id=reference["anchor_outcome_id"],
        max_bytes=max_bytes,
    )
    procedure, _ = select_procedure(packet, reference["procedure_id"])
    # Keep reviewed constraints alongside the method. Omitting the basis
    # would let a successor see how to act without seeing when it may act.
    cited = set(procedure["citation_ids"])
    for claim in packet["claims"]:
        cited.update(claim.get("citation_ids", []))
    citations = [c for c in packet["citations"] if c["id"] in cited]
    if {c["id"] for c in citations} != cited:
        raise _not_found()
    return dict(
        schema="wavemind.procedure_handoff.v1",
        packet_id=packet["id"],
        expires_at=packet["expires_at"],
        procedure=procedure,
        claims=packet["claims"],
        citations=citations,
        warnings=packet["warnings"],
        unknowns=packet["unknowns"],
    )
