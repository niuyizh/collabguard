# Result archive

`online/` contains independent model executions and short paid interventions.
`offline/` contains deterministic audits, Mock integration checks, and fixed
candidate replays with zero model calls.

The complete classification is in
[`experiments/inventory.csv`](../experiments/inventory.csv). Run-level online
records are normalized in [`experiments/results.csv`](../experiments/results.csv).

The formal index contains 89 non-invalidated online runs. The 30 historical
Qwen runs are kept in a separate
[`historical-qwen-results.csv`](../experiments/historical-qwen-results.csv)
because a workspace-boundary audit found cross-run access. They are qualitative
history, not formal comparison data. Only three representative redacted traces
are published under `historical/qwen-representative-trajectories/`; the complete
historical archive remains local.

Public copies replace machine-specific paths with placeholders. The source and
public hashes for changed files are recorded in
[`docs/public-redaction-manifest.json`](../docs/public-redaction-manifest.json).
No trajectory event, patch, evaluator result, or token count is removed by that
path redaction.

## Publication policy

Included material consists of frozen task/configuration files, project source
and regression tests, completed formal campaigns, short labeled interventions,
deterministic offline replays, required trajectories, candidate patches,
evaluator outputs, and sanitized Issue evidence.

Kept local are credentials and real `.env` files, mutable workspaces, caches,
Docker layers, model weights, duplicate bundles, transient lock/marker files,
console copies that duplicate structured records, and incomplete debug runs
that were never designated as experiments. Failed formal runs remain public;
failure is never a deletion criterion.

The source experiment archive is immutable. The public copy's path and
credential-shaped redactions are recorded in the redaction manifest with
source and public SHA-256 values.

