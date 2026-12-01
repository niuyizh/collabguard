# Results

## Initial matched Single vs Team campaign

The initial DeepSeek campaign contains 15 independent runs per method.

| Method | Both-feature pass | Feature-item pass | Valid delivery | End-to-end success | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Single | 3/15 | 12/30 | 12/15 | 3/15 | 8,566,316 |
| Team | 3/15 | 11/30 | 9/15 | 2/15 | 19,172,003 |

The Team did not improve the primary outcome and used 2.24× as many tokens.
Three Team runs passed both official features, but one was not a valid delivery.

## Baseline and Strict: three frozen rounds

| Method | Both-feature pass | Feature-item pass | Accepted delivery | Both + accepted | Requests | Tokens | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 4/15 | 15/30 | 3/15 | 2/15 | 1,091 | 13,535,895 | 3,610.566 |
| Strict | 5/15 | 19/30 | 8/15 | 3/15 | 1,012 | 12,499,695 | 3,598.051 |

Strict improved accepted delivery by 5 runs and feature-item passes by 4 while
using 1,036,200 fewer tokens. Full-task success improved by one run. With only
15 samples per method and mixed per-round outcomes, this supports a delivery-
reliability result, not a statistically established general accuracy gain.

`Accepted delivery` is normalized identically for both arms from the archived
campaign field `verified_delivery.final_capture_matches_verification`: the
scored final capture must match the frozen artifact reviewed by the host.
Strict can receive online public-check feedback before this becomes true;
Baseline does not receive the Strict Guard path, but can still finish with a
matching frozen capture. The metric therefore does not infer acceptance from
framework completion, and missing evaluation or capture data is never counted
as success.

### Results by round

| Round | Method | Full-task pass | Feature pass | Accepted delivery | End-to-end | Requests | Tokens | Seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R1 | Baseline | 1/5 | 4/10 | 0/5 | 0/5 | 367 | 4,609,039 | 1,677.289 |
| R1 | Strict | 2/5 | 7/10 | 2/5 | 1/5 | 350 | 4,444,179 | 1,577.827 |
| R2 | Baseline | 2/5 | 5/10 | 2/5 | 1/5 | 366 | 4,466,749 | 972.951 |
| R2 | Strict | 2/5 | 7/10 | 3/5 | 2/5 | 338 | 4,112,792 | 1,007.150 |
| R3 | Baseline | 1/5 | 6/10 | 1/5 | 1/5 | 358 | 4,460,107 | 960.326 |
| R3 | Strict | 1/5 | 5/10 | 3/5 | 0/5 | 324 | 3,942,724 | 1,013.074 |

### Results by task across three rounds

| Task | Method | Full-task pass | Feature pass | Accepted delivery | End-to-end | Tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Hash–Regex | Baseline | 2/3 | 5/6 | 2/3 | 2/3 | 2,618,506 |
| Hash–Regex | Strict | 2/3 | 5/6 | 3/3 | 2/3 | 2,267,723 |
| IP–Color | Baseline | 0/3 | 1/6 | 0/3 | 0/3 | 2,871,445 |
| IP–Color | Strict | 1/3 | 4/6 | 0/3 | 0/3 | 2,888,254 |
| IP–URL | Baseline | 2/3 | 5/6 | 0/3 | 0/3 | 3,014,347 |
| IP–URL | Strict | 2/3 | 5/6 | 1/3 | 1/3 | 2,784,298 |
| Phone–Card | Baseline | 0/3 | 1/6 | 0/3 | 0/3 | 2,565,711 |
| Phone–Card | Strict | 0/3 | 2/6 | 3/3 | 0/3 | 2,293,320 |
| URL–Card | Baseline | 0/3 | 3/6 | 1/3 | 0/3 | 2,465,886 |
| URL–Card | Strict | 0/3 | 3/6 | 1/3 | 0/3 | 2,266,100 |

### Guard interventions in the 15 Strict runs

