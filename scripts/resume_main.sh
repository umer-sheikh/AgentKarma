#!/usr/bin/env bash
# Resume the main study in a fresh Slurm job: start the Qwen3-8B server if needed, wait for it, relaunch the
# resumable driver detached. Usage (from the repo root): bash scripts/resume_main.sh [lanes]
set -euo pipefail
cd "$(dirname "$0")/.."
LANES="${1:-6}"
rm -f experiments/steps/10_controlled_main/STOP
if ! curl -sf 127.0.0.1:8000/v1/models >/dev/null; then
  nohup setsid bash scripts/serve_qwen.sh >/dev/null 2>&1 < /dev/null &
  echo "starting vLLM ..."
  for _ in $(seq 1 120); do curl -sf 127.0.0.1:8000/v1/models >/dev/null && break; sleep 5; done
fi
curl -sf 127.0.0.1:8000/v1/models >/dev/null || { echo "vLLM did not come up; see artifacts/runs/vllm_server/vllm.log"; exit 1; }
if pgrep -f scripts/experiments/main_matrix.py >/dev/null; then echo "driver already running"; exit 0; fi
nohup setsid env PYTHONNOUSERSITE=1 .venv/bin/python scripts/experiments/main_matrix.py --lanes "$LANES" --eval-conc 6 \
  >> experiments/steps/10_controlled_main/logs/driver.log 2>&1 < /dev/null &
echo "driver relaunched (lanes=$LANES); progress: tail -f experiments/steps/10_controlled_main/logs/driver_events.log"
