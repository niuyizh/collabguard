#!/usr/bin/env bash
set -euo pipefail

# Run this script as an account that can read the model checkpoint. It stays in
# the foreground so the startup log visibly prints the address and API routes.
# Use tmux/systemd/nohup outside this script if a background service is needed.

: "${QWEN_MODEL_PATH:?set QWEN_MODEL_PATH to the local Qwen3.5-27B directory}"

QWEN_VLLM_BIN="${QWEN_VLLM_BIN:-vllm}"
QWEN_HOST="${QWEN_HOST:-127.0.0.1}"
QWEN_PORT="${QWEN_PORT:-18080}"
QWEN_SERVED_NAME="${QWEN_SERVED_NAME:-Qwen3.5-27B}"
QWEN_CUDA_DEVICES="${QWEN_CUDA_DEVICES:-0,1}"
QWEN_TP_SIZE="${QWEN_TP_SIZE:-2}"
QWEN_MAX_MODEL_LEN="${QWEN_MAX_MODEL_LEN:-131072}"
QWEN_GPU_MEMORY_UTILIZATION="${QWEN_GPU_MEMORY_UTILIZATION:-0.88}"

if [[ ! -d "$QWEN_MODEL_PATH" ]]; then
  echo "model directory does not exist or is not readable: $QWEN_MODEL_PATH" >&2
  exit 2
fi
if ! command -v "$QWEN_VLLM_BIN" >/dev/null 2>&1; then
  echo "vLLM executable not found: $QWEN_VLLM_BIN" >&2
  exit 2
fi

echo "Starting $QWEN_SERVED_NAME"
echo "Model files: $QWEN_MODEL_PATH"
echo "OpenAI API root: http://$QWEN_HOST:$QWEN_PORT/v1"
echo "Health check: curl http://$QWEN_HOST:$QWEN_PORT/v1/models"

# This server's FlashInfer build emits a CUDA flag unsupported by the installed
# nvcc. PyTorch sampling is slower but avoids mutating the shared environment.
export VLLM_USE_FLASHINFER_SAMPLER="${VLLM_USE_FLASHINFER_SAMPLER:-0}"
export VLLM_WORKER_MULTIPROC_METHOD="${VLLM_WORKER_MULTIPROC_METHOD:-spawn}"
export CUDA_VISIBLE_DEVICES="$QWEN_CUDA_DEVICES"

exec "$QWEN_VLLM_BIN" serve "$QWEN_MODEL_PATH" \
  --host "$QWEN_HOST" \
  --port "$QWEN_PORT" \
  --served-model-name "$QWEN_SERVED_NAME" \
  --tensor-parallel-size "$QWEN_TP_SIZE" \
  --max-model-len "$QWEN_MAX_MODEL_LEN" \
  --gpu-memory-utilization "$QWEN_GPU_MEMORY_UTILIZATION" \
  --language-model-only \
  --reasoning-parser qwen3 \
  --enable-auto-tool-choice \
  --tool-call-parser qwen3_coder \
  --enable-prefix-caching \
  --enforce-eager
