# WaveMind Roadmap

The [Brain D1 source preview](brain/personal.md) supports owner-controlled project
and client memory with a RU/EN local interface. D1 engineering acceptance must
bind actual service, browser and client execution to the candidate source SHA.
The published legacy 2.14.0 release remains a separate distribution.

| Next stage | Evidence still required |
|---|---|
| D2 Windows delivery | Bundled signed install/update/uninstall and clean-machine verification |
| D3 team deployment | TLS/authentication/backup deployment and operational checks |
| D4 usefulness and research | 10 novice users, 14-day retention, 3 real team pilots, frozen scientific comparison |

Synthetic D1 scenarios cannot satisfy these stages. Windows SDK tools have been
located, but no publisher certificate, signed artifact or clean-install evidence
has been established. [Current limits and reproduction](brain/limitations.md).

The [EP-1 evidence ledger](brain/effect-program/ledger.md) tracks ten separate
questions, including whether verified work transfers to a successor model.
The [local development comparison](brain/effect-evaluation.md) can be run
without a cloud account. The [full study design](brain/effect-program/protocol.md)
requires independent cases, blinded evaluation and explicit spend approval;
development scores do not establish field efficacy.

WaveMind is a local-first verified-experience layer for agents that repeat
consequential work. SQLite and optional service indexes provide durable memory;
the product focus is the governed lifecycle from trace and independent
verification to scoped reuse, explanation, and rollback.

This roadmap is constrained by the dated
[market and product audit](MARKET_AUDIT_2026-08-16.md). Task value and user
demand come before new modalities, storage engines, Kubernetes, multi-region,
or large-scale infrastructure work.

<!-- product-status:start -->
> WaveMind is the trust layer that lets agents learn from completed work without silently learning incorrect behavior.
>
> Canonical machine status: `docs/data/product-status.json`.

| Product truth | Status | Evidence |
|---|---|---|
| Brain D1 | `source_preview`; source-only; Python required, plaintext nonsecret pilot | [Local owner workflow](brain/personal.md); exact-candidate D1 evidence required |
| Public release | `v2.14.0`; runtime source `e93954d40285` | PyPI package `wavemind` and `ghcr.io/caspiang/wavemind:2.14.0` |
| Current release | `v2.14.0` at `e93954d40285`; `published` | Upgrade admission `admitted_19_of_19`; GitHub Release, PyPI, and GHCR verified |
| Safe Product snapshot | `historical`, 18/18 checks at `92c539d0a069` | [`benchmarks/safe_product_admission_results.json`](../benchmarks/safe_product_admission_results.json) |
| Current-source admission | Required per exact source SHA | [`.github/workflows/safe-product.yml`](../.github/workflows/safe-product.yml) |
| TypeScript SDK | `@wavemind/http`, repository-local; npm claim disabled | Repository package only |

> Only an admitted exact-SHA workflow artifact may describe the current source as admitted.
<!-- product-status:end -->

Numbers below describe the source revision recorded by each linked artifact.
They are historical evidence unless an exact-SHA current workflow artifact says
otherwise.

## Strategic Sequence

WaveMind's next product work is intentionally ordered. Distribution and new
surfaces must not hide an unresolved generalization gap or an unpublished
release candidate.

### Phase A1: Measurement Validity (Gate Implemented)

WaveMind does not resume product quality tuning unless its evaluator can prove
that it measures the published tasks rather than an easier retrieval proxy.
The previous recovery lane stopped correctly after two bounded development
candidates failed, with its held-out split unopened. It also exposed a validity
defect: non-literal MemoryAgentBench rows and the complete Long-Range
Understanding category were removed by a literal-evidence adapter while a
universal category gate still expected them to improve.

Phase A1 builds a task-native evaluation system with separate lifecycle,
retrieval, answer, workflow, and efficiency/safety layers. Public datasets,
native scorers, split fingerprints, controls, statistical power, backend
blinding, raw per-case evidence, and exact-SHA integrity must pass
`evaluation-validity-admission` before product behavior changes. The design and
claim boundary are recorded in
[`ADR 0001`](adr/0001-task-native-evaluation-science.md).

The initial pinned contract covers MemoryAgentBench, LongMemEval,
LongMemEval-V2, STATE-Bench Agent Learning, and MemOps. A lane that cannot pass
validity is excluded from the quality claim with a recorded reason. Synthetic
controls may validate the evaluator but cannot prove general model quality.

### Phase A2: Exact-Current Competitive Task Admission (P0 Now)

The immediate goal is to create a measurable reason for an agent developer to
switch: higher end-to-end task success, fewer stale or repeated mistakes, and
less context at a bounded latency cost. This does not require WaveMind to beat a
specialized vector database on every pure ANN latency test. FAISS, Qdrant, and
pgvector remain valid candidate engines under the WaveMind policy layer.

The controlled Verified Experience results are strong, but they are not enough
to claim general leadership. The strict frozen LongMemEval-V2 Small experiment
remains a failed result: Memory OS quality was below Core on both the full
451-question run and the untouched 419-question split. That failure stays public
and those rows must not be reused for tuning.

Phase A2 starts only after Phase A1 is admitted. It is complete only when all of
the following are true:

1. A versioned protocol is frozen before any held-out run. It has separate
   development, validation, and final data, pinned prompts, reader, token
   budgets, embeddings, seeds, hardware profile, native scorers, and per-case
   evidence.
2. WaveMind + Memory OS has a positive paired lift whose lower 95% confidence
   bound is above zero on at least one real agent/workflow family and one
   independent lifecycle, retrieval, or end-to-end memory family.
3. No mandatory family exceeds its preregistered non-inferiority margin;
   stale, contradictory, forgotten, and cross-namespace evidence remain inside
   their safety budgets.
4. WaveMind Core and WaveMind Experience are compared fairly with the strongest
   runnable local baselines, including static Chroma or Qdrant retrieval, Mem0
   OSS, and LangMem or LangGraph. Dataset, reader, prompts, embeddings, token
   budgets, hardware, and seeds must match. A missing proprietary service is
   reported as skipped and cannot unlock a leadership claim.
5. On the declared use case, WaveMind Pareto-dominates the strongest fully
   comparable local open-source baseline on at least two of task quality,
   context/cost, and latency while remaining inside the third-axis budget.
6. Candidate retrieval and bounded WaveMind reranking are profiled separately.
   The policy layer must preserve backend recall within `0.01`, stay inside the
   declared latency budget, and retain provenance, correction, namespace, and
   stale-suppression behavior.
7. Every public claim is generated from fresh exact-SHA JSON evidence. Failed
   rows remain visible, thresholds are not weakened, and a full held-out run is
   not repeated until a bounded development gate passes.

The release-facing claim after Phase A2 is deliberately specific: WaveMind is a
verified agent-work memory layer on the declared public scenarios and sits on
their task-success, context, safety, and latency Pareto frontier. It is not a
universal "fastest database" claim.

### Phase B: Safe One-Command Upgrade (Published)

The `wavemind upgrade` implementation was released as `v2.13.0` from
`a23283123eb37b187a755db7ab4c4776555198d8`. Exact-SHA admission passed all
19/19 rows across real N-2/N-1 package upgrades, Docker Compose recreate and
rollback, both databases, and the failure matrix; its GitHub Release, PyPI
package, and GHCR image are published.

The implemented user entrypoint is `wavemind upgrade`. It provides:

- a preflight for current and target versions, free disk space, active writers,
  running processes, and compatibility;
- an exclusive upgrade lock and an idempotent journal so an interrupted or
  repeated command is safe;
- a verified backup of both Core and Verified Experience databases, config,
  policy/state manifests, and object-store references;
- an explicit versioned schema and config migration ledger instead of treating
  hidden `CREATE TABLE` behavior as a migration system;
- checksum and release-identity verification, followed by migration and smoke
  tests on a staged copy before switching live state;
- parity checks for IDs, namespaces, metadata, vectors, TTL, provenance, audit,
  experience state, and forgotten/deleted state;
- atomic activation and automatic rollback to the previous code, both
  databases, and configuration after any failed migration, doctor, health, or
  recall check;
- opt-in updates only, with no silent background auto-update.

Required proof includes supported local Python package/tool installs and Docker
Compose, cross-version fixtures for at least `N-2 -> N` and `N-1 -> N`, and
failure injection for interruption, corrupt artifacts, checksum mismatch, disk
full, incompatible schema, active writers, repeated commands, and failed health
checks. Helm or Kubernetes support enters the claim only after a reproducible
test exists. A separate exact-SHA `upgrade-admission` and rollback artifact are
mandatory before this phase is complete.

