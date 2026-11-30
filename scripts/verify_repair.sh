#!/usr/bin/env bash
# Re-run one official pair in a fresh checkout, keeping the first batch intact.
set -euo pipefail
LAB_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_ROOT="$(cd "$LAB_ROOT/../.." && pwd)"
COOPERBENCH_ROOT="${COOPERBENCH_ROOT:-$(cd "$REPO_ROOT/.." && pwd)/CooperBench}"
FORMAL_WORKSPACE_ROOT="${FORMAL_WORKSPACE_ROOT:-$(cd "$REPO_ROOT/.." && pwd)/cooperbench-workspaces}"
KEY="19-samuelcolvin_dirty_equals_task-task43-f2-f3"
SOURCE_ROOT="$FORMAL_WORKSPACE_ROOT/flash20-first-pair/team_direct/$KEY/setup"
SOURCE_REPO="$(find "$SOURCE_ROOT" -mindepth 2 -maxdepth 2 -type d -name .git -printf '%h\n' | head -n 1)"
test -n "$SOURCE_REPO"
TASK_DIR="$COOPERBENCH_ROOT/dataset/samuelcolvin_dirty_equals_task/task43"
WORK_ROOT="$(mktemp -d "$FORMAL_WORKSPACE_ROOT/repair-task43.XXXXXX")"
RUN_DIR="$LAB_ROOT/results/repair-task43/$(basename "$WORK_ROOT")"
mkdir -p "$RUN_DIR"
exec > >(tee "$RUN_DIR/campaign.log") 2>&1
echo "RUN_DIR=$RUN_DIR"
echo "WORK_ROOT=$WORK_ROOT"
BASE=593bcccf738ab8b724d7cb860881d74344171f5f
git init -q "$WORK_ROOT/repo"
git -C "$WORK_ROOT/repo" fetch --depth=1 "$SOURCE_REPO" "$BASE"
git -C "$WORK_ROOT/repo" checkout --detach "$BASE"
test "$(git -C "$WORK_ROOT/repo" rev-parse HEAD)" = "$BASE"
if rg -n 'class IsMac|class IsEmail' "$WORK_ROOT/repo/dirty_equals"; then
  echo 'CONTAMINATED_BASE: refusing to run' >&2
  exit 2
fi
uv venv --python "$SOURCE_REPO/.venv/bin/python" "$WORK_ROOT/runtime"
UV_OFFLINE=1 uv pip install --python "$WORK_ROOT/runtime/bin/python" pytest pytest-mock pytz
echo "$BASE" > "$RUN_DIR/base_commit.txt"
git -C "$WORK_ROOT/repo" config user.name "Benchmark Runner"
git -C "$WORK_ROOT/repo" config user.email "runner@example.invalid"
cd "$REPO_ROOT"
uv run python "$LAB_ROOT/scripts/build_task_prompt.py" --dataset "$COOPERBENCH_ROOT/dataset" \
  --repo samuelcolvin_dirty_equals_task --task 43 --features 2 3 --output "$WORK_ROOT/task.md"
# Worktrees do not inherit an untracked venv; name the already prepared interpreter.
echo "For local verification use $WORK_ROOT/runtime/bin/python -m pytest -p no:cacheprovider; use PYTHONPATH=\$PWD from your own workspace. Edit and inspect only the assigned workspace; do not access other attempts or external source repositories." >> "$WORK_ROOT/task.md"
set +e
uv run python "$LAB_ROOT/scripts/run.py" --mode "${MODE:-team_direct}" --workspace "$WORK_ROOT/repo" \
  --task-file "$WORK_ROOT/task.md" --run-dir "$RUN_DIR/generation" \
  --allow-unisolated-shell --timeout 7200 --max-steps 300 --budget-multiplier "${BUDGET_MULTIPLIER:-1}" \
  --test-python "$WORK_ROOT/runtime/bin/python"
AGENT_RC=$?
set -e
echo "$AGENT_RC" > "$RUN_DIR/generation.exitcode"
if [[ ! -s "$RUN_DIR/generation/solution.patch" ]]; then
  echo 'INVALID: no solution patch; official evaluation not possible'
  exit 1
fi
for feature in 2 3; do
  mkdir -p "$WORK_ROOT/eval$feature/agent_workspace"
  EVAL_REPO="$WORK_ROOT/eval$feature/agent_workspace/repo"
  git clone --shared "$SOURCE_REPO" "$EVAL_REPO"
  git -C "$EVAL_REPO" checkout --detach "$BASE"
  set +e
  UV_OFFLINE=1 timeout 600 bash "$TASK_DIR/run_tests.sh" "$EVAL_REPO" \
    "$TASK_DIR/feature$feature/tests.patch" "$RUN_DIR/generation/solution.patch" \
    2>&1 | tee "$RUN_DIR/eval_feature$feature.log"
  EVAL_RC=${PIPESTATUS[0]}
  set -e
  echo "$EVAL_RC" > "$RUN_DIR/eval_feature$feature.exitcode"
done
uv run python - "$RUN_DIR" <<'PY'
import json
import sys
from pathlib import Path
root = Path(sys.argv[1])
record = json.loads((root / 'generation/result.json').read_text())
evaluations = {}
for feature in (2, 3):
    code = int((root / f'eval_feature{feature}.exitcode').read_text())
    log = (root / f'eval_feature{feature}.log').read_text()
    evaluations[str(feature)] = {'exitcode': code, 'completed': 'TEST_EXECUTION_COMPLETED' in log,
                                 'passed': code == 0 and 'TEST_EXECUTION_COMPLETED' in log}
record['evaluations'] = evaluations
record['benchmark_status'] = 'passed' if all(x['passed'] for x in evaluations.values()) else 'not_passed'
(root / 'evaluation.json').write_text(json.dumps(record, indent=2) + '\n')
print('BENCHMARK_STATUS=' + record['benchmark_status'])
sys.exit(0 if record['benchmark_status'] == 'passed' else 1)
PY
