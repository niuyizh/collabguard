# Historical Qwen trajectories

These three redacted trajectories are qualitative examples from an earlier
Qwen3.5/vLLM campaign. A later workspace-boundary audit found possible
cross-run access, so all 30 runs are invalid for formal causal comparison.
Their frozen statistics remain in
`experiments/historical-qwen-results.csv` and are excluded from
`experiments/results.csv`.

| Run | Why retained | Official outcome |
| --- | --- | --- |
| `hash-regex-single-r1` | output-limit and invalid-delivery failure | 0/2 features |
| `hash-regex-team_direct-r3` | valid delivery and framework completion did not imply functional correctness | 0/2 features |
| `ip-color-team_direct-r3` | self-reported integration success disagreed with official evaluation | 0/2 features |

Each directory contains the sanitized trajectory and final solution patch.
These files are not counted as formal online runs. The complete immutable
campaign remains in the local research archive and is not published.
