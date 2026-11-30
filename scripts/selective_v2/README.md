# Selective Guard V2 — review overlay (2026-11-29)

## Status

This is a separate review overlay of the six user-provided files. Original `scripts/*.py` and all historical experiment directories remain untouched. This bundle replaces ONLY the earlier `scripts/selective_v2/` review overlay. The submit-path implementation is now present. **Paid V2 execution remains blocked until local OpenCollab + Docker integration tests pass.** No provider calls were made.

All Python files compile; 22 offline standard-library tests pass (14 earlier rule/adapter tests plus 8 tests of the actual overlay VerifiedSubmit with a stub SDK SubmitTool). The actual scheduler turn ending, Docker transfer, real pytest container behavior and original local regression suite have not been verified here.

## Changes

- `selective_guard.py`: deterministic normalization of coarse file claims to host-owned required symbols in **staged host-authoritative dispatch only**. The actual task brief is supplied by the host, the model note is audit-only. This is not natural language semantic validation. Never rewrite explicit peer-symbol claims, stale revision, wrong recipient/scope, or dependency declarations. Optional focused-test evidence can lead to a WARN, which remains an abstention, not a pass. Infrastructure/snapshot issues and demonstrated violations are not soft warnings.
- `dispatch_contract_validation.py`: optional normalization before the original validator. Stage effective writes, preserve raw proposal in the outer StagedDispatch audit, log normalizations and policy action. Publish uses the existing validator again on normalized writes.
- `staged_dispatch.py`: expose copy-ready required symbol claims; opt-in wiring only. Preserve batch seal, inbox release, locking, transport protections and abort handling.
- `verified_handoff_guard.py`: when V2 is on, use Git-added conventional test paths plus registered present tests; retain mandatory existing public tests and protected path checks. Run public tests and then AST-related pytest node IDs separately at coder handoff. Require an observed positive passed count for focused evidence; AST relevance is a heuristic, not proof of coverage. Do not use hidden test assets. Final check still runs entire public test suite plus frozen review; absence of frozen review is abstention. Missing arbitrary feature filenames no longer blocks by itself. Extra host-side pytest time is a possible trade-off; measure it.
- `handoff_admission.py`: preserve separate verdict and action, add `PreparedHandoff.forwardable` only for verified or soft WARN + evaluation-eligible candidates. Add V2 mode and policy source to cache identity. Preserve raw patches, deterministic cleanup/revalidation, digest and historical candidate paths. Do not treat WARN as verified.
- `run_docker_deepseek_team.py`: standalone overlay entrypoint, parent scripts on import path, opt-in `--selective-guard` requires Dispatch + Recovery and explicit new run directory. Explicit HANDOFF may forward soft WARN, retaining unverified label; automatic inventory retains existing degraded route. Add V2 metadata. A paid execution guard blocks selective runs pending local integration testing. Original runner remains untouched.

## Submit integration added (revision 2)

- `verified_team_delivery.py`: V2 Coder soft WARN can call the base SubmitTool to end its turn. `status=abstain` and `turn_outcome=submitted_unverified` are separate; the final artifact is not marked verified. Hard failures still return error evidence. A verified Coder retains `status=pass`. Final Integrator acceptance still calls the unchanged `verify_and_save()` and requires `final.verified`, never `forwardable`.
- The existing StagedTeam.settle_recovery automatically captures the ending Coder worktree, checks it and sends the inventory with SHA-checked transfer and unverified label for a warning. This pathway is preserved; it needs local end-to-end verification with the real scheduler and Docker. Explicit HANDOFF also uses the earlier forwardable gate.
- The old `max_submit_attempts=2` counts Coder attempts including rejections, not Integrator attempts. It is independent of native step/token quotas. The new opt-in `--native-submit-budget` disables that extra cap in **any native Verified Delivery arm**; it is NOT automatically enabled by V2. Default strict and baseline behavior is unchanged. Record both the configured cap and Coder submission events. For the proposed three-arm experiment, use this option in all three arms, or omit it in all three if retaining the existing caps. Do not give only V2 an extra submit allowance. Without the flag, baseline has no explicit cap and strict/selective retain two attempts, as in the old design.
- A WARN is never a verified pass. `forwardable` additionally requires `status=abstain` and evaluation eligibility. Raw artifacts and cache identity remain preserved. The source hash manifest now includes the sixth original file.

## Required local checks before paid execution

1. Run the 22 offline tests below and the original project's regression tests without changing original files.
2. From repository root use `uv run --offline --no-sync python projects/qwen_cooperbench_lab/scripts/selective_v2/run_docker_deepseek_team.py --help` to confirm actual imports and both opt-in CLI flags; dry-run without `--execute` to confirm native caps and contract path. No LLM requests are expected in these checks; the dry-run probes the configured local Docker image.
3. Add a real mocked-provider + Docker regression using the project's existing test harness: Coder soft WARN ends its turn, scheduler collects and transfers candidate marked unverified with exact SHA, true failure returns feedback, final WARN cannot close, verified final succeeds, dispatch race remains fixed. Verify flag-off behavior and duplicate-import absence. Run original tests. Only then remove the paid execution guard in the overlay, after recording test results. Do not remove it to bypass these checks.

## Next campaign (not yet created)

New directory `results/docker-deepseek-v1/five-task-selective-guard-v2/`, do not reuse historical campaign manifests. Freeze both overlay and shared dependencies, task/contract/config, Docker image, benchmark and baseline commits. Reuse only the official task definitions and public contracts from the existing five-task campaign. No hidden tests in policy. Three arms, equal native budget: team 1,200,000 tokens; Integrator 480,000; each Coder 360,000; 36 steps/role; output 2048, identical model, temperature, top_p, retries, timeout and grader. Use the overlay runner for all three arms after verifying flag-off equivalence, with --native-submit-budget in all three to remove the independent Coder cap, and --selective-guard only for Selective V2. The original runner remains available for historical reproduction. This change to the experimental setup must be documented; it tests equal native budgets rather than replicating the old cap. Use distinct run dirs; no selective reruns. Preserve both raw final and delivered patch identities, report common raw-final official metric as a diagnostic alongside the existing delivery/evaluation-candidate metric, since recovery may select a different artifact. 5 tasks x 3 arms = 15 runs, one each for screening only. Do not infer a stable causal gain from these runs alone. Report dispatch normalization vs genuine rejection, warning vs violation, handoff outcomes, budget stops, per-stage model calls and tokens, host validation latency and end-to-end metrics. Check all new launch/analyze code and run manifests before any paid execution.

## Local test command

From the OpenCollab repo root:

```bash
cd projects/qwen_cooperbench_lab/scripts/selective_v2
python3 -m unittest -v test_selective_guard test_submit_policy
```

This test uses only standard library and mocks; does not start Docker or the provider. The original scripts and experiment folders remain intact. The original six SHA-256 values are recorded in `original_sha256.json` for comparison. Delete this overlay only if desired; it is an independent directory, not an in-place upgrade.
