# Experimental protocol

## Tasks

All five main tasks use Dirty Equals task 43 at base commit
`593bcccf738ab8b724d7cb860881d74344171f5f`:

| Task ID | Features | Public category |
| --- | --- | --- |
| `ip-url` | 1, 4 | address validation and shared exports |
| `phone-card` | 5, 6 | format boundaries and checksums |
| `hash-regex` | 7, 8 | matching semantics and error handling |
| `ip-color` | 1, 9 | multiple formats and numeric boundaries |
| `url-card` | 4, 6 | integration and negative inputs |

The frozen task list is [experiments/tasks.json](../experiments/tasks.json).

## Main online datasets

| Dataset | Runs | Repetitions | Role in analysis |
| --- | ---: | ---: | --- |
| `initial-single-vs-team` | 30 | 3 per task and method | matched Single vs Team comparison |
| `historical-qwen-single-vs-team` | 30 | 3 per task and method | retained failure evidence; excluded from causal claims after workspace-boundary audit |
| `native-baseline-combined` | 10 | 1 | first five-task Baseline/Combined screen |
| `five-task-selective-guard-v2` | 15 | 1 | Baseline/Strict/Selective screen under the new budget |
| two Hash–Regex native ablation batches | 8 | 1 per arm in each batch | mechanism and workflow-fix checks |
| Exp 2 and Exp 3 paid pilots | 6 | short interventions | context and handoff mechanism probes, not full-task success estimates |

The normalized table contains all 99 online records. Offline fixed-patch replays
are catalogued separately and never counted as independent model runs.

## Controlled settings

Within each reported comparison, task, baseline commit, Docker image, model
alias, sampling parameters, budget, prompts, and evaluator are frozen. The
initial campaign and new-budget campaign use different budgets and workflow
versions and are not pooled.

The new-budget campaign uses 1,200,000 team tokens, with 480,000 reserved for
the Integrator and 360,000 for each Coder; 36 steps per role; and 2,048 output
tokens per request. It uses OpenCollab's native budget accounting.

## Evaluation integrity

- Agents receive public task text and project checks, never hidden CooperBench
  feature-test failures.
- Every official feature suite is run independently against a clean baseline
  plus the frozen candidate patch.
- Test collection failure is distinct from a failing test.
- Framework completion, accepted delivery, and official correctness are
  separate fields.
- Failed, stopped, and infrastructure-error runs remain in the denominator.
- Fixed-patch replay is labeled counterfactual and does not become an
  independent model sample.

## Repetitions

The initial Single/Team comparison satisfies three independent runs for every
task and method. The main Strict claim does not: the five-task Baseline/Strict
screen currently has one run per task. Two additional frozen rounds are
prepared in the source archive but have no `result.json` and are not counted.

