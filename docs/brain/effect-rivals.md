# Effect evaluation: optional rival arms

**Status: not executed.** These are SDK adapters for separately approved
development pilots, not benchmark results. They are not registered with the
default runner. The tests use mocks for contracts only. There is no substitute
retriever, synthetic result, measured fee, or comparison in this module.

## Public interface

Import from `wavemind.effect_rivals`:

- `inspect_rivals() -> dict` returns rows keyed by `mem0-oss`,
  `hindsight-self-hosted`, and `zep-hosted`. Each row has `distribution`,
  `module`, `sdk`, `module_discoverable`, `status`, and `prerequisites`.
  Inspection uses top-level import-spec lookup. It does not import rival SDKs,
  inspect credentials, probe a service, or establish that a version is compatible.
- `retrieve_rival_evidence(arm, episode_text, question, *, case_id, split,
  max_inference_tokens, max_charge_microusd=0, allow_hosted=False,
  authority=None) -> str` runs one ingest and one retrieval under a reservation.
  No authority means refusal, even if SDKs, services, or credentials exist.
  Local arms forbid a nonzero fee cap; Zep requires literal `allow_hosted=True`.
  A zero cap must be enforceable, not an assumption about a free tier.
- The only accepted split is `development`. Pass the same reviewed episode
  and case question, unchanged, to each arm. The UTF-8 limits are 32,768 and
  4,096 bytes respectively. No filesystem, dataset, answer, expected evidence,
  or judge payload is accepted as an additional input. A split label is not
  proof of review.
- Output is ranked evidence only: first five records, separated by newlines,
  at most 4,096 UTF-8 bytes. No hits gives `""`; failures do **not** give
  `""`. Admission, scope and accounting failures raise `PilotRefused`; SDK
  import, transport and incompatible-response errors can also propagate. Do
  not score an exception as an empty result or retry it against another arm.

## Deployment contract

`PilotAuthority.reserve(request)` is a trusted integration point, **not an
implementation of approval or billing enforcement**. No production authority
ships here. A deployment must implement these steps or refuse before any write:

1. Match the frozen `PilotRequest` against an **independently reviewed**
   manifest: arm, case ID, split, SHA-256 of exact episode and question UTF-8
   bytes, and both caps. Authorize the specific deployment, models, privacy
   boundary and (for Zep) outbound transfer. Never just sign/echo a request.
2. Atomically claim a single-use reservation, including cumulative pilot
   budget, and allocate a **fresh, exclusive** profile and namespace UUID.
   Record the mapping to the reviewed case. A UUID or a bank filter alone
   does not verify that storage is empty. Never point at a personal profile.
3. Before yielding, enforce the fee and model-token ceilings outside the SDK.
   Include embeddings, extraction, reranking, background work and failed
   attempts. Bound hardware time, storage, request deadlines and retries;
   constrain egress for both client **and servers**. Loopback can front a
   remote model. Disable inherited proxy routes, telemetry and model downloads.
   Enforce access controls and retention/deletion for the entire profile.
4. Yield `PilotLease(approved, approval_ref, namespace, profile, settle)`.
   Only the episode and question go to their respective SDK operations; the
   caller's case ID and review/ledger references are not sent as content.
   Record deployment, SDK/model revisions and per-stage inference, latency,
   tokens, local compute, and charge separately from the downstream answerer.
5. On success, `settle()` must persist and return `Usage(ledger_ref,
   inference_tokens, charge_microusd)`. These are measured totals, not a
   per-call estimate. On **every** context exit, including partial ingest,
   timeout or process failure, the deployment owns reconciliation, cleanup
   and retention of outstanding reservations until backend work settles.
   A cap check after the call is not a pre-call spending control. Missing
   accounting, provider access, or isolation means **do not grant a lease**.

## SDK surfaces

| Arm and required lease profile | Ingest | Evidence |
| --- | --- | --- |
| `mem0-oss`: `Mem0Profile(root, port, llm_model, embedding_model, embedding_dims)` | `mem0.Memory.from_config(...).add(text, run_id=uuid, infer=True)` | `search(question, filters={"run_id": uuid}, top_k=5, rerank=False)`; scoped `results[].memory` |
| `hindsight-self-hosted`: `HindsightProfile(port)` | `hindsight_client.Hindsight(...).retain(bank_id=uuid, content=text, retain_async=False)` | `recall(bank_id=uuid, query=question, budget="low", max_tokens=1024)`; `results[].text`, never `reflect` |
| `zep-hosted`: `ZepProfile(client)`, a preauthorized `zep_cloud.client.Zep` | `graph.episode.add(graph_uuid, data=text, type="text")`; poll the returned task via `task.get` | Only after `succeeded`: `graph.search_edges(graph_uuid, query=question, page_size=5).items`; scoped `fact` values on the first page |

**Mem0:** Use a fresh worker with an absolute, empty, non-symlinked
`MEM0_DIR` named for the lease UUID and `MEM0_TELEMETRY=false` before the
first Mem0 import. Qdrant and history SQLite stay under that directory.
Both native model providers use the same explicit loopback Ollama port with
preloaded models. This shares the scoped add/search approach in
`wavemind/scientific_baselines.py`, **not** that benchmark's injected hashing
encoder or disabled extraction. See the [OSS quickstart](https://docs.mem0.ai/open-source/python-quickstart)
and [SDK implementation](https://github.com/mem0ai/mem0/blob/main/mem0/memory/main.py).

**Hindsight:** Pre-provision a private reachable server and clean bank.
The [Python SDK](https://hindsight.vectorize.io/1.1/sdks/python) is an HTTP
client, not a deployment. This arm uses only an explicit numeric loopback
port, a 30-second request timeout, and a client supporting `max_attempts=1`.
The recall token limit bounds returned context, **not** retain or recall
inference. See the [retain response and usage contract](https://github.com/vectorize-io/hindsight/blob/main/skills/hindsight-docs/references/developer/api/retain.md).

**Zep:** Use the v4 API and a new graph in a separately authorized project.
The repo's `zep-cloud>=3.23` optional dependency alone is not proof of v4
support. No project, graph, key or client is obtained automatically. There is
one [episode submission](https://help.getzep.com/v4/sdk-reference/graph/episode/add),
at most six [task status reads](https://help.getzep.com/v4/sdk-reference/task/get)
and one [edge search](https://help.getzep.com/v4/sdk-reference/graph/search-edges);
no automatic pagination or SDK retries. Partial, failed, untrackable or
still-pending extraction yields no evidence. Request counts and page sizes
do not bound hosted charges or expose hidden model use. Without independent
provider-side bounds and a complete usage ledger, leave this arm blocked.
