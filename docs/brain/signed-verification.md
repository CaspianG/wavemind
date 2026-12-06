# Signed outcome verification

An external runner can attest that it checked a particular reported outcome under a
particular policy, and that its result was **pass or fail**. Brain authenticates that
statement with Ed25519 and admits it to the normal outcome pipeline. It does not
execute the check, prove that the report is true, or certify an organization's security.

**Scoped consumption, not mandatory global enforcement.** Configuring a key enables
signed submission and a local executor check. It does not disable the operator API, ordinary verifier
callbacks, or historical unsigned outcomes, and it does not make the normal
experience pipeline signed-only. Do not use a generic `verified` status or an
eligible procedure as evidence that a signature was required. A pilot requiring
mandatory signatures on every admission needs an enforcement layer across all
write and consumption paths; this implementation does not supply one. Local
tests do not establish production signer isolation, deployment or rollout.

## Trust and setup

Install the optional `wavemind[signed-outcomes]` extra on the verifying host. Base
installations do not import cryptography for ordinary verification. Only trusted
in-process setup may pin a key; never derive trust settings or a Brain principal
from the submission. There is no new HTTP, CLI or agent method.

```python
from wavemind.brain.attestations import SignedOutcomePolicy

service.configure_signed_outcomes(SignedOutcomePolicy(
    tenant_id=deployment_tenant_id,
    brain_id=brain_id,
    signer_id="ci-runner",
    public_key=runner_public_key_raw,     # exactly 32 bytes, not PEM or a private seed
    policy_sha256=approved_policy_sha256, # lowercase SHA-256 of exact policy artifact bytes
))
```

Configure each worker before accepting submissions. The host chooses one tenant,
signer identity, policy digest and public key per Brain. Keep the private key
outside Brain and outside the reporting agent's control. The runner must obtain
the task and evidence over an authorized channel, perform its own check against
the pinned policy, and sign its own boolean result. Do not expose a blind signing
service. A distinct identity string cannot prove different people control two keys.

## Wire contract (v1)

The detached signature is 64 raw Ed25519 bytes over the exact envelope bytes,
not over a caller-provided digest. The envelope is a flat JSON object, at most
4096 bytes. No extra or duplicate keys, whitespace, alternate escaping or trailing
newline. For canonical encoding of the envelope and values hashed below use UTF-8
of Python `json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)`.
Strings are not Unicode-normalized. Each digest is lowercase SHA-256 hex.

| Signed field | Source |
| --- | --- |
| `schema` | Exactly `wavemind.brain.signed-outcome.v1`; v1 fixes the algorithm. |
| `tenant_id`, `brain_id`, `signer_id`, `policy_sha256` | Host-pinned scope, runner and policy. Configuration IDs match `[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}`. |
| `receipt_id`, `outcome_id` | Actual Brain receipt and outcome IDs. |
| `task_sha256` | Digest of the object containing packet `question`, `project_id` and receipt `action`, `run_id`. |
| `receipt_sha256` | Digest of the full action receipt, including its packet digest and any procedure ID. Brain independently checks receipt/packet integrity. |
| `report_sha256` | Digest of the object containing exactly `reporter_id`, `idempotency_key`, `summary`, `procedure` and the original `evidence_citation_ids` list. |
| `evidence_sha256` | Digest of the array of complete resolved citation objects (including source, version, text and locator), unique by ID and sorted by ID. Include all report citations; additional check evidence is allowed. At least one citation is required. |
| `success` | Runner's independent JSON boolean, never a request parameter or an agent's success label. |
| `issued_at`, `expires_at` | Integer Unix seconds. Issued no earlier than the outcome's creation second, not in the future; expiry exclusive. Maximum lifetime defaults to 300 seconds (`max_age_seconds`: 1 to 3600). Use synchronized clocks. |
| `nonce` | 16 random bytes as 32 lowercase hex digits; unique per tenant, Brain and signer. |

On the external runner, after independently evaluating the policy:

```python
import json
import secrets
import time
from wavemind.brain.attestations import SCHEMA, outcome_subject

subject = outcome_subject(packet=packet, receipt=receipt, outcome_id=outcome_id,
                          report={**original_report, "reporter_id": reporter_id},
                          evidence=resolved_citations)
now = int(time.time())
body = dict(subject, schema=SCHEMA, tenant_id=tenant_id, signer_id="ci-runner",
            policy_sha256=executed_policy_sha256, issued_at=now, expires_at=now + 90,
            nonce=secrets.token_hex(16), success=independent_check_passed)
wire = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                  allow_nan=False).encode("utf-8")
signature = external_signer.sign(wire)
```

