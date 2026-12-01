# CollabGuard

**Runtime Guardrails for Reliable Multi-Agent Coding**

[![OpenCollab](https://img.shields.io/badge/Built%20on-OpenCollab-blue)](https://github.com/RISE-X-Lab/OpenCollab)
[![CooperBench](https://img.shields.io/badge/Benchmark-CooperBench-orange)](https://github.com/cooperbench/CooperBench)
![Evaluation](https://img.shields.io/badge/Evaluation-30%20Runs-blue)
[![License](https://img.shields.io/badge/License-MulanPSL--2.0-green.svg)](LICENSE)

CollabGuard introduces deterministic runtime guardrails for multi-agent coding, covering task dispatch, intermediate handoff, and final delivery — without additional LLM judges or model training.

| 2.67× | −7.7% | +13.3 pp |
| :---: | :---: | :---: |
| Accepted-delivery rate | Token consumption | Feature pass rate |
| 20.0% → 53.3% | 13.54M → 12.50M | 50.0% → 63.3% |

*Observed results from 30 controlled runs on five CooperBench tasks.*

## Motivation

More agents do not necessarily lead to better coding results. In our initial experiments, a three-role coding team achieved the same full-task pass rate as a single agent while consuming 2.24× as many tokens.

Execution traces revealed that useful local work can be lost through incorrect task assignments, invalid handoffs, and integration failures. CollabGuard addresses these runtime collaboration failures rather than modifying the underlying model.

## Architecture

<p align="center">
  <img src="figures/architecture.png" width="100%" alt="CollabGuard Architecture">
</p>
CollabGuard introduces three deterministic runtime guardrails at critical stages of multi-agent collaboration: task dispatch, candidate handoff, and final delivery.

## Core Features

- **Dispatch Guard:** validates task ownership, workspace scope, and dependency readiness before assignments reach Coders.
- **Handoff Recovery:** preserves intermediate candidates and removes unauthorized modifications to protected files without changing feature implementations.
- **Verified Final Delivery:** validates the exact final patch and returns actionable feedback when delivery requirements are not met.

All three mechanisms operate at the runtime level without additional LLM judges. Official CooperBench tests are reserved for evaluation and are never exposed to agents as repair feedback.

## Results

We evaluate CollabGuard on five two-feature tasks from CooperBench using [Dirty Equals](https://github.com/samuelcolvin/dirty-equals) as the target repository.

Baseline and CollabGuard (Strict) use matched DeepSeek Flash model settings, isolated Docker workspaces, and a 1.2M team-token budget, with three independent repetitions per task and method.

| Metric | Baseline | CollabGuard | Change |
| --- | ---: | ---: | ---: |
| Full-task pass | 4/15 (26.7%) | **5/15 (33.3%)** | +6.7 pp |
| Feature pass | 15/30 (50.0%) | **19/30 (63.3%)** | +13.3 pp |
| Accepted delivery | 3/15 (20.0%) | **8/15 (53.3%)** | +33.3 pp |
| End-to-end success | 2/15 (13.3%) | **3/15 (20.0%)** | +6.7 pp |
| Total tokens | 13.54M | **12.50M** | −7.7% |
| Model requests | 1,091 | **1,012** | −7.2% |

![Baseline and CollabGuard results across three repetitions](figures/cooperbench-evidence/09-main-results-three-repetitions.png)

Across 15 Strict runs:

- Dispatch Guard triggered assignment revisions in 11 runs.
- Handoff Recovery cleaned unauthorized test modifications in 5 runs.
- Final-delivery feedback led to accepted revisions in 2 of 3 affected runs.

These are run counts, not event counts. The three intervention categories
overlap; final-delivery feedback comprised four feedback events in three runs,
and the 2/3 acceptance result is conditional on those affected runs.

The largest observed improvement is in accepted delivery. Functional correctness and delivery acceptance remain distinct: satisfying the public delivery contract does not guarantee passing hidden functional tests.

These preliminary results have not established statistical significance. Generalization to other tasks and models, as well as the individual contribution of each guard, requires further evaluation.

[Detailed Results](docs/results.md) · [Feature passes vs. tokens](figures/cooperbench-evidence/10-main-passes-vs-tokens.png) · [Guard interventions](figures/cooperbench-evidence/11-main-guard-interventions.png) · [Figure data](figures/cooperbench-evidence/) · [Experimental Protocol](docs/experimental-protocol.md) · [Failure Analysis](docs/failure-analysis.md)

## Quick Start

CollabGuard runs inside a pinned OpenCollab checkout.

```bash
git clone https://github.com/RISE-X-Lab/OpenCollab.git
cd OpenCollab
git checkout ba76e26005feb852916ce95cd7c4ade77b5dbdf1

git clone https://github.com/<USER>/collabguard.git \
    projects/qwen_cooperbench_lab

uv sync --locked --extra dev
```

Run regression tests without paid model API calls:

```bash
uv run --offline --no-sync pytest -q \
    projects/qwen_cooperbench_lab/tests
```

See the [environment specifications](docs/environment.md) for Docker and benchmark dependencies.

## Upstream Issues

During development, we identified two reliability limitations in OpenCollab.

| Issue | Description | Upstream Issue | Reproduction |
| --- | --- | --- | --- |
| Qwen/vLLM compatibility | Strict chat templates reject multiple leading system messages. | [#283](https://github.com/RISE-X-Lab/OpenCollab/issues/283) | [Evidence](reproductions/qwen_vllm_system_messages) |
| Team delivery validation | Framework completion does not guarantee artifact acceptance. | Pending | [Evidence](reproductions/team_final_delivery) |

Both reproductions include source-level analysis, regression tests, and proposed improvements. The proposed changes have not been merged upstream.

## Reproducibility

Experiment configurations, run-level results, candidate patches, and execution traces are available in the repository.

- [Experiment Data](experiments/results.csv)
- [Historical invalidated Qwen index](experiments/historical-qwen-results.csv)
- [Raw Results and Trajectories](results/)
- [Implementation Details](docs/improvements.md)
- [Validation Records](docs/validation.md)

Online experiments, offline replays, and deterministic tests are reported separately. Historical runs affected by workspace-boundary violations are excluded from causal comparisons.
Only representative redacted Qwen trajectories are published; the full historical
archive is retained locally.

## Acknowledgements

CollabGuard builds on [OpenCollab](https://github.com/RISE-X-Lab/OpenCollab) and is evaluated using [CooperBench](https://github.com/cooperbench/CooperBench) with [Dirty Equals](https://github.com/samuelcolvin/dirty-equals).

Feedback and contributions related to multi-agent coding reliability are welcome.

## License

CollabGuard's original code is licensed under the [Mulan Permissive Software License, Version 2 (MulanPSL-2.0)](LICENSE).

Third-party code and benchmark data remain subject to their respective licenses. See [THIRD_PARTY.md](THIRD_PARTY.md) for details.
