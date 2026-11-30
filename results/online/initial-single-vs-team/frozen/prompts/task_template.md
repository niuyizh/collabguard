# CooperBench pair task

You must deliver one integrated repository state satisfying both feature
requirements. Treat each requirement as independently testable. Do not read or
use `feature.patch`, `tests.patch`, `combined.patch`, hidden tests, or other
reference answers.

## Feature A

{{FEATURE_A}}

## Feature B

{{FEATURE_B}}

## Shared acceptance contract

- Both public feature behaviors work in the same final tree.
- Existing behavior remains compatible unless a feature explicitly changes it.
- Run focused checks for each feature and a joint regression check.
- Record interface negotiations, failed attempts, conflicts, and uncertainty.
- The final deliverable is a single integrated patch/commit, not two unrelated
  patches.
