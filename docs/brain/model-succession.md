# Replace an agent's model without losing verified work

The company keeps the evidence and procedure in its Brain. The replacement
does not need the previous model, provider account, conversation, credentials
or weights. A procedure reference names a record; it is not a bearer token.
The agent still has to consult the Brain. Nothing is written into model weights.

## What survives a replacement

An agent starts a task with a current context packet, obtains an action receipt
and reports the outcome and its citations. Reports alone do not turn agent
suggestions into policy. The existing verifier and experience compiler decide
what can be reused. In the example three independently evidenced, successful
cases on the same governing basis promote a routing procedure. The next agent
can inspect its evidence and report another outcome, which starts unverified.
Reviewed facts and open questions remain accessible through ordinary context.

## Transfer one procedure

Use the [source preview setup](personal.md#launch-from-source). Keep the Brain
profile. Issue a new agent credential with access only to the project and
supporting sources it needs. Give it `record_outcome` only if it will report work.
Do not copy an old token or packet into a new agent's prompt.

1. Call `build_context` for the relevant task. Pick an entry in `experiences`
   marked `verified_procedure`. If none is eligible, do not invent one.
2. Call `prepare_handoff` with that packet and procedure ID. Keep the returned
   JSON reference. It contains only schema and identifiers, not instructions,
   evidence text or a credential. If the previous agent has already gone, the
   successor can do steps 1 and 2 itself using its own authorized context.
3. Call `resume_handoff` with the reference and the successor's actual question.
   The Brain checks current access, governing records and evidence, then returns
   a new packet ID, expiry, procedure, reviewed constraints, citations and coverage warnings. An
   incomplete, conflicting, stale or inaccessible procedure is not a handoff.
4. Before acting, call `begin_handoff_action` with the new packet ID, procedure
   ID and a unique run ID. It rechecks authority and binds the receipt to that
   procedure. Repeating the same request returns the same receipt. No external
   action is executed. Report the external result with `record_outcome` and
   use the ordinary independent verification process.

All three calls are available in [MCP and HTTP](agent-contract.md#continue-a-task).
For a local operator the equivalent commands are below. Replace capitalized
placeholders; the two token files belong to different agents. The prepare command
prints the reference; `REFERENCE.json` must contain that JSON, not a packet.

```text
wavemind brain handoff-find --state-dir PROFILE --brain-id BRAIN --token-file B.key --question "How should we route a damaged parcel?"
wavemind brain handoff-prepare --state-dir PROFILE --brain-id BRAIN --token-file A.key --packet-id PACKET_A --procedure-id PROCEDURE
wavemind brain handoff-resume --state-dir PROFILE --brain-id BRAIN --token-file B.key --reference-file REFERENCE.json --question "How should we route a damaged parcel?"
wavemind brain handoff-begin --state-dir PROFILE --brain-id BRAIN --token-file B.key --packet-id PACKET_B --procedure-id PROCEDURE --run-id dispatch-42
```

`handoff-find` is the option when the outgoing agent is unavailable. Use the
`reference` member of a matching entry; there may be several matches or none.
It searches bounded task context, not an unrestricted export of company records.

Changing the basis can invalidate a procedure. Seek a new reviewed procedure;
do not remove checks to reuse an old reference. Revoking a source blocks future
use through the Brain; it cannot erase text already disclosed to another system.
For a machine change use the supported Brain backup/restore and its quarantine
rules. A reference is not a backup. This local preview uses plaintext storage;
do not pilot with confidential company material.

## What was tested

| Test | What it establishes | What it does not establish |
|---|---|---|
| Two local Ollama models, distinct credentials and model digests; fresh chat requests | SmolLM2 135M to Qwen3 0.6B: three training cases, blind answer `UNKNOWN`, correct grounded answer `AMBER`, three citations, revoked source refused. In the reverse direction SmolLM2 used the right desk (`INDIGO`) but guessed `DISPATCH CENTER` without evidence: that run failed its abstention criterion. | General model quality, that agents always consult the Brain, or that three examples prove any business policy |
| Service restart and five-year **simulated** clock advance | New credentials can use unchanged, still-valid knowledge; old token and packet cannot be replayed. Restricted readers cannot use a reference to expand their rights. | Five years of observed retention, backups or schema upgrades |
| One million synthetic, unrelated task records in the same SQLite Brain | Lookup by reference still finds the verified procedure and honors revocation; receipts, outcomes and links really exist in the database. | One million verified procedures, ingestion throughput, full-history discovery, production latency or concurrent load |

Reproduce after installing the source checkout. The model demo uses a loopback
Ollama instance, two **already installed** models, CPU inference, a random desk
and temporary nonsecret records. The load test uses a scripted reader, not an
LLM; it does not download anything. Results go to stdout; a failed check exits
nonzero. A single elapsed lookup is not a percentile or service guarantee.

```sh
python examples/model_succession.py --outgoing smollm2:135m --incoming qwen3:0.6b
python examples/model_succession.py --outgoing qwen3:0.6b --incoming smollm2:135m
python benchmarks/model_handoff_history.py --rows 1000000
python -m pytest -q tests/brain/test_model_handoff.py
```
