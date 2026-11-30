# Results

## Initial matched Single vs Team campaign

The initial DeepSeek campaign contains 15 independent runs per method.

| Method | Both-feature pass | Feature-item pass | Valid delivery | End-to-end success | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Single | 3/15 | 12/30 | 12/15 | 3/15 | 8,566,316 |
| Team | 3/15 | 11/30 | 9/15 | 2/15 | 19,172,003 |

The Team did not improve the primary outcome and used 2.24× as many tokens.
Three Team runs passed both official features, but one was not a valid delivery.

## Baseline, Strict, and Selective screening

| Method | Both-feature pass | Feature-item pass | Accepted delivery | Both + accepted | Requests | Tokens | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 1/5 | 4/10 | 0/5 | 0/5 | 367 | 4,609,039 | 1,677.289 |
| Strict | 2/5 | 7/10 | 2/5 | 1/5 | 350 | 4,444,179 | 1,577.827 |
| Selective | 0/5 | 2/10 | 3/5 | 0/5 | 303 | 3,388,910 | 1,370.928 |

Strict produced the strongest result in this screen. Selective used fewer
requests and tokens but lost functional performance. One Baseline IP–URL run
ended with `APIConnectionError`; it remains in the table and is marked as an
infrastructure failure.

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

Across the five Strict runs, only Hash–Regex contains a complete sequence of a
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
- [Initial campaign summary](../results/online/initial-single-vs-team/summary.json)
- [Strict final-delivery replay](../results/offline/strict-final-delivery-replay-v1/REPORT.zh-CN.md)