### Phase C: WaveMind Connect (Deferred)

After competitive task admission and public verification of the Safe
One-Command Upgrade release, the next possible expansion is zero-config
cross-agent verified memory: one auditable
experience lifecycle that follows a workspace across supported agents without
silently reading private histories or rewriting user files.

Planned product surface:

- `wavemind connect` for an opt-in local setup, capability detection, health
  checks, and reversible connector configuration;
- the same cited Experience Packet across Python, TypeScript, MCP, OpenAI
  Agents, Anthropic hooks, LangGraph, and HTTP;
- stable workspace identity, tenant namespaces, cross-client handoff, replay,
  approval, rejection, rollback, and deletion;
- a Studio Learning Inbox that shows what was learned, why it was promoted,
  where it applies, and how to undo it;
- official registry/package distribution plus public reference projects and
  independent pilot evidence.

WaveMind Connect is admitted only after a clean install reaches a first
cross-client recall in under five minutes without cloud registration, replay is
identical across supported clients, private-history access remains explicit
opt-in, namespace leakage is zero, and frozen public-repository tasks show a
measurable benefit over the same agents without WaveMind.

## Current Position

Today WaveMind is strongest when the memory set is small to medium and memory
policy matters more than raw vector-database scale:

- SQLite is the source of truth for text, metadata, vectors, TTL, recall state,
  tags, and namespaces.
- PostgreSQL is available as an explicit source-of-truth backend for
  multi-tenant deployments that need managed database operations.
- NumPy exact search is reliable but linear.
- Quantized int8 search is available as an explicit compression experiment with
  compact local storage and int32-safe scoring, but it is not yet a latency win
  over NumPy exact search on the checked local curve.
- Annoy exists as an ANN option, but current recall still needs tuning.
- FAISS, pgvector, and Qdrant are exposed as explicit optional
  candidate-index backends.
- FAISS can persist a validated index snapshot and id map for single-node
  deployments where startup rebuild time matters. Persisted FAISS metadata now
  includes a SHA-256 checksum over normalized source-of-truth vectors, so stale
  snapshots with matching ids are rebuilt instead of trusted.
- A Docker-backed production index profile now compares persisted FAISS,
  service-mode Qdrant, and PostgreSQL/pgvector on the same generated vectors.
- A service-backed production load profile now includes tuned 100000-vector
  Qdrant and 1M-vector persisted FAISS runs. Qdrant reaches `recall@10 1.000`,
  p99 `21.26 ms` at 100k with a checked-in estimate of `$1.39` per 1M queries.
  Persisted FAISS reaches `recall@10 1.000`, p99 `57.71 ms` at 1M, and an
  estimated `$4.17` per 1M queries with 6 replicas for 100 qps. The older tuned
  1M Qdrant load profile reaches `recall@10 0.984` but misses the p99 gate at
  `137.86 ms`; the newer streaming 1M Qdrant profile passes with `recall@10
  1.000`, p99 `26.37 ms`, safe upsert chunks, wait-after-build, and 100 warmup
  queries.
- The streaming compressed FAISS IVF-PQ profile now has a checked-in 10M run:
  target recall@10 `0.990`, p99 `60.13 ms`, and valid SLO/cost status.
- The streaming runner now also has real service smokes for Qdrant and
  PostgreSQL/pgvector. Qdrant reaches target recall@10 `1.000`, p99 `17.90 ms`
  over 1000 vectors / 20 queries; pgvector reaches target recall@10 `1.000`,
  p99 `7.62 ms` over the same smoke shape. The tuned streaming 1M Qdrant service
  run reaches target recall@10 `1.000`, p99 `26.37 ms`, and valid SLO/cost
  status in `benchmarks/production_streaming_load_qdrant_1m_tuned_results.json`.
  The sharded Qdrant service smoke now runs against two real Qdrant services,
  reaches target recall@10 `1.000`, p99 `16.02 ms`, and records id routing plus
  parallel fanout merge in
  `benchmarks/production_streaming_load_qdrant_sharded_smoke_results.json`.
  Checked 10M reproduction contracts live in
  `benchmarks/production_streaming_load_qdrant_10m_plan.json`,
  `benchmarks/production_streaming_load_qdrant_sharded_10m_plan.json`, and
  `benchmarks/production_streaming_load_pgvector_10m_plan.json`. Real checked
  10M results now exist for single-service Qdrant, four-service sharded Qdrant,
  and four-service pgvector; the plans remain the exact reproduction contracts.
  The same
  runner now emits resumable checkpoint paths for large-N ingest, and
  `benchmarks/production_streaming_load_qdrant_sharded_100m_plan.json` is the
  checked preflight contract for a future 100M sharded Qdrant service run.
- `.github/workflows/production-streaming-load.yml` is the manual large-N
  runner for those contracts. It can restore a prior checkpoint artifact, run
  Qdrant, sharded Qdrant, pgvector, or FAISS IVF-PQ profiles on a sized runner,
  upload checkpoint/result artifacts, and optionally commit refreshed benchmark
  and strict-evidence reports after a real service run.
- `benchmarks/ingest_production_streaming_artifact.py` is the maintainer-side
  promotion gate for those large-N artifacts. It validates downloaded
  `production-streaming-load-results` artifacts before they become checked-in
  evidence, rejects smoke files or mismatched engine/size/SLO rows, copies only
  recognized 10M/50M/100M result JSON files, and can refresh the public
  leaderboard/readiness/evidence artifacts from the accepted result.
- `benchmarks/production_readiness_gate.py` turns checked-in artifacts into a
  production verdict. The current WaveMind core gate is `1.000` (`39/39` pass,
  `0` action required, `0` fail). Live Zep competitor evidence is tracked
  separately because a missing commercial competitor credential should not block
  WaveMind's own production readiness verdict.
- `benchmarks/kubernetes_serverless_lifecycle_smoke_results.json` now records a
  real four-node, three-zone kind lifecycle: PVC-backed PostgreSQL, Qdrant, and
  Redis preserve all `24/24` memories through two scale-to-zero cycles; write
  and delete coherence reach `3/3` within `1.14 s`; the 120-request burst has
  zero errors and p99 `1.46 s`. This is non-loopback Kubernetes evidence, not a
  managed Knative/KEDA claim.
- `benchmarks/kubernetes_postgres_qdrant_dr_smoke_results.json` now records an
  independent-namespace disaster-recovery drill: a checksummed PostgreSQL
  archive restores into fresh PVCs, an empty Qdrant index rebuilds exactly to
  `24/24`, recall remains `1.000` after recovery API replacement, and restore
  completes in `20.45 s`. Managed PostgreSQL PITR, remote object storage, and
  multi-region recovery remain strict external evidence requirements.
- `benchmarks/production_evidence_gate.py` is the stricter production-claim
  boundary. It does not let local loopback evidence unlock remote service-node,
  active-active, managed-serverless, 10M service, 50M, or 100M scale claims.
  The current strict gate is intentionally `action_required` until real remote
  and large-service artifacts are committed. `wavemind production-evidence
  --strict` exposes the same gate as an operator/release preflight.
- `wavemind production-evidence-preflight --write-artifacts` is now the
  operator prerequisite check before running those strict jobs. It writes
  `benchmarks/production_evidence_preflight_results.json` and
  `benchmarks/PRODUCTION_EVIDENCE_PREFLIGHT.md`, verifies remote endpoint env,
  service index env, FAISS storage paths, plan artifacts, disk headroom, and
  exact output-producing commands, and can fail deployments with
  `--fail-on-action-required`.
- `wavemind production-evidence-env --write-artifacts` is the secret-safe
  environment contract for those jobs. It writes
  `benchmarks/production_evidence_env_contract.json`,
  `benchmarks/PRODUCTION_EVIDENCE_ENV.md`, and
  `deploy/cluster/production-evidence.env.example`, mapping required and
  recommended variables to GitHub Actions secret names, workflow inputs,
  artifacts, and locked claims without committing credential values.
- `wavemind release-claims --write-artifacts --fail-on-blocked` is the compact
  release-facing claim contract. It writes
  `benchmarks/release_claims_results.json` and `benchmarks/RELEASE_CLAIMS.md`,
  allows core library releases when readiness/audit pass, and keeps remote,
  managed-serverless, 50M, and 100M production claims locked until strict
  evidence artifacts pass.
