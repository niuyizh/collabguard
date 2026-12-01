# Selective Guard V2

This directory contains the project-level runtime overlay used by the Strict
and Selective CooperBench campaigns. It does not modify OpenCollab core and does
not add an LLM judge.

## Components

- `staged_dispatch.py` delays Coder release until formal assignments are
  validated, queued, and sealed. Rejected assignments never enter the inbox.
- `dispatch_contract_validation.py` checks structured ownership, write scope,
  contract revision, and observable dependency state. Uncertain semantic cases
  abstain.
- `handoff_admission.py` binds a verdict to the candidate patch, baseline,
  contract, validator, and environment. Raw candidates are always retained.
- `verified_handoff_guard.py` runs public import, scope, protected-file, and
  local-test checks. It can remove unauthorized edits to protected existing
  tests without changing feature source, then revalidate the cleaned patch.
- `verified_team_delivery.py` validates a frozen final candidate, returns
  reproducible failure evidence, and accepts only the revalidated artifact.
- `selective_guard.py` adds conservative normalization and a narrow WARN route.
  WARN is an abstention and never counts as verified acceptance.

## Boundaries

The guard uses only the public task contract, baseline Git tree, and public
tests. CooperBench evaluation tests are never exposed as repair feedback.
Validation detects or blocks a candidate; it does not synthesize feature code.
Infrastructure failures remain distinct from code failures. Disabling the
overlay preserves the baseline workflow.

## Tests

From a pinned OpenCollab checkout with this repository at
`projects/qwen_cooperbench_lab`:

```bash
uv run --offline --no-sync pytest -q \
  projects/qwen_cooperbench_lab/scripts/selective_v2/test_selective_guard.py \
  projects/qwen_cooperbench_lab/scripts/selective_v2/test_submit_policy.py
```

The project regression suite is:

```bash
uv run --offline --no-sync pytest -q projects/qwen_cooperbench_lab/tests
```

Campaign runners are `run_docker_deepseek_team.py` for one run and
`run_docker_deepseek_team_campaign.py` for a frozen campaign. Real model runs
require explicit provider configuration and are not part of the default tests.

## Evidence

The completed V2 campaigns are archived under
`results/online/five-task-selective-guard-v2*`. Their manifests freeze task,
model, budget, Docker image, and mechanism flags. Aggregate results and known
limits are reported in `docs/results.md`.
