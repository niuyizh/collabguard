#!/usr/bin/env bash
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LAB_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
REPO_ROOT="$(cd "$LAB_ROOT/../.." && pwd)"
COOPERBENCH_ROOT="${COOPERBENCH_ROOT:-$(cd "$REPO_ROOT/.." && pwd)/CooperBench}"
FORMAL_WORKSPACE_ROOT="${FORMAL_WORKSPACE_ROOT:-$(cd "$REPO_ROOT/.." && pwd)/cooperbench-workspaces}"
CAMPAIGN="${CAMPAIGN:-flash20-repaired-7m}"
CAMPAIGN_ROOT="$FORMAL_WORKSPACE_ROOT/$CAMPAIGN/team_direct"
RESULTS_ROOT="${RESULTS_ROOT:-$LAB_ROOT/results/$CAMPAIGN/team_direct}"
QUEUE_FILE="$CAMPAIGN_ROOT/queue.tsv"
SUBSET_FILE="$COOPERBENCH_ROOT/dataset/subsets/flash.json"

if [[ ! -f "$SUBSET_FILE" ]]; then
  echo "Pinned CooperBench flash subset not found: $SUBSET_FILE" >&2
  exit 2
fi

mkdir -p "$CAMPAIGN_ROOT" "$RESULTS_ROOT"
exec > >(tee -a "$RESULTS_ROOT/campaign.log") 2>&1

python - "$SUBSET_FILE" <<'PY' | tee "$QUEUE_FILE"
import json
import sys
from pathlib import Path

subset = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
tasks = subset["tasks"]
assert len(tasks) == 20, len(tasks)
for index, task in enumerate(tasks, 1):
    first, second = task["pairs"][0]
    print(index, task["repo"], task["task_id"], first, second, sep="\t")
PY

