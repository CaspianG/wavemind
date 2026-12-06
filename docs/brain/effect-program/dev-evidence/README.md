# First EP-1 development reader: no evidence of improvement

On 2026-12-06 one Qwen3 0.6B CPU reader attempted every cell in a 200-task,
three-arm synthetic development fixture. There were 50 tasks per domain, one
attempt per cell and no paid calls. The run took 25m25s. **Do not proceed to
the paid matrix on this result.** No new answers were requested to repair it.

| Memory input | Correct / valid outputs | Invalid JSON | Input / output tokens on valid responses |
|---|---:|---:|---:|
| No memory | 0 / 198 | 2 | 31,453 / 2,394 |
| FTS5 RAG, whole retrieved episode | 0 / 199 | 1 | 61,709 / 2,465 |
| WaveMind, procedure from that episode | 0 / 200 | 0 | 37,791 / 2,335 |

The reader returned the literal placeholder `record-id` 209 times; in
`dev-segment-offset-07`, WaveMind received `N` instead of `div:15`.
All 597 parseable answers were checked against the executable task verifier.
This is a floor effect; the zero interval in the **unchanged historical v1
report** is not evidence that the treatments are equivalent. Three ungraded
cells have unknown token use; no total-cost or savings comparison is admitted.
Elapsed reader timings are local, not industrial retrieval latencies.
The measurements do not identify which part of the task/reader interface
caused the floor. RAG versus WaveMind also does not isolate verification
from the effect of shortening the context.

**Next decision:** Before a new comparison, qualify the reader and task
interface on separate calibration cases, including exact-format copy,
independently solvable tasks with full oracle context, and impossible tasks.
If the interface cannot separate these controls, stop. Freeze a new plan
and data before testing a different model; keep this run unchanged.

## Verify without inference

In the repository root with Git history present (no GPU or model required):

```sh
python -m wavemind.effect_evidence docs/brain/effect-program/dev-evidence --plan-sha256 6d7dc90d64d6db46dda67e548591069d88d94cdb7c90abaef5c0e51376583bc7 --result-sha256 6555eac062843d626205a31f85b7a206b5301066a0bc1eb0aea2371e09ac1d9a --source-commit 4f32dc78db608e3556562deead38de029b46feb7 --contexts docs/brain/effect-program/dev-evidence/expected-contexts.json --contexts-sha256 4c6017b051ad0d0b7727457ab84faa95f4a9b7080d1d32168197301ae078116b
```

[Frozen source](https://github.com/CaspianG/wavemind/commit/4f32dc78db608e3556562deead38de029b46feb7),
[plan](plan.json), [all responses and errors](rows.jsonl),
[original aggregate](result.json), [reconstructed context digests](expected-contexts.json).
The result pin identifies the submitted bundle; it is not a third-party
signature. The context digest map was reconstructed afterwards from the frozen
Git archive without inference. It matches the recorded input digests, not an
independently witnessed model service. All data are synthetic and nonsecret.
