# Validation record

No paid model API was called for any validation recorded on this page.

## Final data synchronization — 2026-12-01

This maintenance pass reread the three frozen campaign summaries, all 30 main
`result.json` files, API usage logs, Strict dispatch logs, and final recovery
records. It did not rerun an Agent or an official CooperBench evaluation.

```bash
python scripts/build_results_index.py
python figures/cooperbench-evidence/plot.py
python scripts/check_public_repo.py
python -m compileall -q scripts tests reproductions figures/cooperbench-evidence/plot.py
cd scripts/selective_v2
python -m unittest -v test_selective_guard test_submit_policy
```

Results:

- the normalized formal index contains 89 unique online runs, plus 30 separately
  indexed invalidated historical Qwen runs (119 catalogued online records total);
- the main comparison contains 30 traceable runs: 15 Baseline and 15 Strict;
- recomputation matched the README totals exactly: Baseline 4/15 full tasks,
  15/30 features, 3/15 accepted deliveries, 2/15 end-to-end, 13,535,895
  tokens and 1,091 successful model requests; Strict 5/15, 19/30, 8/15,
  3/15, 12,499,695 tokens and 1,012 requests;
- Strict event logs contain dispatch revisions in 11 runs, protected-test
  cleanup in 5 runs, and final feedback in 3 runs; 2 of those 3 later reached
  accepted delivery;
- all 11 figures were rebuilt; each has CSV, JSON, PDF, PNG, and SVG output;
- the public-repository checker and Python compilation passed; the Selective V2
  suite passed 22/22 tests.

The request count follows the campaign-summary definition: successful model
responses. Baseline IP–URL R1 also records one failed API attempt ending in
`APIConnectionError`; that run remains in every outcome denominator and its
failure is retained in the index.

## Earlier validation records — 2026-11-30 to 2026-12-01

The following sections preserve the earlier repository, integration, and Issue
reproduction records. Their original commands and dates are not retroactively
changed by the final data synchronization above.

## Public repository checks

```bash
python scripts/build_results_index.py
python scripts/check_public_repo.py
python -m compileall -q scripts tests reproductions
```

Results: 89 formal online records and 30 separately indexed invalidated Qwen
records; all expected group counts matched; local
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

Result on the cleaned public tree: **52 passed, 0 failed, 10 skipped** in 19.04
seconds. The skipped cases require the optional Docker integration environment.
This includes the
mock Scheduler ordering test, budget-stopped artifact recovery, protected-test
cleanup, alternate legal test filenames, and final candidate SHA binding.

Selective V2 standard-library tests:

```bash
cd scripts/selective_v2
python -m unittest -v test_selective_guard test_submit_policy
```

Result: **22 passed** in the standalone Windows run and again as part of the WSL
project suite.

## Qwen/vLLM reproduction

At upstream OpenCollab `0d041faca476124d27f9e1d8ce9090decbfc166b`:

- unpatched reproduction: **6 passed**; dynamic and prebuilt Team requests were
  rejected by the strict mock with HTTP 400 as expected;
- patched reproduction plus existing provider request suite: **73 passed**;
  both Team forms sent one leading system message and received HTTP 200;
- `git apply --reverse --check` succeeded in the patched independent checkout,
  confirming that `qwen-provider-prototype.patch` matches the applied change.

These are the archived historical validation results. A fresh independent
checkout was attempted on 2026-12-01, but GitHub fetch failed with a TLS/network
timeout before the pinned tree was downloaded; no new result is claimed.

## Team final-delivery reproduction

```bash
pytest -q -o asyncio_mode=auto tests/runtime/test_team_final_delivery_issue.py
```

Fresh result on 2026-12-01: **2 passed**. Explicit `submit` and natural
termination both produced a
completed Team result while the separate candidate compile check failed.

## Environment-sensitive test attempts

Direct Windows collection failed because the standalone checkout did not expose
the nested OpenCollab package namespace. The first WSL run then had seven
fixture failures because `COOPERBENCH_ROOT` was not set. Re-running in a
temporary nested namespace with both pinned source roots passed 52 tests and
skipped 10 optional Docker cases. No Guard rule or experiment result changed.

## Not verified here

- no online agent rollout was rerun;
- the optional Docker integration cases were not rerun during this cleanup;
- neither upstream Issue nor a PR was submitted during this cleanup;
- the model behind the managed `deepseek-flash` alias has no public weight hash
  in the archived service records.

