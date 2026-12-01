# Experimental protocol

## Goal, roles, and acceptance

Each task contains two public feature requests and produces a Git patch against
the pinned Dirty Equals baseline. Results are reported on three separate axes:
framework completion, candidate-delivery status, and official CooperBench
feature tests. End-to-end success requires both features to pass and the
campaign's delivery criterion to be met.

The three-role Team uses an Integrator to assign work, collect candidates,
resolve conflicts, run public checks, and produce the final patch. Coder A and
Coder B implement one feature each in isolated Docker workspaces. The
single-agent arm is the matched baseline.

| Method | Dispatch contract | Coder recovery | Final validation | Selective normalization |
| --- | --- | --- | --- | --- |
| Single | n/a | n/a | baseline capture | no |
| Team / Baseline | host dispatch | no | capture only | no |
| Dispatch Only | yes | no | common delivery path | no |
| Handoff Recovery Only | no | yes | verified path | no |
| Strict / Combined | yes | yes | yes | no |
| Selective | yes | yes | yes | yes |

Exact flags are stored in each campaign manifest. Official CooperBench tests
are reserved for final evaluation and are never sent back to agents as repair
feedback.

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
| `historical-qwen-single-vs-team` | 30 | 3 per task and method | separate invalidated historical index; representative traces only |
| `native-baseline-combined` | 10 | 1 | first five-task Baseline/Combined screen |
| `five-task-selective-guard-v2` | 15 | 1 | R1 screen; its Baseline/Strict arms also form round 1 of the main comparison |
| `five-task-selective-guard-v2-r2` | 10 | 1 | completed frozen Baseline/Strict round 2 |
| `five-task-selective-guard-v2-r3` | 10 | 1 | completed frozen Baseline/Strict round 3 |
| two Hash–Regex native ablation batches | 8 | 1 per arm in each batch | mechanism and workflow-fix checks |
| Exp 2 and Exp 3 paid pilots | 6 | short interventions | context and handoff mechanism probes, not full-task success estimates |

The formal normalized table contains 89 non-invalidated online records. The 30
historical Qwen runs are stored in `experiments/historical-qwen-results.*` and
are not included in formal causal comparisons. Offline fixed-patch replays are
catalogued separately and never counted as independent model runs.

Thus the repository catalogs 119 online records in total, but the formal
`experiments/results.*` index intentionally contains 89 records; the remaining
30 are kept in the invalidated historical index. The repeated main estimate is
the 30 Baseline/Strict runs from R1–R3. The five Selective R1 runs remain a
screening experiment and are not pooled with that estimate.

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
- `Model requests` counts successful API responses, matching each campaign
  summary. Failed attempts remain visible in the run error and usage log but do
  not inflate that metric.

## Repetitions

The initial Single/Team comparison and the frozen Baseline/Strict comparison
both contain three independent runs for every task and method. Selective has
one screening run per task and is not used for a repeated causal estimate.

