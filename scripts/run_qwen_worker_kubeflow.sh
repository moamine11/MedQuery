#!/usr/bin/env bash
set -euo pipefail

# Run from the integration repository root inside Amine's authorized Kubeflow allocation.
export MEDQUERY_PRIVATE="${MEDQUERY_PRIVATE:-$HOME/MedQuery-private}"
export MEDQUERY_MODEL="${MEDQUERY_MODEL:-$MEDQUERY_PRIVATE/task5/prep-v1/model}"
export PYTHON_BIN="${PYTHON_BIN:-$MEDQUERY_PRIVATE/task4/env/bin/python}"
export PYTHONPATH="$PWD:$PWD/experiments/llm:$PWD/experiments/adaptation${PYTHONPATH:+:$PYTHONPATH}"
export HF_HUB_OFFLINE=1
export HF_HUB_DISABLE_TELEMETRY=1
export USE_HUB_KERNELS=0
export DISABLE_KERNEL_MAPPING=1
export QWEN_WORKER_BIND_HOST="${QWEN_WORKER_BIND_HOST:-0.0.0.0}"
export QWEN_WORKER_PORT="${QWEN_WORKER_PORT:-8767}"

if [[ -z "${QWEN_WORKER_TOKEN:-}" || ${#QWEN_WORKER_TOKEN} -lt 32 ]]; then
  echo "QWEN_WORKER_TOKEN must be injected from the approved secret store (minimum 32 characters)." >&2
  exit 2
fi
if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "Task 4 Python interpreter not found at the configured PYTHON_BIN." >&2
  exit 2
fi
if [[ ! -d "$MEDQUERY_MODEL" ]]; then
  echo "Pinned model mount not found at MEDQUERY_MODEL." >&2
  exit 2
fi

"$PYTHON_BIN" - <<'PY'
import torch
if not torch.cuda.is_available():
    raise SystemExit("CUDA is not available in this Kubeflow allocation")
if not torch.cuda.is_bf16_supported():
    raise SystemExit("The allocated GPU does not support the required BF16 inference")
print("GPU readiness check passed; model weights will load once when the worker starts.")
PY

exec "$PYTHON_BIN" -B -m rag.qwen_worker
