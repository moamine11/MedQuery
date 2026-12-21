#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
repo="$(cd ../.. && pwd)"
export PYTHONPATH="$repo:$repo/experiments/llm" HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export USE_HUB_KERNELS=0 DISABLE_KERNEL_MAPPING=1
export OMP_NUM_THREADS=4 TOKENIZERS_PARALLELISM=false
py="${PYTHON_BIN:-python}"
case "${1:-}" in
  integrity) exec "$py" -B integrity.py ;;
  review|freeze|verify) exec "$py" -B approve.py "$@" ;;
  lengths) exec "$py" -B tokens.py ;;
  cpu-check|inspect) export CUDA_VISIBLE_DEVICES="" ; exec "$py" -B checks.py "$@" ;;
  compare|grade) exec "$py" -B compare.py "$@" ;;
  smoke|train) exec "$py" -B tune.py "$@" ;;
  seal-ai|paired) exec "$py" -B "${1//-/_}.py" "${2:?supply run name}" ;;
  *) echo 'Use integrity, review, freeze, verify, lengths, inspect, smoke, cpu-check, train, compare, seal-ai, paired or grade' >&2; exit 1 ;;
esac
