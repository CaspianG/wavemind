# Dataset admission and paired experience studies

`python -m wavemind.effect_study` has two independent, offline commands. `admit`
checks a custodian's proposed dataset; `analyze` reads an already scored trial log.
Neither command downloads data, opens a verifier, calls a model, grants permission,
or runs the [development pilot](effect-evaluation.md). Admission does not establish
an effect, and a complete trial log does not admit a dataset.

## Admit a dataset

Run this in the authorized custodian's environment, not in the development runner:

```sh
python -m wavemind.effect_study admit --dev dev.json --dev-sha256 DEV_PIN --final candidate.json --final-sha256 FINAL_PIN --withheld excluded-fingerprints.json --withheld-sha256 INVENTORY_PIN
```

The public API is `validate_dataset(dev, final, *, dev_sha256, final_sha256,
withheld=None, withheld_sha256=None)` in `wavemind.effect_study`. All supplied
objects require pins. Record pins independently (for example in a signed intake
manifest). The public `checksum(obj)` hashes the UTF-8 bytes of Python JSON with
sorted keys, compact separators, ASCII escaping and no nonfinite numbers.
Pretty-printing a file does not change this digest. Pins calculated from
untrusted submissions at check time do not authenticate them.

Each split file is exactly `{"split": "dev" or "final", "records": [...]}` with
a nonempty array. Each record has these fields:

| Fields | Contract |
|---|---|
| `task`, `task_sha256` | Task is exactly the flat object `{id, domain, prompt}`, all nonempty strings. Digest is `checksum(task)`. Only this object is the public task. No gold, scorer, metadata bag, nested object, or arbitrary extra field. |
| `origin` | `licensed_field`, `synthetic_development`, or `invented_fixture_not_final`. Only the first is eligible for final. |
| `organization`, `repository`, `process` | Stable, globally comparable group IDs (use the process **family**, not a ticket number). Supply the real groups in every domain; a domain label or a split-prefixed alias is not a group assignment. |
| `source_ref`, `source_time` | Unique record-level HTTPS locator or namespaced URN; source event timestamp with explicit UTC offset. The newest dev event must strictly precede the oldest final event. |
| `source_text`, `source_sha256` | Licensed source record or excerpt and SHA-256 of its **exact UTF-8 text**, no newline normalization. Not a path or a digest of a whole repository. |
| `rights_holder`, `license`, `license_ref` | Named rights holder, license/grant identifier and HTTPS locator or namespaced URN for that grant. Links are not followed. |
| `license_text`, `license_sha256`, `permitted_for_evaluation` | Supplied rights evidence and its exact UTF-8 SHA-256. Permission must be JSON `true`. An investigator must establish that the terms actually apply to the intended use. |

Admission requires **exactly 50 dev cases and 2,500 final cases per domain** in
`programming`, `analytics`, `support`, and `business_process`: 200 dev and
10,000 final in total, with no quota override. A partial or unbalanced dev
export fails with `dev_domain_quotas` even when all supplied records are disjoint:
the overlap checks cannot cover omitted cases. Both splits
reject duplicate task IDs, prompts, source locators, source text or source
digests. All these identities and **each** grouping axis must be disjoint across
splits. Text comparisons use Unicode NFKC, case folding, and collapsed
whitespace. Integrity hashes use the original text. The reporter emits counts,
pins and problem codes, not prompts or source/rights evidence.

A separate custodian can supply an **exclusion inventory**, not withheld
questions or answers. Its only key is a nonempty `records` array; each entry
contains `id_sha256`, `prompt_sha256` (SHA-256 of normalized UTF-8 text),
and `source_sha256` (original source bytes). Any matching axis in either split
blocks admission. No inventory means **unchecked**, not clean, and no
admission. Even a clean result means only "no match in the supplied inventory."
Protect this index: hashes of guessable text can still reveal membership.

`admit` with no arguments returns `unchecked`, `admitted: false`, and exit 1.
Exit 0 requires all structural checks; exit 1 is missing evidence or a failed
gate; exit 2 means invalid input, bad pin, or I/O error. Do not repair a failure
by relabeling synthetic data, reprioritizing cases after scoring, or opening
the withheld set. Hashes cannot establish license validity, source authenticity,
complete custody, independent examples, freedom from paraphrases, model
pretraining exposure, or absence of answer hints inside ordinary prose.

