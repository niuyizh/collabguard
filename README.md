# CollabGuard

An experimental study of multi-agent coding collaboration, reliability, and
delivery validation using OpenCollab and CooperBench.

## Overview

CollabGuard studies a small but concrete failure mode in collaborative coding:
two agents can each produce useful local work while the team still loses
functionality during dispatch, handoff, or integration. The project uses five
two-feature CooperBench tasks, a single-agent baseline, a three-role Team, and
deterministic guards around task dispatch and candidate delivery.

The repository contains the code used by the experiments, run-level results,
complete public trajectories for the included campaigns, failed candidates,
offline replays, regression tests, and two upstream issue reproductions. Online
rollouts are not required for the default test suite.

## Research Questions

1. How does a three-role coding Team compare with a single agent under matched
   tasks, model settings, and budget?
2. Which failures originate in local implementation, communication, candidate
   delivery, or final integration?
3. Can deterministic contract checks catch objective dispatch and delivery
   errors before they propagate?
4. What do these checks cost, and when do they reject a patch that is still
   functionally correct?

## Multi-Agent Architecture

```mermaid
flowchart LR
    T[Two-feature CooperBench task] --> I[Integrator]
    I -->|structured assignment| D[Dispatch validation]
    D -->|accepted contract| A[Coder A\nDocker workspace]
    D -->|accepted contract| B[Coder B\nDocker workspace]
    A -->|candidate patch + evidence| H[Handoff validation and recovery]
    B -->|candidate patch + evidence| H
    H -->|verified or labeled candidate| I
    I --> M[Merge and integration checks]
    M --> V[Optional final delivery validation]
    V -->|failure evidence| I
    V -->|frozen accepted patch| E[CooperBench evaluator]
```

The official CooperBench tests are used only for evaluation. They are not shown
to agents as repair feedback.

## Experimental Setup

The main task set is Dirty Equals task 43 at commit
`593bcccf738ab8b724d7cb860881d74344171f5f`. The five feature pairs are IP–URL,
Phone–Card, Hash–Regex, IP–Color, and URL–Card. CooperBench is pinned at
`63b9d44d9f39a02fccf5bf0052db48a917a011fd`.

The first matched DeepSeek campaign contains 5 tasks × 2 methods × 3 independent
runs. A later screening campaign contains Baseline, Strict, and Selective once
per task with a 1.2M team-token budget, 480k for the Integrator, 360k per Coder,
36 steps per role, and 2,048 output tokens per request. Both campaigns use
`deepseek-flash` with thinking disabled. Exact per-run settings are stored with
each result.

See [the experiment protocol](docs/experimental-protocol.md) and
[environment record](docs/environment.md). The source audit and exact entry
points are in [docs/source-audit.md](docs/source-audit.md).

## Main Results

Matched initial campaign (15 runs per method):

| Method | Both features | Feature items | Valid delivery | End-to-end | Tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Single | 3/15 | 12/30 | 12/15 | 3/15 | 8,566,316 |
| Team | 3/15 | 11/30 | 9/15 | 2/15 | 19,172,003 |

New-budget screening campaign (5 runs per method):

| Method | Both features | Feature items | Accepted delivery | Official + accepted | Tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline | 1/5 | 4/10 | 0/5 | 0/5 | 4,609,039 |
| Strict | 2/5 | 7/10 | 2/5 | 1/5 | 4,444,179 |
| Selective | 0/5 | 2/10 | 3/5 | 0/5 | 3,388,910 |

Strict performed best in this five-run screen. The result is not yet a stable
estimate: Baseline and Strict still need two additional independent rounds on
the same five tasks. The historical Qwen campaign is retained as failure
evidence but excluded from causal comparisons because a workspace-boundary
audit found cross-run access.

Run-level data are in [experiments/results.csv](experiments/results.csv), with a
JSON equivalent and links to every archived result and trajectory. Offline
replays are reported separately in [docs/results.md](docs/results.md).

## Identified Issues

- OpenCollab Team startup can produce several leading `system` messages. A
  strict Qwen3.5/vLLM chat template rejected the second message before model
  generation. The provider-boundary prototype folds only contiguous leading
  plain-text system fragments while keeping the internal context plan intact.
