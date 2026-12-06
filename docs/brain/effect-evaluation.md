# Does verified experience improve the next task?

Start with nonsecret development data, not a customer's database. The source
checkout exposes `wavemind eval` (also `python -m wavemind eval`). No command
here signs up for a service, installs a model or reads provider credentials.

[First run with all 200 development cases](effect-program/dev-evidence/README.md):
597 parseable responses, no task successes in any arm. The gate to a paid
comparison remains closed.

## Reproduce the local comparison

1. Use a local Ollama installation with `qwen3:0.6b` already installed.
   Run `wavemind eval preflight` and note the exact model digest. An installed
   rival library is **not** a working service or an executed baseline.
2. Obtain a bounded estimate; start with 8 cases (two per domain) to verify setup:

   ```sh
   wavemind eval estimate --profile dev --tasks 8 --model-digest DIGEST --write-plan dev.json
   ```

3. Check model, task count, maximum calls, CPU use and wall-time cap. Use the
   approval hash printed by that command. Output must be a new directory:

   ```sh
   wavemind eval run --plan dev.json --approve APPROVAL_SHA256 --out first-run
   ```

   Use `--tasks 200` for the whole development fixture (600 calls, one reader,
   three arms). Change `--port` on both preflight and estimate for a dedicated
   local Ollama instance. Matrix plans are never executable through this runner,
   even when explicitly approved. Approval binds the model digest, code and
   numeric limits; it is an operator confirmation, not an access credential.

4. Inspect the per-case answers and verifier decisions in `rows.jsonl`, not only
   the mean in `result.json`. Scores are paired by case and the uncertainty
   estimate resamples task families. Report errors and unexecuted cases. Three
   successive inference errors stop further requests. A negative result, an
   abstention, and an unavailable competitor are three different outcomes.

The local trial measures a fixed small reader using an executable **development
fixture**, not autonomous work at a company. Timing for preparing all contexts
is separate from reader latency. Don't use these reader percentiles as a search
SLO. The one-call answers are not general software patches or customer tickets.

Both retrieval arms select the same historical episode: RAG supplies its
full text; WaveMind supplies the retained procedure. This measures a difference
between those two presentations. It cannot establish that verification itself
was responsible. A mechanism study needs an additional control that supplies
the **identical procedure text** without the verification step. Arm rates weight
cases equally; in the paired intervals each observed workflow family has
equal weight, which may give a different contrast on a partial dev selection.

## What goes to an independent evaluator

The [study protocol](effect-program/protocol.md) separates collection, blind
scoring and analysis. The custodian can use `wavemind.effect_blind.blind` on
an ordered manifest of `case_id, model, arm, repeat, rubric_sha256,
observed_state_sha256` records. Supply the digest from an independently
frozen inventory using `wavemind.effect_eval.fingerprint`. This is the
observed inventory; check it against the registered schedule and preserve
all absent and failed cells before making comparisons.

Send **only the shuffled public packets** and the authorized rubric/state
objects to the scorer. Do not send the returned allocation key, filenames
identifying a system, raw model metadata or customer records. A digest does
not blind the contents of an object. The custodian must review those contents
and preserve a separate access-controlled key and a signed commitment to it.
After the reviewer freezes and signs the grades, call
`reconcile(inventory, inventory_pin, key, key_pin, grades, grades_pin)`.
It rejects exchanged observations, missing or additional grades and duplicate
assignments. Signatures, independent personnel and secure storage are
operational requirements, not implied by this in-memory join.

For [successor and longitudinal studies](effect-study.md), compare inherited
memory with a reset copy on the **same successor**. For [partner pilots](field-outcomes.md),
record hours, costs and interventions as well as success. Neither study can
be replaced by replaying the development fixture.

The [six-arm analyzer](effect-matrix.md) consumes a separate custodian-approved
schedule and graded ledger. It reports non-execution, errors and unknown costs
without treating unavailable competitors as losses.

## Estimate the larger study without running it

```sh
wavemind eval estimate --profile matrix --tasks 10000 --input-tokens 2000 --output-tokens 200
wavemind eval estimate --profile matrix --tasks 10000 --input-tokens 2000 --output-tokens 200 --rates rates.json
```

For six model families and six systems this example budgets **360,000 task
executions**, 720 million reader input tokens and 72 million reader output
tokens at one attempt. Repeats multiply these counts. They are planning
assumptions, not measurements. Hosted systems can also call models internally.
The estimator leaves total cost unknown unless all rates are supplied.

Rate-card shape (illustrative values, **not vendor prices or an authorization**):

```json
{
  "reader_usd_per_million": {
    "GPT":[1,5], "Claude":[1,5], "Gemini":[1,5], "DeepSeek":[1,5],
    "Qwen":[1,5], "Llama":[1,5]
  },
  "memory_usd_per_execution": {
    "none":0, "rag":0.001, "mem0":0.001, "hindsight":0.001, "zep":0.001, "wavemind":0.001
  },
  "infra_usd":80, "other_usd":20
}
```

This example totals **$1,480** ($1,080 reader, $300 memory, $100 other costs).
Replace reader rates with quotes for the exact snapshot and deployment; amortize
ingest, retrieval, asynchronous consolidation and licensing into the memory
rate. Include power, storage and compute once, not as both reader and hosting
fees. Include judging, training and retries in an explicit second scenario.
Benchmark spend authority and infrastructure budgets require separate approval.

## Industrial claims are a separate measurement

Freeze the UTC start minute, duration, total offered QPS and offered **read**
QPS before collection. For a 100 QPS workload of 80 reads and 20 writes/s:

```console
python -m wavemind.effect_slo buckets.jsonl --start-minute UNIX_UTC_MINUTE --days 30 --qps 100 --read-qps 80
```

In `wavemind.effect.load_window.v2`, both rates are required integers:
`0 < read_qps < qps`; write QPS is the remainder. Count only the two frozen
operation classes. Each JSON line has `minute` (UTC Unix minute), `attempted`,
`succeeded`, `read_attempted`, `read_ok`, `read_le_50ms`, `read_le_100ms`,
`resident_records`, and `tenancy_violations`. Write attempts and successes
are the corresponding totals minus reads. Latency bins are cumulative counts of
correct, successful reads. Denials, errors and timeouts on offered operations
remain in attempts, never in successes or latency bins. Omit a minute whose
instrumentation failed; never fill it with assumed successes. Old buckets
without attempted reads and impossible counter partitions are rejected.

A minute is **at load** only with at least 60 times each class's offered QPS
in attempts and at least 100 million resident records, regardless of outcomes.
Extra writes cannot replace missing reads or vice versa. A good minute also
requires a success in both classes and at least 99.99% aggregate request
success. A fully failed minute can be at load, but cannot be good.

The window is half open and continuous. All 43,200 (30d) or 129,600 (90d)
minutes must be observed at load for the numeric verdict. Missing or
underloaded minutes count against availability and withhold both latency
flags. At 99.99%, at most **4 or 12 whole minutes**, respectively, may be bad.
These are minute-bucket limits, not measurements of seconds of downtime.
The window must also have at least 99.99% request success, zero reported
tenant violations, and at least 95% of **all attempted reads** successfully
completed within 100 ms. The 50 ms threshold is reported separately. Neither
latency flag is a percentile computed only from surviving responses.

Use an independent generator and separate external uptime and tenant probes.
`numeric_targets_met` grades submitted counters; `external_admission` is always
false. It neither authenticates a cluster nor certifies production availability.
