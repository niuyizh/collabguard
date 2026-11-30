#!/usr/bin/env bash
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LAB_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
REPO_ROOT="$(cd "$LAB_ROOT/../.." && pwd)"
COOPERBENCH_ROOT="${COOPERBENCH_ROOT:-$(cd "$REPO_ROOT/.." && pwd)/CooperBench}"
FORMAL_WORKSPACE_ROOT="${FORMAL_WORKSPACE_ROOT:-$(cd "$REPO_ROOT/.." && pwd)/cooperbench-workspaces}"

TASK_KEY="jinja-1621-f4-f5"
ARM="team_direct"
RUN_KEY="run-01"
TASK_DIR="$COOPERBENCH_ROOT/dataset/pallets_jinja_task/task1621"
WORK_ROOT="$FORMAL_WORKSPACE_ROOT/$TASK_KEY/$ARM/$RUN_KEY"
SETUP_ROOT="$WORK_ROOT/setup"
TARGET_REPO="$SETUP_ROOT/jinja-pr-1621"
RUN_DIR="$LAB_ROOT/results/formal/$TASK_KEY/$ARM/$RUN_KEY"
TASK_PROMPT="$WORK_ROOT/task.md"
RUN_LOG="$WORK_ROOT/opencollab-run.log"
BASE_COMMIT="a2920752fd111c2d52c88eb57487667b3cf0ea7b"

if [[ ! -d "$COOPERBENCH_ROOT/.git" ]]; then
  echo "CooperBench checkout not found: $COOPERBENCH_ROOT" >&2
  exit 2
fi
if [[ ! -f "$TASK_DIR/setup.sh" ]]; then
  echo "Pinned Jinja task data not found: $TASK_DIR" >&2
  exit 2
fi
if [[ -e "$RUN_DIR/result.json" || -e "$WORK_ROOT/started.marker" ]]; then
  echo "Refusing to overwrite an existing formal run: $WORK_ROOT" >&2
  exit 2
fi

mkdir -p "$SETUP_ROOT" "$WORK_ROOT"
touch "$WORK_ROOT/started.marker"

echo "[$(date --iso-8601=seconds)] Preparing official CooperBench task $TASK_KEY"
(
  cd "$SETUP_ROOT"
  bash "$TASK_DIR/setup.sh"
) 2>&1 | tee "$WORK_ROOT/setup.log"
setup_rc=${PIPESTATUS[0]}
if [[ "$setup_rc" -ne 0 ]]; then
  echo "Task setup failed with status $setup_rc" >&2
  exit "$setup_rc"
fi

git -C "$TARGET_REPO" config user.name "OpenCollab CooperBench Runner"
git -C "$TARGET_REPO" config user.email "runner@example.invalid"
git -C "$TARGET_REPO" reset --hard "$BASE_COMMIT"
git -C "$TARGET_REPO" clean -fd

cd "$REPO_ROOT"
uv run python "$LAB_ROOT/scripts/build_task_prompt.py" \
  --dataset "$COOPERBENCH_ROOT/dataset" \
  --repo pallets_jinja_task --task 1621 --features 4 5 \
  --output "$TASK_PROMPT"
uv run python "$LAB_ROOT/scripts/check_qwen_endpoint.py"

echo "[$(date --iso-8601=seconds)] Starting OpenCollab $ARM"
set +e
uv run python "$LAB_ROOT/scripts/run.py" \
  --mode "$ARM" \
  --workspace "$TARGET_REPO" \
  --task-file "$TASK_PROMPT" \
  --run-dir "$RUN_DIR" \
  --allow-unisolated-shell \
  --timeout 3600 \
  --max-steps 100 \
  2>&1 | tee "$RUN_LOG"
runner_rc=${PIPESTATUS[0]}
set -e
echo "$runner_rc" > "$WORK_ROOT/opencollab.exitcode"
echo "[$(date --iso-8601=seconds)] OpenCollab exited with status $runner_rc"

SOLUTION_PATCH="$RUN_DIR/solution.patch"
if [[ ! -s "$SOLUTION_PATCH" ]]; then
  echo "No non-empty solution patch was produced; official evaluation skipped." >&2
  exit "$runner_rc"
fi

eval_failed=0
for feature in 4 5; do
  EVAL_ROOT="$WORK_ROOT/eval_feature$feature/agent_workspace"
  EVAL_REPO="$EVAL_ROOT/repo"
  mkdir -p "$EVAL_ROOT"
  git clone --shared "$TARGET_REPO" "$EVAL_REPO"
  git -C "$EVAL_REPO" checkout --detach "$BASE_COMMIT"
  echo "[$(date --iso-8601=seconds)] Evaluating official feature $feature tests"
  set +e
  bash "$TASK_DIR/run_tests.sh" \
    "$EVAL_REPO" \
    "$TASK_DIR/feature$feature/tests.patch" \
    "$SOLUTION_PATCH" \
    2>&1 | tee "$WORK_ROOT/eval_feature$feature.log"
  eval_rc=${PIPESTATUS[0]}
  set -e
  echo "$eval_rc" > "$WORK_ROOT/eval_feature$feature.exitcode"
  if [[ "$eval_rc" -ne 0 ]]; then
    eval_failed=1
  fi
done

echo "[$(date --iso-8601=seconds)] Formal subset finished"
if [[ "$runner_rc" -ne 0 ]]; then
  exit "$runner_rc"
fi
exit "$eval_failed"
