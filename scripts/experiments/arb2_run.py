"""Run AgentRepairBench v2 variants on a split with the small worker (Qwen3-8B via vLLM) or a capable
reference worker (Claude; calibration only, stage s04b_benchmark). Writes standard run folders under
artifacts/runs/ and appends one summary row per (variant, seed) to --out (JSONL).

  python scripts/experiments/arb2_run.py --domain scheduling --split dev --variants all --seeds 11 --out /tmp/x.jsonl
  ALLOW_REAL_CLAUDE=1 OPT_MAX_USD=3 python scripts/experiments/arb2_run.py --domain records --split cal_L2 \
      --variants healthy --worker claude-sonnet-5-5 --seeds 11 --out ...
`--variants healthy` resolves the control variant through the private fault manifest (experimenter-side only).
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


def resolve_variants(domain: str, spec: str, bench) -> list[str]:
    if spec == "all":
        return bench.variants()
    fm = json.loads((ROOT / f"benchmark_private/data/repairbench/v2/{domain}/fault_manifest.json").read_text())
    by_name = {m["mutation"]: v for v, m in fm.items()}
    out = []
    for s in spec.split(","):
        out.append(by_name.get(s, s))
    return out


async def run(a) -> None:
    from agentkarma.benchmarks.repairbench.v2 import RepairBenchV2
    from agentkarma.evaluation.client import EvaluatorClient
    from agentkarma.evaluation.runner import run_split
    from agentkarma.programming.sandbox import SandboxedHarness
    from agentkarma.providers.base import GenerationSettings
    from agentkarma.utils import load_env

    bench = RepairBenchV2(a.domain)
    vids = resolve_variants(a.domain, a.variants, bench)
    if a.worker == "qwen3-8b":
        from agentkarma.providers.vllm import VLLMProvider
        prov = VLLMProvider(load_env().get("QWEN_BASE_URL", "http://127.0.0.1:8000/v1"), "qwen3-8b")
        st = GenerationSettings(temperature=0.2, top_p=0.8, max_output_tokens=768, timeout_s=300)
        guard = None
    else:
        from agentkarma.providers.anthropic import AnthropicProvider
        from agentkarma.providers.usage import CostGuard
        assert os.environ.get("ALLOW_REAL_CLAUDE") == "1", "capable worker needs ALLOW_REAL_CLAUDE=1 and OPT_MAX_USD"
        guard = CostGuard(stage="s04b_benchmark", run_id=f"capable:{a.domain}:{a.split}:{a.tag}")
        prov = AnthropicProvider(a.worker, guard, purpose="capable_worker")
        st = GenerationSettings(max_output_tokens=1200, temperature=None, timeout_s=300)
    with EvaluatorClient(allowed_splits=(a.split,)) as ev:
        for vid in vids:
            ids = bench.list_tasks(a.split, vid)[: a.limit or None]
            for seed in a.seeds:
                res = await run_split(bench=bench, split=a.split, workspace_dir=bench.workspace_for(vid), provider=prov,
                                      settings=st, method=("static" if a.worker == "qwen3-8b" else f"capable_{a.worker}"),
                                      experiment=a.experiment, seed=seed, concurrency=a.concurrency, evaluator=ev,
                                      task_ids=ids, network_label=f"arb2_{a.domain}_{vid}", harness_factory=SandboxedHarness)
                row = {"domain": a.domain, "split": a.split, "variant": vid, "worker": a.worker, "seed": seed,
                       "run_id": res["run_id"], "n": res["n"], "non_ok": res["non_ok"], "official": res["official"]}
                if guard is not None:
                    row["guard"] = guard.summary()
                print(json.dumps(row), flush=True)
                if a.out:
                    with open(a.out, "a") as f:
                        f.write(json.dumps(row) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", required=True)
    ap.add_argument("--split", required=True)
    ap.add_argument("--variants", default="all", help="all | comma list of opaque ids or mutation names")
    ap.add_argument("--worker", default="qwen3-8b")
    ap.add_argument("--seeds", type=int, nargs="+", default=[11])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--experiment", default="E0arb2")
    ap.add_argument("--tag", default="run")
    ap.add_argument("--out", default=None)
    asyncio.run(run(ap.parse_args()))


if __name__ == "__main__":
    main()