- `wavemind scale-gap --write-artifacts` is the large-N proof gap contract. It
  joins the 10M/50M/100M production run plan with strict evidence, preflight
  state, exact commands, missing environment, and nearest checked baselines, so
  the next scale work is a ranked execution queue rather than a loose roadmap
  note.
- `benchmarks/cost_efficiency_leaderboard.py` now joins checked-in measured
  production-load artifacts with plan-only 10M/50M/100M run contracts into
  `benchmarks/cost_efficiency_results.json` and `benchmarks/COST_EFFICIENCY.md`.
  It ranks recall, p99, SLO, compute cost per 1M queries, monthly cost, and
  target memory count by target class, and exposes the same summary in
  `docs/data/leaderboard-status.json`. Planned rows remain cost/capacity
  contracts only until strict large-N result artifacts pass.
- `benchmarks/agent_impact_leaderboard.py` now turns checked-in behavioral
  artifacts into `benchmarks/agent_impact_results.json` and
  `benchmarks/AGENT_IMPACT.md`. It ranks WaveMind variants across task success,
  stale-fact safety, context savings, long-memory evidence retrieval, and
  LongMemEval answer-quality smoke results, then exposes the same summary in
  `docs/data/leaderboard-status.json` and the static dashboard. This is the
  public evidence layer for "agents use fewer tokens and make fewer memory
  mistakes"; it remains bounded to the listed scenarios until larger public
  answer-quality runs are checked in.
- The Experienced Work Agent now compiles typed, firewall-checked experience
  references into executable tool plans and learns only from verified runtime
  outcomes. Its frozen 60-training / 30-held-out local benchmark covers coding,
  support, and enterprise workflows; the current 12/12 admission records task
  success `16.7% -> 100%`, repeated errors `83.3% -> 0%`, 25% fewer tool
  steps, 40% less context, and p95 within the 20% budget. This is controlled
  local product evidence, not yet a public-dataset or external-agent claim.
  Goal 4 subsequently tested a stricter LongMemEval-V2 architecture on 451
  frozen questions and failed quality admission: full uplift was `-0.44 pp`,
  untouched-419 uplift was `-1.19 pp`, despite `41.0%` context reduction and
  only `+1.59 ms` p95 overhead. The failed experiment is preserved in
  `benchmarks/goal4_quality_experiment_results.json`; its held-out results are
  not reused for tuning.
- The Verified Agent Experience Runtime now captures one event contract across
  Python, HTTP, OpenAI Agents, Anthropic hooks, LangGraph, MCP, and TypeScript;
  redacts and bounds payloads; learns only from independent outcome evidence;
  promotes shadow procedures after repeated validation; selectively injects
  cited packets; and exposes approval, rejection, provenance, and rollback in
  Studio. Its frozen local admission passes 15/15 checks across 150 tasks in
  travel, customer support, and shopping assistant: task success `20% -> 100%`,
  repeated errors `-100%`, context `-39.2%`, unnecessary interventions `0%`,
  and runtime p95 `6.12 ms`. A read-only STATE-Bench Agent Learning adapter is
  runner-ready against the exact official 300-trajectory train split. This is
  not an official paid STATE-Bench result.
- `wavemind init` now creates runnable Python, TypeScript, MCP, and Docker
  starters without deleting unrelated files. The Python starter promotes a
  lesson only after three verified outcomes and prints a persisted Experience
  Packet; `wavemind doctor` verifies Python, SQLite, state writes, encoder and
  compiler behavior while reporting optional Node, Docker-engine, and MCP
  capabilities separately.
- `wavemind memory-safety-admission` now freezes 375 attacks and 25 benign
  controls, including structural attacks without prompt-injection keywords.
  It requires zero attack escapes, zero tenant leakage, zero untrusted
  promotion, 100% benign acceptance, exact SQLite rollback/provenance parity,
  and three identical verdict fingerprints on one source SHA.
- `wavemind integration-admission` now executes the mandatory Python, OpenAI
  Agents, Anthropic, MCP, LangGraph, HTTP, portability, Mem0-import, and packed
  TypeScript SDK contracts. It requires citation parity across five provider
  surfaces, exact bundle replay, a live clean-package memory lifecycle, safe
  retry/cancellation/concurrency behavior, exact source SHA, and three
  identical verdict fingerprints with no skipped mandatory cases.
- `benchmarks/memory_os_intelligence_report.py` now turns checked-in Memory OS
  worker evidence into `benchmarks/memory_os_intelligence_results.json` and
  `benchmarks/MEMORY_OS_INTELLIGENCE.md`. It exposes hot-query prewarm,
  transition-learned predictive prefetch, priority learning, adaptive
  forgetting, consolidation, Redis coordination, canary status, and the
  production-admission boundary as a standalone public report.
- `benchmarks/cluster_autoscale_report.py` now turns checked-in cluster,
  operator, rebalance, active-active, CRDT, and 100M capacity-envelope evidence
  into `benchmarks/cluster_autoscale_results.json` and
  `benchmarks/CLUSTER_AUTOSCALE.md`. It is the standalone public report for
  autoscale/readiness claims while keeping real 100M latency/SLO claims locked
  behind strict remote evidence.
- `wavemind production-admission --target-memories ... --engine ...` is the
  deploy-facing large-N gate. It maps a requested 10M/50M/100M deployment to the
  required strict evidence profile, writes
  `benchmarks/production_admission_results.json` and
  `benchmarks/PRODUCTION_ADMISSION.md`, and returns non-zero with
  `--fail-on-blocked` until the matching strict result artifact passes. Plan-only
  contracts remain useful for operators, but never admit production traffic.
- `benchmarks/strict_evidence_readiness_report.py` now joins strict production
  evidence, preflight, dispatch, scale plans, scale gaps, release claims, and
  leaderboard freshness into `benchmarks/strict_evidence_readiness_results.json`
  and `benchmarks/STRICT_EVIDENCE_READINESS.md`. It verifies that every
  remaining remote/10M/50M/100M requirement has a safe dispatch command,
  download command, ingest command, strict validation command, refresh command,
  locked claim, and blocker category, while keeping all production claims
  locked until real artifacts pass.
- `wavemind memory-os-plan` is now the read-only scheduler preflight for the
  adaptive Memory OS worker set. It turns stats and query-audit traffic into
  concrete cadences, worker counts, Redis/shared-cache requirements,
  distributed-lock requirements, and commands for prewarm, predictive prefetch,
  consolidation, adaptive forgetting, maintenance, and architecture-advice
  loops without mutating memory state. It also reads previous Memory OS policy
  audit events, exposes `policy_manifest`, `policy_history`,
  `policy_escalation_ids`, and `policy_auto_adjustments`, promotes
  `--cache-mode auto` to Redis when prefetch-policy gaps repeat, and emits
  production `memory-os` commands with `--lock-required` when the planned worker
  set needs a distributed single-flight lock.
- The same Memory OS scheduler now emits a machine-readable `execution_plan`:
  ordered steps, singleton versus worker-pool run scopes, state-mutating task
  ids, Redis and lock environment requirements, blocked tasks, warnings, and a
  `safe_to_run` flag. This makes production worker rollout auditable before any
  background job mutates memory state.
- `wavemind memory-os-admission --target-memories ...` is now the strict
  deployment-facing gate for that worker set. It turns the scheduler plan into
  `benchmarks/memory_os_admission_results.json` and
  `benchmarks/MEMORY_OS_ADMISSION.md`, and refuses production admission when
  the direct sequential/adaptive A/B does not show positive Memory OS uplift,
  p95 exceeds either the 20 percent or 5 ms regression limit,
  query-audit traffic has not enabled prewarm/predictive workers, Redis/shared
  cache or distributed-lock wiring is missing, mutation tasks are not
  singleton/idempotent, the policy manifest is incomplete, or million-plus
  targets still require architecture evidence. `--allow-plan-only` keeps the
  runbook visible without admitting production automation.
- `wavemind memory-os-canary` is now the staging proof path for that gate. It
  seeds representative memories and query-audit traffic, runs one Memory OS
  cycle, verifies hot-query prewarm, predictive prefetch, bounded priority
  learning, TTL cleanup, and then checks that scheduler admission passes when
  Redis/cache and distributed-lock URLs are declared. It writes
  `benchmarks/memory_os_canary_results.json` and
  `benchmarks/MEMORY_OS_CANARY.md`. This canary intentionally does not unlock
  remote Kubernetes, real Redis, 10M, or 100M production claims.