- SDK Team `submit` ends or yields a turn; it is not a final artifact acceptance
  protocol. Applications that need project-specific checks must currently wire
  validation, frozen artifact identity, failure feedback, and retry state
  themselves.

Independent reproductions are available under
[reproductions/qwen_vllm_system_messages](reproductions/qwen_vllm_system_messages)
and [reproductions/team_final_delivery](reproductions/team_final_delivery).

## Implemented Improvements

- `StagedDispatch`: validates declared ownership, scope, and dependency state
  before a formal assignment reaches a Coder inbox.
- `HandoffAdmission` and recovery: binds a verdict to the patch, baseline,
  contract, validator, and environment; preserves rejected and budget-exhausted
  candidates; and can remove unauthorized edits to protected existing tests
  without changing feature code.
- `VerifiedSubmit`: runs configurable public checks on a frozen final candidate,
  returns reproducible failure evidence, and accepts only the revalidated patch.
- Selective Guard V2: experiments with normalization and warning-based forwarding.
  It reduced consumption in the screen but did not retain functional accuracy.

Code locations and before/after evidence are listed in
[docs/improvements.md](docs/improvements.md).

## Quick Start

The experiment code is designed to live inside a pinned OpenCollab checkout:

```bash
git clone https://github.com/RISE-X-Lab/OpenCollab.git
cd OpenCollab
git checkout ba76e26005feb852916ce95cd7c4ade77b5dbdf1
git clone <COLLABGUARD_REPOSITORY_URL> projects/qwen_cooperbench_lab
uv sync --locked --extra dev
```

Run the zero-API regression suite from the OpenCollab root:

```bash
uv run --offline --no-sync pytest -q projects/qwen_cooperbench_lab/tests
```

For a standalone checkout rather than the nested layout above, provide the two
source roots explicitly:

```bash
export OPENCOLLAB_ROOT=/path/to/OpenCollab
export COOPERBENCH_ROOT=/path/to/CooperBench
PYTHONPATH="$OPENCOLLAB_ROOT:$PWD:$PWD/scripts" \
  "$OPENCOLLAB_ROOT/.venv/bin/python" -m pytest -q -o asyncio_mode=auto tests
```

Docker integration tests additionally use `OPENCOLLAB_DOCKER_TEST_IMAGE` and a
disposable prepared target checkout under `COLLABGUARD_WORKSPACE_ROOT`.

Rebuild the public run index:

```bash
uv run --offline --no-sync python \
  projects/qwen_cooperbench_lab/scripts/build_results_index.py
```

Online campaign commands are documented but are never part of the default
reproduction path. They require an explicit API configuration and a separate
decision to spend budget.

## Reproducibility

- Each included online run retains its `result.json`, candidate patches, API
  usage ledger, evaluation output, and trajectory when present.
- Machine-specific paths in the public copy are replaced with placeholders.
  Source and public SHA-256 values are recorded in
  [docs/public-redaction-manifest.json](docs/public-redaction-manifest.json).
- Mock tests, offline replays, and online rollouts are labeled separately and
  are never pooled into one success rate.
- Frozen inputs, image IDs, repository commits, and evaluator outputs remain in
  the result archives.
- Executed zero-API checks and their outcomes are recorded in
  [docs/validation.md](docs/validation.md).

## Repository Structure

```text
configs/          Team and provider configuration examples
docs/             Design, protocol, results, failures, and audit records
experiments/      Task definitions and normalized run-level tables
figures/          Figures generated from archived results
patches/          Upstream prototype and project overlay diffs
reproductions/    Standalone OpenCollab issue reproductions
results/online/   Independent model runs and short online interventions
results/offline/  Fixed-patch replays and deterministic audits
scripts/          Runners, guards, replay tools, and analysis scripts
tests/            Mock, unit, scheduler, and Docker integration tests
```

## Acknowledgements

This project builds on [OpenCollab](https://github.com/RISE-X-Lab/OpenCollab)
and [CooperBench](https://github.com/cooperbench/CooperBench). Dirty Equals is
the target repository used by the selected CooperBench task. Their code and
data retain their original licenses; see [THIRD_PARTY.md](THIRD_PARTY.md).

