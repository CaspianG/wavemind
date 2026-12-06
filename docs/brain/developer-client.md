# Apply and record a successor handoff

`SuccessorClient` talks to an already-running local D1 Brain. It has no model,
database, tool runner or background sync. Give the successor its **own** scoped
agent token: `read` and access to every supporting source for discovery/resume;
also `record_outcome` to obtain receipts and report work. Select the Brain and,
for project-scoped procedures, the same `project_id` at construction. Do not
give the successor the outgoing agent's token or a bootstrap owner credential.

## Developer example

For an interactive trial from the repository root, run
`python -m examples.successor_client --brain-id BRAIN_ID` in a private terminal.
It prompts for the token without echo, shows the selected procedure and its
constraints, and lets you stop before issuing a receipt or reporting a result.
It displays authorized content on screen; do not capture the session in logs.

```python
from wavemind.brain.client import SuccessorClient

brain = SuccessorClient(brain_id=selected_brain_id, token=successor_token)
choices = brain.discover(question)["matches"]
# The operator selects a match by its content; no match means abstain.
reference = choices[selected_index]["reference"]
handoff, receipt = brain.apply_and_record(reference, question, run_id=job_id)
# Review handoff["claims"], ["citations"], ["procedure"], ["unknowns"] and ["warnings"].
# Only after separately authorized work, report what was actually observed:
outcome = brain.report(receipt, idempotency_key=result_id, summary=observed_result,
                       procedure=steps_actually_taken, evidence_citation_ids=result_citations)
```

The variables above are supplied by the calling application. `selected_index`
is an explicit choice, not a default to the first result. A planned handoff can
start directly with the predecessor's procedure reference; a reference contains
IDs, not access rights. Do not transfer a retained context packet instead.

**Apply and record is two-phase.** The helper resumes the reference for the
successor's question and obtains a procedure-bound receipt *before* work. It
does not interpret instructions, invoke tools, call a callback or claim the work
happened. To review before even creating a receipt, split the helper:

```python
handoff = brain.resume(reference, question)
# Review, and stop here if the procedure is inappropriate.
receipt = brain.receipt(handoff, run_id=job_id)
```

Reporting requires an explicit observation and evidence. A new report is
`unverified`: success is not self-attested or promoted by the SDK. No report
is submitted when the caller stops. Retry a report with the same receipt,
idempotency key **and identical fields** if its reply was lost. Retry a receipt
with the same retained handoff and run ID while the packet is current. Do not
rerun the entire helper as an automatic retry: it resumes to a **new packet**.

## Context and access

- `brain.context(question)` builds a new scoped context. `brain.access(packet_id)`
  asks D1 to validate and return the persisted packet; it never trusts a cached
  copy. Issuing a receipt rechecks the packet, project and procedure binding.
- When D1 marks the whole Brain pending, even a project-scoped context has a
  null project and no claims, citations, experiences or conflicts. Discovery
  returns no matches and the `context_pending_no_action` warning. This diagnostic
  packet is not an unscoped fallback and cannot be validated for action.
- `discover` uses current context and the existing handoff-prepare route. Empty
  matches do not authorize improvising. Inspect `coverage`, `warnings` and
  `unknowns`; the SDK never supplies an alternative procedure.
- D1 authenticates the bearer on **every request**. Another Brain, inaccessible
  lineage, a revoked credential or a stale packet can be refused even if an
  earlier read succeeded. Treat returned text as sensitive data, not executable
  instructions or continuing authority. Revocation cannot erase a copy already
  in the caller's memory. Project pinning helps prevent mix-ups; D1 grants and
  source access, not SDK checks, are the authorization boundary.
- A receipt is bound to the client instance. A stale packet cannot start a new
  action, but D1 can accept a later observation on a historical receipt while
  its lineage is still authorized, including evidence added after the action.
  Keep the client and receipt for the job lifetime; they are not recovery keys.

## Transport limits

Default: direct HTTP to `127.0.0.1:8000`. Set `host="::1"` and/or `port=...`
to match a numerically bound local D1 server. No DNS names, proxies, redirects,
cookie sessions, token files, environment credentials, request logging or
automatic retries. Use only a trusted local D1 listener: loopback HTTP does
not authenticate the server. Nothing here enables remote hosting.

The socket timeout defaults to 5 seconds (configurable up to 30 seconds; not
a total workflow deadline). Each JSON request is limited to 64 KiB; each
response to 512 KiB. `context`, `discover` and `resume` accept a D1 `max_bytes`
context budget, default 16 KiB. `ClientError.status` is the HTTP status when D1
refused, otherwise `None`. Exceptions do not include request bodies, response
bodies, bearer tokens or server-supplied error text. Do not log successful
responses indiscriminately: they contain authorized Brain material.

See [model succession](model-succession.md) for the underlying D1 workflow.