## Analyze raw trials

```sh
python -m wavemind.effect_study analyze --plan schedule.json --plan-sha256 PLAN_PIN --rows trials.jsonl --repeats 2000 --seed 17
```

The API is `analyze_trials(plan, rows, *, repeats=2000, seed=17, plan_sha256=None)`.
Freeze and independently timestamp the schedule, case mix, arm assignment and
scoring protocol **before** opening outcomes. The optional CLI/API plan pin
detects edits, not when the freeze happened. No private answer is an input.
Do not pass pilot rows: an unordered one-shot arm comparison cannot identify
a longitudinal effect or a transfer effect.

The plan is one JSON object with the following fields:

| Field | Contract |
|---|---|
| `mode`, `label` | `temporal` or `transfer`; label is `development`, `investigator_study` or `invented_fixture_not_final`. Never confers final status. |
| `model_sha256`, `protocol_sha256`, `empty_state_sha256` | One pinned reader (the **successor** for transfer), fixed configuration and canonical clean memory. Commit the scorer, decoding/seed, budgets, public context, tools, retry policy and isolation rules in the protocol. |
| `predecessor_model_sha256` | Transfer only: distinct predecessor, never scored as the control. Use separate plans for different successor directions. |
| `snapshots` | Object keyed by independent trajectory ID, each value an ordered array of `{state_sha256, episodes, created_at}`. Temporal: at least two checkpoints on the same ordinal grid; timestamps and episode counts strictly increase, content states never repeat. Zero episodes iff state is empty. Transfer: one nonempty inherited state per trajectory. |
| `tasks` | Array of `{cluster, checkpoint, task_id, task_sha256, kind}`. Checkpoint is zero-based. Commit the **identical non-memory input**, including task/world snapshot, excluding arm, checkpoint and task ID, in the input hash. Each trajectory/checkpoint needs a `fresh` probe. A `regression` probe may repeat later with the same ID/hash. Reusing an input as fresh, aliasing an input to a second ID, or sharing it across supposedly independent trajectories is rejected. |

One JSON object per trial line:

- `cluster, checkpoint, task_id, task_sha256, arm, model_sha256, protocol_sha256, state_sha256`
  must match exactly one scheduled cell. Extra/duplicate cells and mismatched
  digests are errors. File order does not determine event order.
- `evaluated_at` is an offset-bearing timestamp strictly after this snapshot's
  creation and before the next snapshot in this trajectory. Use the same clock
  for all arms; distinguish archive replay from elapsed operating time.
- `status, success, cost_usd`: `ok` takes a boolean independent score, including
  false; `error` counts as a failed execution, never a success. Costs for both
  remain in the report. An `unexecuted` row has null success, time and cost.
  Null USD means unknown; zero means measured zero. Optional `input_tokens`,
  `output_tokens`, `latency_ms` are retained, not used to select rows.
- Transfer rows also require `handoff_from_sha256`: the pinned predecessor for
  `inherited`, null for `fresh`. Both arms **run the same pinned successor**.

Temporal probes are read-only within a checkpoint. `growing` reads the current
state, `frozen` the trajectory's first state, and `reset` the empty state.
Collect past authorized, independently verified episodes between checkpoints;
do not ingest probe answers. For transfer, restore the pinned inherited state
or the empty state before each probe. A pinned digest checks consistency with
the log, not correct execution, authorization, ancestry, or actual blindness.

## Read the estimates

For each checkpoint, compute treatment minus control success on **paired
tasks**, then average within trajectory. The temporal primary is each
trajectory's **last fresh-task gap minus its first**; transfer is the same
successor's **inherited minus fresh** gap on new tasks. Average these quantities
with equal trajectory weight, not equal row weight. A negative number means
worse. Temporal also reports the descriptive mean within-trajectory linear
slope of the fresh-task gap per elapsed snapshot day. Neither endpoint change
nor slope implies monotonic learning.

- Checkpoints show fresh and regression probes separately, planned/paired
  denominators, wins/losses/ties, and the task-pair mean USD difference with
  metering coverage. Positive cost difference means more expensive. Arm totals
  include known costs of unsuccessful and unpaired executions.
- Every supplied row remains in `rows`. Entirely absent cells are enumerated
  from the schedule. Missing/unexecuted are **not** imputed as failure, success,
  or free. Incomplete fresh pairing in a contrast leaves the primary estimate,
  interval and p-values null; `observed_mean_change` describes available endpoint
  pairs only. A single fully observed cluster permits a point estimate only.