Submit through the trusted local application, passing the authenticated caller:

```python
result = service.verify_signed_outcome(
    principal=principal, brain_id=brain_id, outcome_id=outcome_id,
    evidence_citation_ids=citation_ids, envelope=wire, signature=signature,
)
```

## Admission and use

The caller needs live `verify_outcome` and read access to the outcome, receipt,
packet and every evidence source. Neither caller nor signer may be the receipt's
actor or the outcome reporter. Admission requires an unverified, non-revoked row,
an active, unexpired packet, current governing basis and active evidence versions.
An invalid submission does not record a failed outcome or consume a nonce. Only
a *valid signed failure* records a failed outcome.

Acceptance, replay keys, audit and any integration outbox entry share the Brain
write transaction. Even an outcome without procedure steps consumes its nonce.
Reusing a nonce, run, receipt or admitted evidence is rejected, including after
a verifier restart. A retry of an accepted signature is rejected; after an
ambiguous response, use authorized `review_experience` to inspect the outcome.
Replay protection applies to the current durable Brain database, not to independent
clones or storage rollbacks. Protect the database, backups and host clock.

`verification.mode == "signed_attestation"` distinguishes this history from
`manual_attestation` and `configured_verifier`. The latter's existing callback
returns a boolean; it is not a detached proof. Historical modes remain available:
applications requiring a signature must explicitly select the signed mode.
Authorized history includes the canonicalizable envelope, detached signature hex,
acceptance time and public-key fingerprint. Keep historical public keys and
policy artifacts externally for audit. Envelope expiry is a submission deadline,
not a continuing authorization; the strict dispatch check below also requires
unexpired proofs at use. The current row status, live source rights,
governing basis, integration and procedure eligibility remain separate checks.

To rotate trust, quiesce submissions, configure the replacement policy/key on
every worker, then resume. A restarted service has no signed trust until configured.
Removing a key from service prevents new admissions; it does not retroactively
revoke previously accepted history. Review affected outcomes and dependencies
separately after a compromise. No key distribution, HSM, external runner deployment,
global replay service or automatic historical re-evaluation is provided.

## Critical action dispatch

The trusted application, not the agent, selects which actions are critical. For
those actions, finish ordinary handoff preparation and obtain a procedure-bound
receipt with `begin_handoff_action`. **That receipt is not signed approval.**
At the last dispatch boundary, authenticate the caller and require:

```python
decision = service.authorize_signed_handoff_action(
    principal=authenticated_principal, brain_id=brain_id, receipt_id=receipt["id"],
    expected_run_id=job.run_id, expected_procedure_id=job.procedure_id,
)
# Expected IDs come from the executor's job, not from caller-supplied receipt data.
# Only after success: apply application constraints and use decision["steps"].
```

An exception means **do not dispatch**. Never fall back to the generic receipt,
another execution endpoint, a cached decision, a context label or an owner's
attestation. The result is a point-in-time local check, not a transferable token,
an exactly-once dispatch, or a signature authorizing a new external action.
The executor must retain its own access controls, side-effect idempotency and
revocation handling. Brain does not call the executor.

The check uses one Brain database snapshot. It validates the actor's current
grants, receipt, current-revision packet and handoff anchor; matches the selected
procedure against the live compiler; and checks the **entire** linked support
set against packet provenance. For each outcome it rebuilds the subject from
authoritative records and authorized active citations, verifies the detached
signature under the current pin, checks replay reservations and the submitting
verifier's current rights, and compares the exact ordered steps. The return
contains those signed report steps, not arbitrary context or model output.

This conservative path accepts only one selected procedure with 3 to 64 direct,
completed, independently admitted signed successes. Mixed manual/callback,
failed, nested experience-derived, incomplete, revoked or ambiguous lineage
is not partially filtered into a signed procedure. All proofs must still be
within their signed lifetimes at dispatch: the earliest expiry blocks this
ordinary strict check. Adding newer runs does not discard the old ones.