run_one() {
  local index="$1" repo="$2" task_id="$3" feature_a="$4" feature_b="$5"
  local key task_dir work_root setup_root target_repo base_commit run_dir task_prompt run_log
  key="$(printf '%02d' "$index")-${repo}-task${task_id}-f${feature_a}-f${feature_b}"
  task_dir="$COOPERBENCH_ROOT/dataset/$repo/task$task_id"
  work_root="$CAMPAIGN_ROOT/$key"
  setup_root="$work_root/setup"
  run_dir="$RESULTS_ROOT/$key/run-01"
  task_prompt="$work_root/task.md"
  run_log="$work_root/opencollab-run.log"

  if [[ -f "$run_dir/result.json" ]]; then
    echo "[$(date --iso-8601=seconds)] EXISTING_ATTEMPT $key (preserved; inspect evaluation.json before resuming)"
    return 0
  fi
  if [[ ! -f "$task_dir/setup.sh" ]]; then
    echo "[$(date --iso-8601=seconds)] MISSING setup for $key" >&2
    return 2
  fi

  mkdir -p "$setup_root" "$work_root"
  echo "[$(date --iso-8601=seconds)] START $key"
  (
    cd "$setup_root"
    bash "$task_dir/setup.sh"
  ) 2>&1 | tee "$work_root/setup.log"
  local setup_rc=${PIPESTATUS[0]}
  echo "$setup_rc" > "$work_root/setup.exitcode"
  if [[ "$setup_rc" -ne 0 ]]; then
    echo "[$(date --iso-8601=seconds)] SETUP_FAILED $key rc=$setup_rc" >&2
    return 0
  fi

  target_repo="$(find "$setup_root" -mindepth 2 -maxdepth 2 -type d -name .git -printf '%h\n' | head -n 1)"
  if [[ -z "$target_repo" ]]; then
    echo "[$(date --iso-8601=seconds)] NO_GIT_REPO $key" >&2
    return 0
  fi
  base_commit="$(git -C "$target_repo" rev-parse HEAD)"
  git -C "$target_repo" config user.name "OpenCollab CooperBench Runner"
  git -C "$target_repo" config user.email "runner@example.invalid"
  if [[ -f "$target_repo/.gitmodules" ]]; then
    git -C "$target_repo" submodule update --init --recursive || {
      echo "SUBMODULE_SETUP_FAILED $key"; return 0;
    }
  fi
  git -C "$target_repo" reset --hard "$base_commit"
  git -C "$target_repo" clean -fd

  cd "$REPO_ROOT"
  uv run python "$LAB_ROOT/scripts/build_task_prompt.py" \
    --dataset "$COOPERBENCH_ROOT/dataset" \
    --repo "$repo" --task "$task_id" --features "$feature_a" "$feature_b" \
    --output "$task_prompt"

  echo "[$(date --iso-8601=seconds)] AGENTS $key"
  local test_python_args=()
  if [[ -x "$target_repo/.venv/bin/python" ]]; then
    test_python_args=(--test-python "$target_repo/.venv/bin/python")
  fi
  set +e
  uv run python "$LAB_ROOT/scripts/run.py" \
    --mode team_direct \
    --workspace "$target_repo" \
    --task-file "$task_prompt" \
    --run-dir "$run_dir" \
    --allow-unisolated-shell \
    --timeout 7200 \
    --budget-multiplier "${BUDGET_MULTIPLIER:-1}" \
    "${test_python_args[@]}" \
    --max-steps 300 \
    2>&1 | tee "$run_log"
  local runner_rc=${PIPESTATUS[0]}
  set -e
  echo "$runner_rc" > "$work_root/opencollab.exitcode"
  echo "[$(date --iso-8601=seconds)] AGENTS_DONE $key rc=$runner_rc"

  local solution_patch="$run_dir/solution.patch"
  if [[ ! -s "$solution_patch" ]]; then
    echo "[$(date --iso-8601=seconds)] INVALID_NO_PATCH $key (not benchmark success)"
    return 0
  fi

  local feature eval_root eval_repo eval_rc
  for feature in "$feature_a" "$feature_b"; do
    eval_root="$work_root/eval_feature$feature/agent_workspace"
    eval_repo="$eval_root/repo"
    mkdir -p "$eval_root"
    git clone --shared "$target_repo" "$eval_repo"
    git -C "$eval_repo" checkout --detach "$base_commit"
    echo "[$(date --iso-8601=seconds)] EVAL $key feature=$feature"
    set +e
    bash "$task_dir/run_tests.sh" \
      "$eval_repo" \
      "$task_dir/feature$feature/tests.patch" \
      "$solution_patch" \
      2>&1 | tee "$work_root/eval_feature$feature.log"
    eval_rc=${PIPESTATUS[0]}
    set -e
    echo "$eval_rc" > "$work_root/eval_feature$feature.exitcode"
    echo "[$(date --iso-8601=seconds)] EVAL_DONE $key feature=$feature rc=$eval_rc"
  done
  uv run python - "$run_dir" "$work_root" "$feature_a" "$feature_b" <<'PY'
import json
import sys
from pathlib import Path
run, work = map(Path, sys.argv[1:3])
record = json.loads((run / 'result.json').read_text())
checks = {}
for feature in sys.argv[3:]:
    code = int((work / f'eval_feature{feature}.exitcode').read_text())
    log = (work / f'eval_feature{feature}.log').read_text()
    checks[feature] = {'exitcode': code, 'passed': code == 0 and 'TEST_EXECUTION_COMPLETED' in log}
record['evaluations'] = checks
record['benchmark_status'] = 'passed' if all(x['passed'] for x in checks.values()) else 'not_passed'
(run / 'evaluation.json').write_text(json.dumps(record, indent=2) + '\n')
PY
  echo "[$(date --iso-8601=seconds)] FINISH $key"
}

uv run python "$LAB_ROOT/scripts/check_qwen_endpoint.py"

while IFS=$'\t' read -r index repo task_id feature_a feature_b; do
  run_one "$index" "$repo" "$task_id" "$feature_a" "$feature_b" || true
done < "$QUEUE_FILE"

echo "[$(date --iso-8601=seconds)] CAMPAIGN_FINISHED $CAMPAIGN"
