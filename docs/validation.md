# Validation record

Validation date: 2026-11-30. No paid model API was called.

## Public repository checks

```bash
python scripts/build_results_index.py
python scripts/check_public_repo.py
python -m compileall -q scripts tests reproductions
```

Results: 99 online records generated; all expected group counts matched; local
Markdown links passed; no file exceeded GitHub's 100 MB per-file limit; the
configured secret and private-path patterns found no publishable leak; all
Python files compiled.

## Project tests

Using the pinned OpenCollab WSL environment, prepared CooperBench workspace, and
Docker image `sha256:a46ada7ecc1c2fd6fe16ba938974e2168627e734fa9a843eae7f2c0517db7077`:

```bash
OPENCOLLAB_ROOT=/path/to/OpenCollab \
COOPERBENCH_ROOT=/path/to/CooperBench \
COLLABGUARD_WORKSPACE_ROOT=/path/to/prepared/workspaces \
OPENCOLLAB_DOCKER_TEST_IMAGE=sha256:a46ada7ecc1c2fd6fe16ba938974e2168627e734fa9a843eae7f2c0517db7077 \
PYTHONPATH="$PWD:$PWD/scripts:$OPENCOLLAB_ROOT" \
"$OPENCOLLAB_ROOT/.venv/bin/python" -m pytest -q -o asyncio_mode=auto tests
```

Result: **40 passed, 0 failed, 0 skipped** in 194.014 seconds. This includes the
mock Scheduler ordering test, budget-stopped artifact recovery, protected-test
cleanup, alternate legal test filenames, isolated Docker handoff modes, and
final candidate SHA binding.

Selective V2 standard-library tests:

```bash
cd scripts/selective_v2
python -m unittest -v test_selective_guard test_submit_policy
```

Result: **22 passed**.

## Qwen/vLLM reproduction

At upstream OpenCollab `0d041faca476124d27f9e1d8ce9090decbfc166b`:

- unpatched reproduction: **6 passed**; dynamic and prebuilt Team requests were
  rejected by the strict mock with HTTP 400 as expected;
- patched reproduction plus existing provider request suite: **73 passed**;
  both Team forms sent one leading system message and received HTTP 200;
- `git apply --reverse --check` succeeded in the patched independent checkout,
  confirming that `qwen-provider-prototype.patch` matches the applied change.

## Team final-delivery reproduction

```bash
pytest -q -o asyncio_mode=auto tests/runtime/test_team_final_delivery_issue.py
```

Result: **2 passed**. Explicit `submit` and natural termination both produced a
completed Team result while the separate candidate compile check failed.

## First failed public test attempt

The first standalone project test attempt produced 13 failures and 10 skips.
Six failures were async tests run without the source OpenCollab pytest setting;
seven used the nested-layout CooperBench default path. The public runner now
accepts `OPENCOLLAB_ROOT` and `COOPERBENCH_ROOT`, the Docker tests accept
`COLLABGUARD_WORKSPACE_ROOT`, and standalone commands set `asyncio_mode=auto`.
The full 40-test rerun passed. No Guard rule or experiment result changed.

## Not verified here

- no online agent rollout was rerun;
- the prepared R2/R3 Baseline/Strict repetitions remain unexecuted;
- no GitHub remote, Issue, or PR was created;
- the model behind the managed `deepseek-flash` alias has no public weight hash
  in the archived service records.