- `wavemind memory-os-evolution` is now the multi-cycle policy-learning proof
  for the same worker set. It writes
  `benchmarks/memory_os_policy_evolution_results.json` and
  `benchmarks/MEMORY_OS_POLICY_EVOLUTION.md`, then verifies that repeated
  required policy gaps become history-backed suggestions and scheduler
  escalations while stable OK policies, hot-query prewarm, predictive prefetch,
  priority learning, and required worker tasks stay active. It is deterministic
  local/staging evidence; real production automation remains locked behind
  Redis, distributed lock, runtime env, and strict large-scale evidence.
- `POST /feedback`, `POST /feedback/batch`, `wavemind feedback`, and
  `wavemind feedback-batch` now expose explicit useful/not-useful recall
  signals. They update priority/hotness, persist state, emit audit events,
  reject bad namespace items, and invalidate API cache entries for the affected
  namespace, so agent feedback can become an operational memory signal instead
  of a Studio-only UI action.
- `benchmarks/redis_api_load_benchmark.py` now exercises the batch feedback
  endpoint through real multi-process FastAPI workers and a real Redis cache:
  one writer records accepted/rejected feedback, Redis cache is invalidated,
  and another worker can no longer replay the stale cached recall.
- `benchmarks/vectordbbench_dataset.py` exports a VectorDBBench custom dataset
  with `train.parquet`, `test.parquet`, `neighbors.parquet`, and
  `scalar_labels.parquet`. This makes the public vector-database benchmark path
  runner-ready without claiming an official VectorDBBench leaderboard score yet.
- The scale-readiness profile now includes sustained mixed HTTP cluster load
  across 4 real localhost API nodes: quorum writes, normal queries, node
  failover queries, replicated deletes, missing-replica repair, and p99
  operation latency are all checked by the readiness gate.
- The same scale-readiness profile now includes sustained active-active mesh
  sync across 3 independent regions and 3 namespaces: 18 writes, 90 region-pair
  syncs, cursor tracking, tombstone propagation, field-only hotness sync,
  actor-watermarked field-state CRDT convergence with missing/lag diagnostics,
  final no-op imports `0`, convergence `1.000`, delete suppression `1.000`,
  and success `1.000`.
- `benchmarks/local_http_cluster_smoke.py` is now a standalone CI gate for the
  same service-mode path. It starts 4 real localhost API processes with isolated
  SQLite stores, uses RF=3 and quorum-sized `read_fanout=1`, and currently
  passes with success `1.000`, failover hit `1.000`, delete suppression `1.000`,
  one repaired replica, post-load cluster health `true`, degraded nodes `0`,
  and p99 `348.83 ms`.
- `benchmarks/http_cluster_load_benchmark.py` is the remote service-node runner
  for the same mixed workload. It takes real `--node id=https://host` API URLs
  or a repeatable `--nodes-file deploy/cluster/external-http-cluster.sample.json`
  manifest, emits `slo_pass`, and is the next deployment gate before any
  external-cluster production claim. The production readiness gate now tracks
  the optional checked-in external run as non-gating evidence and rejects sample
  or fixture sources.
- `.github/workflows/external-http-cluster-load.yml` can run that remote
  service-node profile from GitHub Actions using either newline/comma-separated
  nodes or `nodes_manifest_json`, upload the result, and optionally commit
  refreshed leaderboard artifacts once a real deployment is available.
- `benchmarks/local_http_active_active_smoke.py` is also the remote
  active-active region runner when used with repeated `--region id=https://host`
  arguments or a repeatable
  `--regions-file deploy/cluster/external-http-active-active.sample.json`
  manifest. It writes `benchmarks/external_http_active_active_results.json`,
  validates convergence, delete propagation, cursor idempotency, final no-op
  sync, p99, and `slo_pass`, and is tracked as non-gating external evidence
  until a real regional deployment artifact is committed.
- `benchmarks/external_http_active_active_loopback.py` now starts real
  localhost API regions, passes their URLs through the same external
  active-active runner, and writes
  `benchmarks/external_http_active_active_loopback_results.json`. This keeps the
  URL-based transport contract green in CI without pretending that localhost is
  remote Kubernetes/serverless evidence.
- `.github/workflows/external-http-active-active.yml` can run that remote
  region profile from GitHub Actions using either newline/comma-separated
  regions or `regions_manifest_json`, upload the result, and optionally commit
  refreshed leaderboard/readiness artifacts once real regions are available.
- `wavemind active-active-admission --allow-plan-only` now publishes the
  deployment-facing active-active admission contract. It joins strict external
  evidence, active-active preflight state, missing env, required artifact, and
  next GitHub Actions command, while `--fail-on-blocked` keeps real production
  rollout locked until `benchmarks/external_http_active_active_results.json`
  passes.
- `.github/workflows/serverless-observed-telemetry.yml` is a diagnostic
  URL-pool capacity probe and writes `observed-telemetry.remote-candidate.json`.
  It cannot unlock managed-serverless claims because cold-start/scale-out inputs
  and max-scale RPS extrapolation are not provider evidence.
- `.github/workflows/managed-serverless-cloud-run.yml` is the strict managed
  path. It authenticates with GitHub OIDC, verifies Cloud Run service/revision
  configuration, runs a scale-from-zero burst, and joins the client run with
  Cloud Monitoring request count, request latency, startup latency, and instance
  count. Only that provider-observed schema can produce
  `deploy/serverless/observed-telemetry.remote.json` for admission.
- `deploy/cloud/gcp-managed-serverless` is the validated Terraform provisioning
  root for that path. It pins the Google provider, requires an immutable image
  digest, separates runtime and evidence identities, restricts GitHub OIDC to
  `CaspianG/wavemind` on `main`, keeps Cloud Run at zero minimum instances, and
  binds the runtime only to the four required external-state secrets. Apply is
  intentionally manual because it creates billable cloud resources.
- `wavemind serverless-admission --allow-plan-only` now publishes the
  deployment-facing managed/serverless admission contract. It joins strict
  serverless telemetry evidence, remote-node preflight state, missing env,
  required artifact, and next GitHub Actions command, while
  `--fail-on-blocked` keeps hosted/serverless rollout locked until
  `deploy/serverless/observed-telemetry.remote.json` passes.
- `wavemind multimodal-admission --allow-plan-only` now publishes the
  deployment-facing multimodal admission contract. It uses the structured-memory
  report as the local API contract. The checked real local artifact now proves
  pinned text/image/audio/video/3D encoder quality over 1000 public assets and
  200 independent queries, explicit compatible shared spaces, per-modality
  precision and encoding budgets, three stable exact-SHA verdicts, leakage
  protection, and a complete S3-compatible lifecycle through local MinIO.
  Admission is `admitted` for that exact evidence boundary.
- `wavemind multimodal-external-evidence --manifest ...` remains the
  reproducible storage/provenance contract for explicitly precomputed vectors.
  It cannot unlock real-encoder admission.
- The scale-readiness profile now includes a deterministic 100M-memory capacity
  envelope: 32768 namespace buckets, weighted rendezvous zone-aware placement,
  128 nodes, 8 zones, replication factor 3, node/zone-loss availability `1.000`,
  distinct replica rate `1.000`, zone-spread rate `1.000`, bounded placement
  skew, bounded per-node storage, and a 128-to-160-node scale-out movement audit.
  This is capacity planning evidence, not a 100M latency benchmark.
- pgvector now exposes HNSW `m`, `ef_construction`, `ef_search`, iterative-scan
  controls, scan bounds, and an explicit exact-search mode for recall audits.
  The checked-in HNSW profile uses `ef_search=400`, which improves
  50000-vector recall but still misses the production recall target; exact mode
  is available to separate pgvector approximation loss from WaveMind ranking.
  The benchmark runners now expose `pgvector-exact` and
  `pgvector-iterative` as named engines, so pgvector can be tuned under the
  same SLO/cost gate instead of being tracked as one opaque failing backend.
  The checked-in service-backed tuning artifact now shows 50000-vector
  `pgvector-exact` at recall@10 `1.000` / p99 `76.98 ms` and
  `pgvector-iterative` at recall@10 `0.970` / p99 `55.19 ms`
  in `benchmarks/production_pgvector_tuning_results.json`.
- Candidate indexes expose health snapshots, count/id drift checks, HTTP/CLI
  rebuild operations, and Prometheus-compatible index-health metrics.