Trust pins are **not persisted or restored**. After restart or restore the check
denies until the host supplies trust again. Restore also requires a fresh packet
and receipt and current grants; it never upgrades unsigned history. Local tests
cover supported backup/restore with current history, not rollback resistance:
the host must protect its clock, trust configuration, database and archive
integrity. There is no immutable per-Brain flag, schema migration or global
signed-only write policy. A deployment that can skip this executor call does
not enforce signed-only actions.

## Reauthorize one receipt

When historical proofs have expired, the executor may *explicitly request a new
independent decision* for one fresh handoff receipt. This does not start a new
training generation, extend old signatures, authorize future jobs, or turn a
failed dispatch check into an automatic retry. Without the new signature the
receipt is not authorized by this path.

1. Build a fresh procedure-bound receipt. Authenticate the executor and prepare
   a manifest with the expected job IDs. Preparation is a read, not approval.
2. The external runner checks the actual intended action and **every** listed
   outcome against the approved policy, using independently obtained reports,
   observations and evidence. It checks that the original receipt, evidence
   and report digests match those materials, verifies the manifest commitment,
   and signs its own result for this job. The runner must not sign merely
   because the envelope contains historical successes or the caller supplied a
   digest. Brain does not implement or establish this external evaluation.
3. Immediately before dispatch, submit the detached signature. Brain rebuilds
   the full manifest under live authority in a write transaction. Only the
   original proofs' *current* expiry is relaxed: all must have been valid at
   admission. Both the old signer and the renewal signer must be independent
   of the original reporters and actors. The renewal signer cannot be the
   dispatching principal. Mixed, failed, revoked or otherwise ineligible
   support still blocks the entire action, including after manifest preparation.

```python
intent = dict(principal=authenticated_principal, brain_id=brain_id,
              receipt_id=receipt["id"], expected_run_id=job.run_id,
              expected_procedure_id=job.procedure_id)
review = service.prepare_signed_handoff_renewal(**intent)
# External verifier returns bytes only after its own policy evaluation.
wire, signature = external_runner.review_and_sign(job, review)
decision = service.authorize_renewed_handoff_action(
    **intent, envelope=wire, signature=signature,
)
```

`external_runner` above is supplied by the deployment. The signed wire is the
same bounded canonical JSON encoding and raw detached Ed25519 format described
above, with a separate schema: `wavemind.brain.signed-action-renewal.v1`.
Start with exactly `review["subject"]`: schema, tenant, Brain, signer, policy
digest, receipt ID and digest, procedure ID, `run_sha256` (digest of the JSON
run ID string), and `support_sha256`. The latter hashes the canonical JSON
array `review["support"]`, sorted by outcome ID. Each entry contains exactly
`outcome_id` and the complete validated historical `proof` (original envelope,
signature hex, public-key fingerprint and acceptance second). Add integer
`issued_at` and `expires_at`, a fresh 16-byte nonce in lowercase hex, and the
runner's boolean `success`. Issuance cannot predate the receipt's creation
second. A signed failure, expired renewal or changed manifest never permits dispatch.

For key rotation, the host may configure
`service.configure_signed_outcomes(active_pin, renewal_history=(old_pin,))`.
At most eight distinct historical keys are allowed, for the same tenant, Brain
and policy artifact. They are **verification-only** for original proofs in
this renewal flow. Only the active key can authorize a new action. Reconfiguring
without historical pins drops them. Never retain a compromised key as a history
pin; changing the policy artifact is not a supported renewal.

A successful call reserves both the nonce and the receipt in the existing Brain
replay ledger and writes a receipt audit event. A second call is rejected,
including after restart. Archive the returned detached renewal proof with the
executor's job record; Brain does not replace the original proofs or persist a
reusable generation. A lost response is not permission to dispatch or to issue a
second job. External exactly-once execution and storage rollback remain outside
this guarantee.

**Recovery with a different owner:** restoring into a normally initialized
profile creates a different bootstrap identity and does not restore memberships.
Even with verified current history, a fresh ordinary receipt and the correct
signing pins, both strict paths deny while an original verification submitter is
no longer authorized on the target. Re-pinning a key is not a membership grant.
Do not grant obsolete owner identities merely to make replay work. This feature
does not migrate old approvals to a new owner; use newly established eligible
support or do not dispatch. Tests distinguish this case from same-owner restore.
