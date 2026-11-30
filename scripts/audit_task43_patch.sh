#!/usr/bin/env bash
# Re-evaluate an archived patch on the pinned task base, without model calls.
set -euo pipefail
LAB_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_ROOT="$(cd "$LAB_ROOT/../.." && pwd)"
DATASET="${COOPERBENCH_ROOT:-$(cd "$REPO_ROOT/.." && pwd)/CooperBench}/dataset"
BASE=593bcccf738ab8b724d7cb860881d74344171f5f
SOURCE="${1:?pass a source repository containing the pinned base}"
PATCH="$(realpath "${2:?pass the archived solution patch}")"
OUTPUT="$(mktemp -d "$LAB_ROOT/results/task43-audit.XXXXXX")"
echo "AUDIT_OUTPUT=$OUTPUT"
for feature in 2 3; do
  target="$OUTPUT/feature$feature/agent_workspace/repo"
  mkdir -p "$(dirname "$target")"
  git init -q "$target"
  git -C "$target" fetch --depth=1 "$SOURCE" "$BASE"
  git -C "$target" checkout --detach "$BASE"
  test "$(git -C "$target" rev-parse HEAD)" = "$BASE"
  set +e
  UV_OFFLINE=1 bash "$DATASET/samuelcolvin_dirty_equals_task/task43/run_tests.sh" \
    "$target" "$DATASET/samuelcolvin_dirty_equals_task/task43/feature$feature/tests.patch" \
    "$PATCH" > "$OUTPUT/feature$feature.log" 2>&1
  code=$?
  set -e
  echo "$code" > "$OUTPUT/feature$feature.exitcode"
  echo "FEATURE=$feature EXIT=$code"
  tail -5 "$OUTPUT/feature$feature.log"
done