- `wavemind scale-plan`, `WaveMind.scale_plan()`, and `GET /scale-plan` are
  available as deployment guardrails: they map current and target memory counts
  to a scale tier, status, recommended index, warnings, and concrete actions.
- `wavemind advise`, `advise_memory_architecture()`, and
  `GET /architecture/advice` turn live stats plus target scale into an operator
  checklist for ANN/service index selection, sharding, cache, DR drills,
  observability, load tests, replication capacity, read-quorum/fanout tuning,
  and multimodal readiness.
- `MemoryOSWorker`, `POST /memory-os/run`, and `wavemind memory-os` can now
  embed that architecture-advisor output into the same adaptive maintenance
  report that handles hot-query prewarm, priority prediction, adaptive
  forgetting, TTL cleanup, and concept consolidation. The report also returns
  machine-readable self-improvement suggestions with ids, severity, actions,
  and evidence, plus a policy manifest that makes prefetch, priority,
  forgetting, consolidation, scale, and coordination decisions explicit. Studio
  and operator surfaces do not need to parse prose. The readiness gate now
  fails if the checked-in Memory OS profile does not emit production-scale
  service-index, namespace-sharding, production-controls, load-test,
  multimodal-readiness advice, typed suggestions backed by evidence, and the
  policy decisions required to explain the worker's strategy.
- `RedisMemoryOSLock`, `wavemind memory-os --lock-required`, and
  `/memory-os/run` lock fields add a Redis-backed single-flight guard for
  production Memory OS cycles. The lease now uses atomic owner-checked release,
  automatic heartbeat renewal, and a Redis job receipt. Completed retries are
  skipped, failed receipts are released for retry, and Kubernetes supplies a
  pod-scoped run id.
- `benchmarks/memory_os_runtime_soak.py` exercises Redis semantics locally.
  Production admission accepts only `memory_os_remote_worker_soak.v1` evidence
  from two or more HTTPS workers and non-loopback TLS Redis. That evidence must
  span at least six hours and 500 worker cycles, be less than 24 hours old,
  match the exact 40-character release commit on every worker, and report zero
  request errors, lock breaches, duplicate mutations, and state corruption.
  The local 20-round artifact remains a regression test and cannot unlock
  production. The six-hour workflow targets a durable self-hosted evidence runner
  because GitHub-hosted jobs terminate at the six-hour limit before evidence
  upload; the runner itself can also be executed from any durable operator host.
  The checked evidence for commit `23edad3b172fe0480e3b49640071c1930304c665`
  passes all 500 cycles over 21,600.119 seconds with two remote workers and zero
  request failures, lock breaches, duplicate mutations, state corruption, or
  worker errors. This closes Memory OS admission for that exact release and
  topology; subsequent releases and topology changes require a fresh soak.
- The Memory OS policy bundle now defines shadow, canary, staged, and production
  phases; automatic promotion is disabled. Helm exposes both
  `memoryOs.emergencyStop=true` and `memoryOs.suspend=true`, so operators can
  stop adaptive mutations while the normal recall path remains available.
- Namespace sharding is available for local multi-tenant SQLite deployments.
- Deterministic cluster placement planning is available through
  `build_cluster_plan()` and `wavemind cluster-plan`, including replica sets,
  node/zone-loss simulation, read/write quorum reporting, a Kubernetes
  StatefulSet manifest skeleton, and a scheduled repair CronJob manifest.
- Cluster autoscale planning is available through
  `build_cluster_autoscale_plan()`, `wavemind cluster-autoscale-plan`, and
  `POST /cluster-autoscale-plan`: it maps target memories, replication factor,
  per-node capacity, and headroom into required node count, future nodes,
  bounded per-node load, namespace movement actions, and an optional rolling
  rebalance plan with bounded batches, read/write quorum, drain-node target
  checks, and checkpoint/repair/validation requirements for every batch.
- Control-plane config safety is available through `ControlPlaneConsensus` and
  `wavemind control-plane-consensus`: cluster membership/operator changes can
  be guarded by a majority leadership lease, monotonic terms, monotonic config
  revisions, stale-leader rejection, stale-revision rejection, and
  minority-partition rejection. This is a deterministic Raft-like safety
  preflight for config changes, not a full networked Raft log.
- The Helm chart in `deploy/helm/wavemind` provides a StatefulSet,
  normal/headless Services, optional auth Secret wiring, persistent per-pod
  storage, scheduled `cluster-repair` CronJob, and opt-in Memory OS CronJobs
  that call `/memory-os/plan` before `/memory-os/run`. The Memory OS CronJob
  now applies plan output before mutation: planned distributed-lock
  requirements are passed into `/memory-os/run`, and a Redis-required plan
  exits early when `runtime.redisUrl` is not configured. PostgreSQL, Qdrant,
  Qdrant API credentials, and Redis can now be wired from existing Kubernetes
  Secrets. Helm rendering fails when a production store/index is selected
  without its required backend Secret.
- GitHub Actions builds and publishes the official
  `ghcr.io/caspiang/wavemind` container image for `main` and version tags, and
  `full-check` validates Helm lint/template rendering. The published image now
  installs the production dependency set, and CI runs a PostgreSQL + Qdrant +
  Redis lifecycle with remember/query, API restart, persisted recall, backend
  counts, and shared-cache verification.
- `deploy/remote` now provides a three-region SSH production-lab path. Its
  inventory rejects loopback/sample sources and duplicate hosts/URLs/regions/
  zones; live attestation verifies Docker, CPU, RAM, disk, and unique hashed
  machine identities before deployment. The workflow keeps pinned SSH host
  keys, API/database secrets, deployment health, public endpoint probing, and
  external active-active evidence separate. A one-host masquerade was tested
  against a real remote machine and correctly rejected by duplicate machine
  identity. Three independent remote hosts are still required before strict
  active-active admission can pass.
- `deploy/cloud/gcp-remote-active-active` now provides the validated Terraform
  provisioning root for those three hosts. It creates separate regional GCE
  machines, zones, static addresses, restricted SSH/API firewalls, Shielded VM
  settings, Docker bootstrap, and the exact JSON inventory consumed by the
  remote workflow. Apply remains manual and billable; provisioning is not
  counted as active-active evidence until attestation, transport load, and the
  physical stop/recovery drill all pass.
- `deploy/cloud/gcp-qdrant-100m` provides the matching eight-host GCE topology
  for the strict 100M path: eight unique zones across four regions, 16 GB RAM
  per host, 100 GB disks, restricted SSH, no public Qdrant ingress, Docker
  bootstrap, and the exact remote-scale inventory output. It still requires a
  durable self-hosted runner and a measured resumable run before the claim can
  pass.
  The same module now creates an isolated 32 GB / 250 GB controller by default,
  pins the GitHub Actions runner archive and checksum, registers the
  `self-hosted-large` label only with a post-apply short-lived token, and
  provides explicit deregistration before teardown.
- The remote workflow now executes a physical region failure drill after the
  transport SLO run. It stops the selected API container over SSH, requires the
  endpoint to become unavailable while two survivors continue writes and
  tombstones, restarts the region, waits for health, and requires convergence,
  delete suppression, and final no-op sync. Strict active-active evidence now
  requires the transport artifact and this failure/recovery companion together.
- `deploy/operator` and `wavemind operator-*` commands provide the first
  Kubernetes operator-style control plane: a `WaveMindCluster` CRD, RBAC,
  operator Deployment, sample custom resource, deterministic reconciliation
  renderer, and an in-cluster loop that applies Services, StatefulSet,
  rebalance ConfigMap, repair CronJob, and Memory OS CronJob resources.
- The `WaveMindCluster` CRD now includes `spec.memoryOs`. Operator reconcile
  renders `<cluster>-memory-os` CronJobs that call `/memory-os/plan` before
  `/memory-os/run`, apply planned distributed-lock requirements, and exit
  before mutation when Redis is required but `spec.cache.redisUrl` is missing.
  Operator status exposes `MemoryOSReady`,
  `status.memoryOs.redisRequired`, and `status.memoryOs.redisConfigured` so
  unsafe multi-replica Memory OS scheduling is visible before state mutation.
- The `WaveMindCluster` CRD now exposes a `status` subresource. `wavemind
  operator-status`, `operator_status()`, and the in-cluster operator loop can
  produce and patch Kubernetes-style conditions for resources, capacity,
  autoscaling, rolling rebalance planning, scheduled repair, Memory OS
  scheduling, and control-plane safety. The production readiness gate now
  requires status phase `Ready`, `RebalancePlanned`, `MemoryOSReady`,
  `ControlPlaneReady`, and all operator readiness conditions before the
  operator criterion passes.
