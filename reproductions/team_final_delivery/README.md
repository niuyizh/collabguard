# SDK Team final-delivery validation reproduction

This directory shows the boundary between a Team run finishing and its code
artifact passing application-defined acceptance checks.

## Minimal SDK behavior

Copy the test into a clean OpenCollab checkout and run it without an API key:

```bash
cp <COLLABGUARD>/reproductions/team_final_delivery/test_team_final_delivery_issue.py \
  tests/runtime/
uv sync --locked --extra dev
uv run --locked pytest -q -s tests/runtime/test_team_final_delivery_issue.py
```

Both the explicit `submit` case and natural model termination return a completed
Team result. The separate application compile check rejects the candidate. This
is expected under the current API: `submit` ends or yields a turn; it does not
mean that a code artifact has passed project acceptance.

## Project evidence

The Strict Hash–Regex run contains three frozen final candidates:

| Step | Public result | Official Hash | Official Regex |
| ---: | --- | ---: | ---: |
| 261 | fail | collection error | collection error |
| 281 | abstain | 71/71 | 57/57 |
| 293 | pass | 71/71 | 57/57 |

The exact source changes are in `diffs/`. The first feedback interval corrected
an invalid docstring escape and restored both official suites. The second added
the focused public test required by the application contract and did not change
the official score. The intervals used 88,313 and 56,743 Integrator tokens.

This is one complete online feedback-and-resubmission case out of five Strict
runs. It demonstrates the use of the missing extension point, not an average
accuracy gain. The accompanying snapshot heatmap shows other cases where public
acceptance and official functional correctness disagree.

## Files

- `ISSUE.md`: copy-ready Feature Request.
- `test_team_final_delivery_issue.py`: zero-API SDK behavior reproduction.
- `pairs.csv`, `feature-results.csv`, `runs.csv`: paired replay data.
- `summary.json`: source references and patch identities.
- `diffs/`: exact Step 261→281 and 281→293 changes.
- `team-hash-regex-score-change.*`: paired score figure.
- `strict-team-delivery-snapshots.*`: all Strict final-candidate snapshots.

