# Repository cleanup record

Date: 2026-12-01

## Backup and size

Before cleanup, the complete local repository was copied to an ignored backup
outside the public repository (`collabguard-pre-cleanup-20261201-103551`).
The backup contains 5,426 files and 105,900,836 bytes, including `.git` and the
ignored local archive. The copy was verified by file count and total bytes.

For the public candidate tree, excluding `.git` and `archive/`:

| State | Files | Bytes | MiB |
| --- | ---: | ---: | ---: |
| Before | 4,928 | 72,384,178 | 69.031 |
| After | 4,508 | 72,292,893 | 68.944 |

File-count reduction, rather than byte reduction, is the main effect because
the retained trajectories and role sessions carry most of the evidence volume.

## Merged documentation

- `docs/project-design.md` → `docs/experimental-protocol.md` and
  `docs/improvements.md`;
- `docs/source-audit.md` → `docs/environment.md` and existing improvement
  boundaries;
- `docs/public-data-policy.md` → `results/README.md`.

The originals are retained only in the ignored local archive.

## Archived runtime artifacts

| Category | Files | Bytes | Reason |
| --- | ---: | ---: | --- |
| Console copies | 53 | 412,293 | Structured result, trajectory, API ledger, and evaluator records remain |
| Runtime markers | 88 | 704 | Run directory, manifest, and result remain |
| Runtime lock files | 306 | 0 | Final sessions and journals remain |
| Merged documents | 3 | 7,301 | Content moved to retained public documents |
| Empty `LICENSE.txt` placeholder | 1 | 0 | Replaced by standard `LICENSE` |

The ignored local archive has a SHA-256 manifest at
`archive/cleanup-20261201/manifest.csv`. No candidate patch, failed formal run,
trajectory, role-session snapshot, journal, API-usage ledger, evaluator record,
Guard verdict, or recovery artifact was removed.

## Result indexes

- `experiments/results.csv` and `.json`: 89 non-invalidated online records;
- `experiments/historical-qwen-results.csv` and `.json`: 30 invalidated Qwen
  statistics, excluded from causal comparisons;
- `results/historical/qwen-representative-trajectories/`: three redacted
  qualitative examples.

All non-empty `result_path`, `trace_path`, and `config_path` values in the
formal index resolve inside the repository. The three frozen Baseline/Strict
rounds reproduce the aggregates reported in `docs/results.md`.