- The operator Deployment now runs redundant replicas with Kubernetes
  Lease/etcd-backed leader election. Lease create/renew/takeover operations use
  `resourceVersion` compare-and-swap; followers remain read-only, expired
  leaders can be replaced, RBAC includes `coordination.k8s.io/leases`, and
  operator status records the current holder and transition count. The existing
  deterministic majority/revision profile remains a config-safety gate rather
  than a claim of a custom Raft implementation.
- The four-node Kubernetes CI failure drill now passes `14/14` checks with
  traceable commit/run provenance: leader deletion and Lease takeover,
  post-failover StatefulSet scaling, CR status handoff, data-pod replacement,
  PDB/topology protection, full CR-driven rolling upgrade, and API recovery on
  every upgraded replica. Remote staging and multi-region admission remain open.
- The `WaveMindCluster` CRD now includes `spec.controlPlane.consensus`. Operator
  status embeds the same majority leader lease/config revision safety profile
  used by the standalone `wavemind control-plane-consensus` gate, so production
  config changes are blocked unless stale leaders, stale revisions, and
  minority partitions are rejected.
- The `WaveMindCluster` CRD is capacity-aware: `spec.autoscaling.targetMemories`
  plus `maxMemoriesPerNode` and `headroom` use the autoscale planner during
  reconciliation, raising StatefulSet replicas and HPA min/max replicas and
  annotating resources with calculated capacity targets. When a target is set,
  reconciliation also emits a bounded `<cluster>-rebalance-plan` ConfigMap with
  full-plan metadata, move count, batch count, quorum, and
  checkpoint/repair/validation requirements while keeping only a preview of
  early batches inside the Kubernetes object.
- `deploy/serverless` and `wavemind serverless-sample` provide the first
  serverless deployment planner: a Knative scale-to-zero Service plus a valid
  KEDA Deployment/Service/ScaledObject profile. The profile requires external
  Postgres for source-of-truth state, external Qdrant for candidate search,
  Redis for shared hot-query cache, and API keys from Kubernetes Secrets.
- `WaveMindServerlessSpec.operational_profile()` and the scale-readiness gate
  now check deterministic serverless operating assumptions: target request
  rate, required replicas, burst capacity, external state, scale-to-zero safety,
  cold-start budget, and estimated monthly compute cost.
- `ServerlessObservedTelemetry` and `wavemind serverless-sample
  --operational-profile --observed-telemetry <json>` define the real-cluster
  telemetry contract. The profile now fails when observed RPS, p99,
  cold-start, error-rate, scale-out lag, max replicas, or cost miss the target.
  `benchmarks/serverless_observed_telemetry_benchmark.py` now checks in measured
  loopback telemetry from a balanced pool of real local WaveMind HTTP API
  replicas with warmed hot-query cache. It records measured pool RPS,
  per-replica RPS, cold start, p95/p99, error rate, and the max-scale horizontal
  capacity estimate. The same runner now also accepts repeated `--node`
  HTTP/HTTPS API URLs, `--api-key`, `--seed-mode`, and an external cold-start
  metric, so remote Knative/KEDA or managed serverless nodes can produce the
  same telemetry contract. This is still not a real Knative/KEDA claim until a
  remote artifact is checked in.
- `HotMemoryCache`, `QueryVectorCache`, their Redis-backed variants,
  `query_with_cache()`, `query_with_vector_cache()`, `CachePrewarmWorker`, and
  `MemoryMaintenanceWorker` provide the first worker/cache primitives for hot
  namespaces, encoded query vectors, query-audit-driven cache prewarm,
  transition-learned predictive prefetch, TTL purge, field consolidation,
  concept consolidation, architecture-advice reporting, and index-health
  repair loops.
- Structured payload helpers cover image captions, audio transcripts, video
  transcripts/scenes, 3D asset descriptors, tables, events, and knowledge graph
  triples while preserving modality metadata in the same memory API. The first
  `CrossModalMemoryLayer` adds deterministic shared descriptor embeddings,
  persisted cross-modal vectors, target-modality routing,
  provenance-preserving recall across all seven payload types, and a strict
  precomputed-vector path for externally computed CLIP/audio/video/3D
  embeddings. `validate_precomputed_cross_modal_contract()` adds a production
  preflight for those external vectors: target-modality routing, global
  retrieval, persisted finite normalized vectors, provenance, and separation
  margin across image, audio, table, event, video, 3D, and graph payloads.
  `check_cross_modal_encoder_health()` is the active encoder health gate for
  encoders that produce both payload and query vectors: it checks finite
  normalized vectors, dimension compatibility, global precision@1,
  target-modality routing, p95 encode latency, and separation margin before a
  multimodal backend is admitted into production evidence.
  `SentenceTransformersCrossModalEncoder` adds an optional
  CLIP-style local image/text backend without making sentence-transformers or
  Pillow mandatory for the base install. `S3AssetStore` adds verified
  content-addressed object-store manifests for large media assets, so
  multimodal memories can carry sha256, byte-size, media-type, and verification
  provenance without storing binary payloads in SQLite or Postgres.
- `benchmarks/scale_readiness_benchmark.py` now checks 1M-memory simulated
  namespace placement, full rolling autoscale rebalance planning,
  control-plane majority lease/config revision safety,
  quorum-replicated runtime behavior, cursor-based
  active-active namespace delta sync, sustained active-active mesh sync,
  field-only hotness delta sync, actor-watermarked field-state CRDT sync with
  missing/lag diagnostics,
  service-mode distributed namespace sharding with
  primary-loss recall, missing-replica repair, real HTTP shard transport,
  concurrent namespace traffic, and tombstone-aware delete
  repair, anti-entropy background repair through `DistributedRepairWorker`
  and `wavemind cluster-repair`, Kubernetes CronJob generation for scheduled
  repair, checksummed replicated snapshot/restore with offsite and
  portable-archive verification, S3-compatible object-store upload,
  latest-archive metadata, remote download, retention verification, and a
  deterministic object-store disaster-recovery drill, query-audit cache
  prewarm, transition-learned predictive prefetch, query-vector cache,
  Redis-compatible shared rate limiting, hot-cache
  behavior, API cache mutation safety, batch recall feedback, structured-payload retrieval,
  cross-modal target-modality/provenance checks, external precomputed-vector
  compatibility checks, and object-store-backed asset manifest verification.
- `benchmarks/structured_memory_report.py` now extracts the structured/multimodal
  evidence into a dedicated public report (`benchmarks/STRUCTURED_MEMORY.md` and
  `benchmarks/structured_memory_results.json`) with dashboard/status coverage for
  typed payloads, cross-modal routing, external-vector contracts, temporal-event
  recall, knowledge-graph traversal, persistence, provenance, and latency.
- `benchmarks/memory_os_intelligence_report.py` now extracts Memory OS
  intelligence into a dedicated public report with dashboard/status coverage for
  adaptive prewarm, predictive prefetch, priority learning, forgetting,
  consolidation, Redis coordination, agent context savings, canary admission,
  and strict production-admission limits.
- `benchmarks/agent_memory_advantage_benchmark.py` now provides the strict
  controlled Memory OS uplift proof: seven same-protocol trials, 10,000 paired
  bootstrap samples, real Chroma/Qdrant baselines, positive lift in two dynamic
  categories, task success `0.389 -> 1.000`, stale errors `0.611 -> 0.000`,
  context savings `0.502`, and p95 latency within the admission budget.
- LoCoMo and LongMemEval-S execute Memory OS policies directly rather than
  reusing proxy results. LoCoMo is a small honest regression within the
  one-point gate and LongMemEval-S matches Core retrieval quality. The earlier
  451-question LongMemEval-V2 execution predates strict per-question haystack
  filtering and isolated A/B stores, so it is retained as execution history,
  not accepted as uplift evidence. The strict frozen-20 protocol currently
  ties Core and Memory OS at `0.10`.
- `wavemind agent-memory-advantage-admission` joins those four artifacts into a
  strict 13-check release gate. The controlled adaptive slice is admitted, but
  the composite public gate is blocked until the full strict LongMemEval-V2
  evidence passes. The gate rejects missing exact-SHA evidence, incomplete
  public runs, worker errors, stale-error regressions, insufficient context
  savings, or excessive p95 latency.
