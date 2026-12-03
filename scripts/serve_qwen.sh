#!/usr/bin/env bash
# Serve the frozen worker (Qwen3-8B, pinned revision) with vLLM. One server shared by all agents.
# Usage: scripts/serve_qwen.sh [log_path]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG="${1:-$ROOT/artifacts/runs/vllm_server/vllm.log}"
mkdir -p "$(dirname "$LOG")"
export PYTHONNOUSERSITE=1
exec ~/.conda/envs/vllm310/bin/vllm serve "$ROOT/models/Qwen3-8B" \
  --served-model-name qwen3-8b \
  --host 127.0.0.1 --port 8000 \
  --dtype bfloat16 --max-model-len 8192 \
  --gpu-memory-utilization 0.85 \
  --seed 0 \
  --generation-config vllm \
  >>"$LOG" 2>&1
