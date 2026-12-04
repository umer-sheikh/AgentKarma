"""Run a benchmark split with a CAPABLE reference worker (Claude) in place of Qwen3-8B.

Used only for benchmark calibration (which tasks are solvable at all, and which are within reach of the small
model). This is NOT part of any method or deployment: the capable worker never sees the optimizer, ledger or
patches, and it only runs engineer-written healthy reference networks. Spend is guarded (stage s04b_benchmark).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def make_bench(name: str):
    if name == "repairbench_inventory":
        from agentkarma.benchmarks.repairbench.adapter import RepairBenchInventory
        return RepairBenchInventory()
    from agentkarma.benchmarks.repairbench.v2 import RepairBenchV2
    return RepairBenchV2(name.removeprefix("arb2_"))


async def main_async(a) -> dict:
    from agentkarma.evaluation.client import EvaluatorClient
    from agentkarma.evaluation.runner import run_split
    from agentkarma.programming.sandbox import SandboxedHarness
    from agentkarma.providers.anthropic import AnthropicProvider
    from agentkarma.providers.base import GenerationSettings
    from agentkarma.providers.usage import CostGuard

    bench = make_bench(a.benchmark)
    ids = bench.list_tasks(a.split, a.variant)[: a.limit or None]
    guard = CostGuard(stage="s04b_benchmark", run_id=f"capable:{a.benchmark}:{a.split}:{a.tag}")
    prov = AnthropicProvider(a.model, guard, purpose="capable_worker")
    st = GenerationSettings(max_output_tokens=1200, temperature=None, timeout_s=120)
    with EvaluatorClient(allowed_splits=(a.split,)) as ev:
        res = await run_split(bench=bench, split=a.split, workspace_dir=bench.workspace_for(a.variant), provider=prov,
                              settings=st, method=f"capable_{a.model}", experiment=a.experiment, seed=a.seed,
                              concurrency=a.concurrency, evaluator=ev, task_ids=ids,
                              network_label=f"{a.benchmark}_{a.variant}", harness_factory=SandboxedHarness)
    res["guard"] = guard.summary()
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", required=True)
    ap.add_argument("--variant", required=True)
    ap.add_argument("--split", required=True)
    ap.add_argument("--model", default="claude-sonnet-5-5")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--experiment", default="E0capable")
    ap.add_argument("--tag", default="run")
    a = ap.parse_args()
    assert os.environ.get("ALLOW_REAL_CLAUDE") == "1", "set ALLOW_REAL_CLAUDE=1 and OPT_MAX_USD"
    res = asyncio.run(main_async(a))
    print(json.dumps({k: res.get(k) for k in ("run_id", "official", "n", "non_ok", "guard")}, indent=1, default=str))


if __name__ == "__main__":
    main()