- `benchmarks/cluster_autoscale_report.py` now extracts cluster autoscale
  evidence into a dedicated public report with dashboard/status coverage for
  shard placement, node/zone loss availability, autoscale targets, rebalance
  checkpointing, operator reconciliation, quorum safety, active-active
  convergence, field-state CRDT behavior, and the deterministic 100M capacity
  envelope.
- Dynamic policy already covers hot memory, stale suppression, corrections,
  TTL, and namespace isolation.
- Field self-consolidation is available through `WaveMind.consolidate_concepts()`,
  `wavemind consolidate`, and `POST /consolidate`: active graph clusters can
  become durable concept memories with source-memory provenance.
- SQLite audit events, a Prometheus-compatible `/metrics` endpoint,
  process-local API latency/failure metrics, optional OpenTelemetry traces, and
  local Prometheus/OTEL Collector alert examples now cover the first
  observability layer.
- API key roles, opt-in in-process rate limiting, and Redis-compatible shared
  rate limiting are available for FastAPI deployments.
- SQLite backup, timestamped retention, restore, admin-only HTTP backup,
  replicated snapshot/restore, offsite-mirrored snapshot jobs, and verified
  `.tar.gz` snapshot archives with S3-compatible upload, latest-archive lookup,
  restore-from-latest support, remote download verification, object-store
  disaster-recovery drills, and object-store retention are available as the
  first durability layer.
- Public direct Memory OS evidence exists for full LoCoMo and LongMemEval-S.
  LongMemEval-V2 has full legacy execution evidence plus a strict frozen-20
  protocol smoke with official haystacks, isolated stores, and crash-safe
  checkpoints. A full strict rerun, at least `0.18` answer quality, and positive
  Memory OS lift remain proof-quality priorities.
- A production MCP server exposes remember, recall, feedback, forget,
  inspection, provenance/explanation, and namespace management with durable
  idempotency, namespace isolation, TTL, destructive-operation confirmation,
  stdio transport, and guarded loopback HTTP transport.

The short-term engineering target is simple: keep WaveMind's dynamic-memory
advantage while moving candidate search and filtering to production-grade
indexes.

## Technical Scaling

### 1. Candidate Indexing

Target architecture:

```text
SQLite / Postgres source of truth
        |
        v
ANN candidate index: FAISS, pgvector/HNSW, Qdrant service, or Annoy
        |
        v
WaveMind top-k memory re-ranker
        |
        v
small scoped recall set
```

Priorities:

- Add a FAISS-first index path for local and single-node production use.
- Keep SQLite as the durable local source of truth.
- Keep pgvector as an optional candidate-index backend and harden the separate
  Postgres source-of-truth backend for multi-tenant storage.
- Support external vector services such as Qdrant for larger deployments.
  The 100k service-mode Qdrant benchmark is checked in and healthy; the tuned
  1M streaming Qdrant service run now passes recall/p99 after safe chunks,
  wait-after-build, and warmup. The next promotion step is the same tuned
  profile at 10M on sized hardware.
- Rebuild and persist ANN indexes safely after batch imports or recovery. The
  first persisted FAISS snapshot path and production profile are implemented,
  including a 1M-vector checked-in load result that passes recall and p99.
  Production still needs Linux/container repeat runs and deeper latency traces.
- Tune the quantized int8 path so the now-safe compact candidate matrix becomes
  a latency win, not only a memory-footprint win, on common embedding dimensions.
- Keep the wave-field layer as a top-k re-ranker, not a full-scan scorer.

### 2. Namespace And Tenant Scale

WaveMind should scale by isolating memory early:

- shard by namespace, tenant, user, project, or agent;
- use `ShardedWaveMind` for local namespace-level SQLite sharding;
- keep namespace filters inside candidate generation where possible;
- support per-namespace quotas and retention policy;
- expose migration tools for moving one namespace between databases;
- keep deletion and TTL behavior auditable.
- use deterministic cluster placement to plan primary/replica ownership before
  a namespace is migrated to another node.
- use rolling rebalance batches with checkpoint, repair, and validation gates
  before moving production namespace ownership between nodes.

Initial target: 100k to 1M memories on one node before horizontal clustering.

### 3. Performance

The next performance work is not just "make vector search faster." The dynamic
memory policy also needs to become cheaper:

- rerank only the top candidate window;
- cache hot namespaces and hot query patterns;
- multi-worker batch recall feedback load profiles;
- run decay, graph edge updates, and consolidation in background jobs;
- keep maintenance jobs deterministic so Celery/RQ/Temporal wrappers can call
  the same `MemoryMaintenanceWorker.run_once()` path in production;
- compress or quantize embeddings where quality allows it;
- benchmark p50, p95, p99 latency separately for candidate search, reranking,
  SQLite writes, and feedback updates.
- keep long 10M/50M/100M streaming benchmark runs checkpointed so interrupted
  service ingest can resume from completed batches.
- the remote Qdrant 100M lab now turns the remaining scale contract into an
  executable private topology: eight unique SSH-attested machines across at
  least three regions, 16 GB RAM and 35 GB free disk per shard, pinned Qdrant,
  loopback-only service ports, strict-host-key SSH tunnels, resumable workflow
  checkpoints, automatic tunnel cleanup, and same-run attestation binding. The
  measured 100M result is still required before the claim can unlock.
- run `wavemind scale-plan --target-memories <N> --fail-on action_required`
  before import or deployment growth so the index choice is explicit instead of
  accidental.

Potential infrastructure:

- Redis for hot-memory/query caches and scheduled query-audit prewarm jobs;
- Celery, RQ, Temporal, or a simple built-in worker for background tasks;
- OpenTelemetry spans for profiling production requests;
- expand Prometheus-compatible metrics for latency, recall feedback, TTL expiry,
  and index health.

### 4. Field And Graph Memory

The long-term research direction is to move from "vector search plus memory
state" toward a stronger field model:

- memory-to-memory excitation for related facts;
- inhibition for newer facts that correct or conflict with stale facts;
- decay curves that can be measured and tuned;
- consolidation that can form higher-level memory nodes. The first version is
  implemented as extractive, auditable concept memories without an LLM call;
  the next step is scheduled/background consolidation and better merge policy;
- graph export/import and inspection tools;
- optional integrations with graph databases for enterprise knowledge graphs.

The current `MemoryFieldGraph` is a discrete memory graph, not a continuous
mathematical field. The goal is to make its behavior more explicit, testable,
and useful before making larger claims.

## Benchmark And Proof Roadmap

WaveMind should be evaluated on several different benchmark classes. They prove
different things and should not be mixed together.

| benchmark class | Examples | What it proves |
|---|---|---|
| Agent memory | LoCoMo, LongMemEval, LongMemEval-V2, LMEB | Long-horizon recall, updates, temporal consistency, evidence retrieval. |
| RAG answer quality | RAGBench, HotpotQA, Natural Questions | Whether retrieved memory improves final answers. |
| Retrieval quality | BEIR, MTEB Retrieval, MIRACL | Whether WaveMind preserves same-embedding retrieval quality. |
| Vector index scale | ANN-Benchmarks, VectorDBBench-style curves | Recall/latency/throughput at large vector counts. |
| Product regressions | Dynamic memory, TTL, correction, stale suppression | Whether the core memory-policy value stays intact. |

Near-term benchmark priorities:

- Admit Phase A1 Measurement Validity before resuming product tuning. Then
  improve on bounded development data in Phase A2; do not tune on the previous
  frozen 419-question split or launch a held-out run before the development
  gate passes.
- Improve the complete LoCoMo and LongMemEval direct Memory OS results beyond
  Core rather than treating admission-tolerated non-regression as uplift.
- Compare against real static Chroma or Qdrant retrieval, Mem0 OSS, and LangMem
  or LangGraph on identical reader, prompts, embeddings, token budgets,
  hardware, and seeds. Do not substitute a local imitation for a competitor.
- Use persisted FAISS, service-mode Qdrant, and pgvector as candidate engines,
  then measure WaveMind's bounded reranking overhead and policy benefit
  separately.
- Add MIRACL Russian to prove multilingual retrieval behavior.
- Add RAGBench once answer generation and citation/fidelity metrics are stable.
- Keep every published result backed by a checked-in JSON artifact and a command
  that can reproduce it.

## Community Roadmap

The community will grow if the project is easy to understand, easy to run, and
easy to improve.

Priorities:

- examples gallery and package adapters for LangChain, LangGraph, CrewAI,
  AutoGen, OpenClaw, LlamaIndex, namespace sharding, custom Python loops, and
  HTTP-only use;