- Intervals use the existing paired cluster bootstrap on whole trajectories;
  nominal confidence is 97.5% for each of the two temporal controls (Bonferroni)
  and 95% for the single transfer control. Percentile intervals are approximate,
  especially with few independent trajectories. Two-sided exact sign tests
  assess **direction** across independent non-tied cluster changes, not their
  mean magnitude. Holm adjusts within the plan's prespecified control family;
  an unavailable contrast does not reduce that family. No adjustment across
  separately selected plans, successors, domains or exploratory slopes is implied.

Exit 0 means the scheduled rows were observed (including execution failures),
not scientific acceptance or adequate power. Exit 1 still prints an incomplete
report; exit 2 rejects malformed or incomparable inputs. The small executable
examples in `tests/test_effect_study.py` are explicitly invented, not final.
There is no licensed corpus, real transfer result, or temporal effect estimate
distributed with this module.

## Run the scripted Brain probe

From the source checkout:

```sh
python -m examples.verified_learning_curve --seed 1977 --cases-per-scope 2
```

This is a separate **mechanism simulation**, not another reader-model run or
input to the statistical CLI above. Stdout is JSON on either decision: it
includes the reader source hash, training verdicts, paired inputs, retrieved
steps, answers, scores, failed gates and the old-reference check. Exit 0 is
mechanism go; exit 1 is no-go. The scratch Brain stores are removed. A change
to the underlying Brain implementation may change the result for the same seed.

Each checkpoint uses the same fixed instruction interpreter and the same fresh
orders for all three arms. It gets only operands and retrieved procedure text,
never the governing rule, arm name, or expected answer. Orders use diagnostic
nonmultiples so old and replacement operations disagree. An independent bin
simulator checks the action receipt and exercises the reported operation on
edge cases through Brain's configured-verifier API. Only training outcomes are
recorded; probe answers never become experience. Frozen keeps the identical
pre-period anchor workflow; reset restores a clean database each checkpoint.
Both receive the same authority correction as growing. A second tenant with the
same workflow and a new workflow in the trained tenant are untrained controls.

**First run (before the fixture correction): no-go.** Across seven event
checkpoints there were 56 distinct probe orders and 168 arm observations.
Three wrong histories alone produced no usable target procedure. Growing
solved 0/2 fresh target orders after one valid old-rule example, then 2/2
after three. After supersession it solved 0/2 with three newly rejected
old-rule attempts, 0/2 after one valid replacement, and 2/2 after three.
Frozen and reset never solved the target. Neither untrained scope retrieved
a procedure. The shared anchor remained usable in growing and frozen, not reset.

The **saved target handoff reference still resumed** immediately after review
of the proposed supersession and outbox drain, before the rejected old-rule retries.
Fresh retrieval later withheld the old procedure. These are distinct checks:
later abstention does not establish immediate revocation. The strict integration
test reported this failed revocation gate even though all fresh-task checks passed.
No subsequent action using that reference was attempted. This observation is
not a root-cause diagnosis, a calendar-time learning curve, field evidence,
or a measurement of language-model performance.

**Diagnosis.** A trace of the original fixture showed the same procedure ID,
anchor outcome and `Reported steps: round_down` on resume. A fresh packet also
showed `dispatch-standard-1` at that instant. Revision 2 had review decision
`approved`, record status `proposed`, and reason `needs_effective_time`: the
fixture had supplied neither an effective start nor an event time. The old
reference did not follow a replacement or return a stale cached procedure;
revision 1 was still the live governing claim. The first run's later abstentions
therefore cannot be attributed to supersession.

**Post-fix retest (same seed and 168 arm observations): go.** All three stores
received the same explicit cutover instant. The probe now checks that revision
2 is active **and visible to the reader** before any replacement training.
The old reference returned `not_found` immediately. Growing solved 0/2 fresh
target cases with zero and one valid replacement, then 2/2 with three; the
untrained controls still retrieved nothing. A separate two-connection test
confirmed that a pre-cutover resumed packet was stale for beginning an action,
and that after reopening only the new `round_up` reference, with a different
procedure ID and anchor, could resume. The fix is to the simulation setup,
not Brain's effective-time or authorization rules.
