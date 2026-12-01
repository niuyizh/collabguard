# Suggested title

Add an optional validation hook for a Team's final code delivery

> Copy the fields below into OpenCollab's **Feature request** form. The headings
> follow `.github/ISSUE_TEMPLATE/feature_request.yml` in the order shown by GitHub.

## Problem

In the Python SDK, `submit` ends the current agent turn and can also be used while an agent waits for teammates. It does not mean that the Team's final code artifact has passed the application's acceptance checks.

An application can validate a patch after `team()` returns, but it can no longer return the failure to the same Integrator and let it revise the candidate in the current run. Applications that need this behavior currently have to build their own connection between artifact capture, validation, feedback, retries, and final delivery state.

A minimal Mock API example shows the distinction: both explicit `submit` and natural termination produce a completed Team result while a separate compile check rejects the resulting candidate.

https://github.com/<owner>/collabguard/tree/main/reproductions/team_final_delivery

We also observed one complete feedback-and-revision sequence in a five-run coding experiment:

| Integrator step | Application check | Official Hash | Official Regex |
| ---: | --- | ---: | ---: |
| 261 | fail | collection error | collection error |
| 281 | abstain | 71/71 | 57/57 |
| 293 | pass | 71/71 | 57/57 |

At Step 261, the application validator returned a public collection error to the Integrator. The next candidate fixed an invalid docstring escape, after which both official feature suites passed. The final candidate added the focused public test required by the application's delivery contract; the official scores did not change.

The two revision intervals used 88,313 and 56,743 Integrator tokens. These are observed tokens between submissions, not a measured overhead relative to a run without validation. This was the only complete before/after feedback sequence in the five-run R1 Strict screening batch. Other candidates show that application acceptance and functional correctness do not always agree, so the framework should not impose one fixed validation policy.

Frozen patches, diffs, and offline replay results are in the reproduction directory above.

## Proposed solution

Add an optional Python SDK hook for final Team delivery. The application would provide the validator.

When the Integrator explicitly attempts final delivery, OpenCollab would:

1. freeze the candidate artifact and assign it an identity;
2. call the application-provided validator;
3. accept that exact artifact when validation passes;
4. return reproducible failure evidence to the same Integrator when validation fails;
5. allow another attempt while the Team's normal budget remains; and
6. retain the last candidate as unverified progress if the run stops.

The result should distinguish pass, fail, and infrastructure/unknown states. Any candidate change should invalidate the earlier validation result.

This should be opt-in. Without a validator, current Team behavior should remain unchanged. Normal `submit` waiting, turn-ending, and teammate wake-up semantics should also remain unchanged. Final delivery should be a separate action or state, rather than a new meaning for every `submit` call.

## Alternatives considered

Post-run validation is simple and works when no repair is needed, but it cannot continue the same Integrator context after a failure.

A normal verification tool can show test output to the Integrator, but the application still has to bind that result to an immutable candidate and to the Team's final delivery state. A small public hook would provide that lifecycle while leaving the acceptance logic entirely application-defined.
