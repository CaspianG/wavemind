# Signed outcome verification

An external runner can attest that it checked a particular reported outcome under a
particular policy, and that its result was **pass or fail**. Brain authenticates that
statement with Ed25519 and admits it to the normal outcome pipeline. It does not
execute the check, prove that the report is true, or certify an organization's security.

**Verification-only, not mandatory enforcement.** Configuring a key enables this
one submission method. It does not disable the operator API, ordinary verifier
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
not a continuing authorization. The current row status, live source rights,
governing basis, integration and procedure eligibility remain separate checks.

To rotate trust, quiesce submissions, configure the replacement policy/key on
every worker, then resume. A restarted service has no signed trust until configured.
Removing a key from service prevents new admissions; it does not retroactively
revoke previously accepted history. Review affected outcomes and dependencies
separately after a compromise. No key distribution, HSM, external runner deployment,
global replay service or automatic historical re-evaluation is provided.
