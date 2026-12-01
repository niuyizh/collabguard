# Implemented improvements

## Dispatch Contract Validation

`scripts/dispatch_contract_validation.py` and
`scripts/selective_v2/staged_dispatch.py` validate structured formal assignments
before `Scheduler.send_message`. The checks use declared symbol ownership,
workspace scope, contract revision, and observable dependency readiness.
Uncertain semantic cases abstain. Rejected formal assignments do not enter the
Coder inbox; the Integrator receives objective evidence and can revise them.

The dispatch-release race found during the first online ablation was corrected
by holding Coder execution until validation, enqueue, and contract sealing are
complete. Cancellation and failure release the waiting state explicitly.

## Verified Handoff and Recovery

`scripts/selective_v2/handoff_admission.py` binds validation to the actual patch
SHA, baseline, contract, validator, and environment. It covers explicit handoff,
automatic inventory, temporary candidates, and final collection.

Original patches are always retained. If a candidate changes an existing test
that the public contract protects, recovery creates a cleaned candidate that
removes only the protected edit and then reruns validation. Legal new tests and
authorized files are preserved. Budget exhaustion downgrades the candidate to
unverified progress rather than discarding it.

The recovery implementation reproduced all three Oracle-cleaned patches byte
for byte. Six official suites became runnable and four passed.

## Final delivery validation

`scripts/selective_v2/verified_team_delivery.py` provides the project-level
`VerifiedSubmit` path. It runs application checks against a frozen Integrator
candidate. A pass accepts that exact artifact. Failure or abstention returns
public evidence to the Integrator while budget remains. Validation evidence can
be a list, mapping, or scalar; the feedback formatter no longer assumes one
shape.

Strict Hash–Regex provides one complete online repair chain: Step 261 failed
public collection and both official suites; after feedback, Step 281 passed
Hash 71/71 and Regex 57/57; Step 293 met the additional public delivery contract
with the same official score.

Across the completed three-round main comparison, Strict produced 19/30
official feature passes and 8/15 accepted deliveries, versus 15/30 and 3/15
for Baseline. The Guard logs show dispatch revision in 11/15 Strict runs,
protected-test cleanup in 5/15, and final-delivery feedback in 3/15. Two of the
three feedback-affected runs were later accepted. These mechanisms overlap,
and the aggregate comparison does not isolate the causal contribution of any
single Guard.

## Selective Guard V2

The V2 overlay adds deterministic normalization for coarse file claims and
allows narrowly defined warning candidates to move forward without labeling
them verified. It also removes the separate two-submit cap when the native
budget option is enabled. The five-run Selective screening experiment used fewer tokens and requests, but
its functional result was worse than both Baseline and Strict.

## Upstream compatibility prototype

`patches/qwen-provider-prototype.patch` changes only the OpenAI-compatible
provider request adaptation. It folds contiguous leading unnamed plain-text
system fragments and leaves the internal context plan unchanged. On the pinned
upstream mock reproduction, the unpatched Team request receives 400 and the
patched request receives 200. The patch passed six reproduction assertions plus
67 existing provider request tests.

## Boundaries

Dispatch and handoff guards are project-level extensions, not changes already
merged into OpenCollab. The Team Docker migration isolates this project's role
workspaces; it is not the upstream fix for the separate Duo `candidate_agent`
isolation issue.