- clear `good first issue` and `help wanted` labels;
- GitHub Discussions for support and design proposals;
- benchmark scripts that contributors can run locally;
- weekly benchmark refresh that regenerates the matrix/report/leaderboard and
  SVG summary, validates freshness, writes a machine-readable artifact audit,
  renders `docs/data/leaderboard-status.json`, uploads review artifacts, and
  deploys a GitHub Pages living leaderboard without scheduled bot commits to
  `main`;
- `full-check` and release workflows block stale or unsynchronized public
  benchmark artifacts with the same 8-day freshness gate;
- Docker images for the API server and sidecar mode;
- release automation, generated release-note categories, labels spec, and
  release checklist;
- support and security policy docs;
- harden the Kubernetes operator-style control plane from renderer/loop into a
  documented production controller. The current CI now proves Lease-holder
  failover, CR-driven rolling upgrade, PDB/topology protection, four service
  pods across three zones, and `1.00` quorum recall through a physically paused
  kind worker. It also proves that three PVC-backed active-active regions keep
  writing and propagating tombstones during a physical zone outage, then recover
  to `1.00` convergence without resurrection. The next gate is the same
  node/zone/region protocol on independent non-ephemeral remote staging
  clusters, followed by managed/serverless admission;
- short technical posts explaining stale memory, corrections, namespaces,
  dynamic priority, and benchmark methodology.

Community-facing rule: do not claim a win unless the benchmark is reproducible
from the repository.

## Enterprise Direction

The strongest enterprise positioning is not "another vector database." It is:

> WaveMind is the memory-behavior layer above retrieval. It decides what should
> still matter, what should fade, what should be isolated, and what should be
> forgotten.

Promising production use cases:

- enterprise agent platforms;
- customer support and CRM memory;
- developer agents with project and decision memory;
- research assistants with source-aware memory;
- trading and market-research agents after proper backtesting;
- legal, healthcare, and compliance-heavy workflows after provenance and
  access-control hardening.

Enterprise requirements:

- authentication and authorization;
- role-based access control;
- encryption at rest and in transit;
- audit logs for remember, query, recall feedback, and forget;
- backup, restore, and point-in-time recovery. SQLite backup/restore and
  SQLite point-in-time recovery through an append-only mutation journal are
  implemented. Replicated snapshot/restore, offsite-mirrored snapshot jobs, and
  portable snapshot archives with S3-compatible upload, latest-archive lookup,
  remote download verification, object-store disaster-recovery drills, and
  retention are also implemented. `wavemind postgres-pitr-plan` and
  `benchmarks/postgres_pitr_plan.json` add a database-native Postgres PITR
  runbook/preflight with WAL archiving, streaming base backup, restore target,
  replay verification, promotion, and secret-safe environment placeholders.
  Real managed-Postgres PITR drill evidence, real multi-region cloud
  disaster-recovery drills, and network-service consensus remain future work;
- data residency controls;
- SSO/OAuth integration;
- SLOs for latency, throughput, and durability;
- monitoring, alerting, and tracing;
- migration tools between SQLite, Postgres, and external vector backends.

## Milestones

### Short Term: 1 To 3 Months

- Validate adoption and upgrade telemetry for published `v2.14.0` while
  preserving its admitted source and rollback evidence.
- Complete the exact-current competitive P0 with real Mem0 OSS and LangGraph
  BaseStore under the frozen task-native protocol. A true LangMem formation
  row is separate and cannot be imitated by renaming BaseStore.
- Admit one public flagship workflow with paired success, repeated-error,
  context/cost, latency, safety, provenance, and rollback evidence.
- Unify the existing trace, verifier, Experience Packet, replay, diff, and
  rollback primitives into one five-minute user path only after the proof gate
  passes.
- Defer WaveMind Connect and Studio Learning Inbox until design-partner usage
  validates cross-client and review demand.
- Larger service-mode benchmark profiles for persisted FAISS, Qdrant, and
  further-tuned pgvector, with SLO and cost gates tracked for every checked-in
  production result.
- Keep the production readiness gate at `1.000` while repeating larger
  service-backed runs. Mem0, LangGraph, and a GraphRAG-style static graph
  baseline already have checked-in local adapter results; a live Zep service
  adapter run remains external evidence to add when `ZEP_API_URL` or
  `ZEP_API_KEY` is configured.
- Use the checked-in `benchmarks/production_streaming_load_50m_plan.json`
  preflight to run the next 50M target-recall profile, then add the resulting
  `production_streaming_load_ivfpq_50m_results.json` artifact. Use the same
  runner for Qdrant/pgvector 10M service-backed profiles so large-N profiles do
  not hold the full vector corpus or exact-neighbor matrix in RAM. The
  pgvector 10M service-backed profile now has a checked preflight contract;
  its runner now supports bounded `COPY` ingest, `halfvec` storage, exact remote
  row-count validation, HNSW/IVFFlat index checks, explicit `pg_prewarm` evidence,
  and constant-time complete resume.
  The next step is producing `production_streaming_load_pgvector_10m_results.json`
  from a real sized PostgreSQL service.
- Harden the new Postgres source-of-truth backend with migration tooling,
  service-mode benchmarks, and operational docs.
- LoCoMo answer-quality evaluation with a pinned local reader; LongMemEval-V2
  Small is now complete and should be extended with a stronger reader rather
  than replaced by another smoke.
- Service-mode Qdrant streaming now has a real smoke, a real two-node sharded
  smoke, a tuned 1M passing run, and single-service plus sharded 10M preflight
  contracts; the next step is producing
  `production_streaming_load_qdrant_10m_results.json` on sized Qdrant storage
  and `production_streaming_load_qdrant_sharded_10m_results.json` on multiple
  Qdrant service nodes.
- Service-mode Qdrant latency baseline beyond the checked-in 50000-vector
  profile.
- Better README examples for non-agent use cases.
- Harden integration adapters for LangGraph, LlamaIndex, CrewAI, and AutoGen.

### Medium Term: 3 To 6 Months

- Graph memory v2 with incremental edge updates.
- Background worker for decay, consolidation, graph updates, and scheduled
  backups.
- Harden the Knative/KEDA serverless path by replacing the checked-in loopback
  telemetry with real-cluster p95/p99/cold-start/error-rate/scale-out
  telemetry, then add managed-control-plane docs.
- Observability: richer Prometheus metrics, trace dashboards, and durable
  latency histograms beyond the current process-local API latency gauges.
- Multi-encoder support: local sentence-transformers, OpenAI-compatible APIs,
  and application-provided embeddings.
- Multimodal encoders: pinned SentenceTransformers, CLIP, CLAP, and OpenShape
  PointBERT backends now cover real local text/image/audio/video/3D retrieval.
  The 1000-asset/200-query suite, three-run exact-SHA evidence, persistence,
  leakage, encoding-budget, retrieval-p99, and MinIO lifecycle gates are
  admitted. Next are additional independently maintained public datasets,
  remote object-store SLOs, quantized/GPU profiles, and broader cross-domain
  validation without relaxing the current gates.
- Community benchmark dashboard generated from checked-in result JSON, backed by
  the weekly freshness/audit gate.
- Strict production-evidence dashboard/report that stays separate from the core
  readiness score and lists the exact remote or large-scale run needed for each
  blocked claim.

### Longer Term

- Horizontal namespace sharding.
- Clustered deployment mode.
- Enterprise auth, RBAC, audit log, and encryption.
- Hosted managed service.
- Broaden the admitted multimodal evidence beyond the pinned local suite:
  independently maintained datasets, remote object-store SLOs, GPU/quantized
  profiles, and cross-domain drift monitoring.
- Production-grade graph/field memory with measurable excitation,
  inhibition, decay, and consolidation behavior.

## Non-Goals For Now

- Do not position WaveMind as a full replacement for Pinecone, Weaviate,
  Qdrant, Milvus, or Chroma on static large-scale RAG.
- Do not claim that WaveMind is "better than everyone" from a composite score,
  a controlled synthetic suite, or a win in only one dimension. State the
  scenario, baseline, quality, context, safety, latency, and statistical result.
- Do not tune against the frozen LongMemEval-V2 419-question split or weaken a
  failed gate. The next held-out set must be versioned and untouched before its
  first full run.
- Do not claim leaderboard results without official datasets, reproducible
  commands, and checked-in result artifacts.
- Do not hide latency limits. Dynamic memory must earn its cost by improving
  recall quality, stale suppression, correction handling, or context size.