| Intervention | Run count | Event count | Counting rule |
| --- | ---: | ---: | --- |
| Dispatch assignment revised | 11/15 | 22 rejected initial proposals followed by 22 revised proposals | A run is counted once when its initial formal proposal pair is rejected and a revised pair is emitted. |
| Protected-test edit cleaned | 5/15 | 5 final recovery-inventory entries; some runs had additional intermediate cleaned candidates | A run is counted once if a recovered Coder delivery records a non-empty `removed_paths`. |
| Final-delivery feedback | 3/15 | 4 feedback messages | A run is counted once if `verified_delivery.attempts` contains a rejection/abstention feedback record. |
| Accepted after feedback | 2/3 affected runs | n/a | Conditional on the three feedback-affected runs, not on all 15 Strict runs. |

The source-level run list is stored in
[Figure 11 data](../figures/cooperbench-evidence/11-main-guard-interventions.json).
Intervention categories overlap and must not be added to estimate a unique number
of affected runs.

## Screening Experiment: first-round Selective comparison

| Method | Both-feature pass | Feature-item pass | Accepted delivery | Both + accepted | Requests | Tokens | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 1/5 | 4/10 | 0/5 | 0/5 | 367 | 4,609,039 | 1,677.289 |
| Strict | 2/5 | 7/10 | 2/5 | 1/5 | 350 | 4,444,179 | 1,577.827 |
| Selective | 0/5 | 2/10 | 3/5 | 0/5 | 303 | 3,388,910 | 1,370.928 |

Strict produced the strongest result in this one-round screen. Selective used fewer
requests and tokens but lost functional performance. One Baseline IP–URL run
ended with `APIConnectionError`; it remains in the table and is marked as an
infrastructure failure. Selective has only these five runs and is not pooled with
the three-round Baseline/Strict main comparison.

## Evidence-bearing Strict example

The Strict Hash–Regex Integrator submitted three frozen candidates:

| Step | Public status | Hash | Regex | Change since previous candidate |
| ---: | --- | ---: | ---: | --- |
| 261 | fail | collection error | collection error | initial candidate |
| 281 | abstain | 71/71 | 57/57 | changed the Regex docstring to a raw string |
| 293 | pass | 71/71 | 57/57 | added the required public focused test file |

The first repair interval used 88,313 Integrator tokens and restored both
official suites. The second used 56,743 tokens, satisfied the public delivery
contract, and did not change the official score. This is a paired fixed-trajectory
example, not an estimate of the average effect of final validation.

Within the five-run R1 screening batch, only Hash–Regex contains a complete sequence of a
failed final submission, visible feedback, resubmission, and acceptance.
IP–Color passed both official features but was not accepted; Phone–Card was
accepted but passed only one feature. The acceptance rule and official
correctness therefore measure different properties.

## Offline replays

- Oracle removal of unauthorized edits to existing protected tests restored
  test startup in six feature suites; four of those suites passed. Replacing the
  three affected historical Team artifacts raises the diagnostic batch from
  3/15 to 4/15 both-feature passes and from 11/30 to 15/30 feature-item passes.
- The production recovery implementation reproduced the Oracle-cleaned patches
  byte for byte in the three studied runs.
- Hash–Regex counterfactual groups separate bad cross-role export assumptions,
  temporary substitute code, Git conflicts, and a shared Regex docstring defect.

These results measure fixed artifacts. They do not show what a model would have
generated under a different online workflow.

## Data files

- [Run-level CSV](../experiments/results.csv)
- [Run-level JSON](../experiments/results.json)
- [Latest campaign summary](../results/online/five-task-selective-guard-v2/summary.json)
- [Round 2 summary](../results/online/five-task-selective-guard-v2-r2/summary.json)
- [Round 3 summary](../results/online/five-task-selective-guard-v2-r3/summary.json)
- [Initial campaign summary](../results/online/initial-single-vs-team/summary.json)
- [Strict final-delivery replay](../results/offline/strict-final-delivery-replay-v1/REPORT.zh-CN.md)
- [Three-round main results figure](../figures/cooperbench-evidence/09-main-results-three-repetitions.png)
- [Run-level feature/token figure and data](../figures/cooperbench-evidence/10-main-passes-vs-tokens.json)
- [Guard intervention figure and data](../figures/cooperbench-evidence/11-main-guard-interventions.json)

