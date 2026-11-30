# Result archive

`online/` contains independent model executions and short paid interventions.
`offline/` contains deterministic audits, Mock integration checks, and fixed
candidate replays with zero model calls.

The complete classification is in
[`experiments/inventory.csv`](../experiments/inventory.csv). Run-level online
records are normalized in [`experiments/results.csv`](../experiments/results.csv).

Public copies replace machine-specific paths with placeholders. The source and
public hashes for changed files are recorded in
[`docs/public-redaction-manifest.json`](../docs/public-redaction-manifest.json).
No trajectory event, patch, evaluator result, or token count is removed by that
path redaction.

