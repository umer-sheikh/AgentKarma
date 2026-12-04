"""Run an ad-hoc (private, one-off) workspace on the dev worlds of the scheduling benchmark with Qwen3-8B."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path("/home/muhammad.sheikh/Downloads/Phd/ml8502_project/AgentKarma")
sys.path.insert(0, str(ROOT / "src"))


async def main(a):
    from agentkarma.benchmarks.repairbench.v2 import RepairBenchV2
    from agentkarma.evaluation.client import EvaluatorClient
    from agentkarma.evaluation.runner import run_split
    from agentkarma.programming.sandbox import SandboxedHarness
    from agentkarma.providers.base import GenerationSettings
    from agentkarma.providers.vllm import VLLMProvider

    bench = RepairBenchV2("scheduling")
    fm = json.loads(
        (ROOT / "benchmark_private/data/repairbench/v2/scheduling/fault_manifest.json").read_text()
    )
    hv = next(v for v, m in fm.items() if m["mutation"] == "healthy")
    ids = bench.list_tasks("dev", hv)
    if a.worlds:
        keep = set(a.worlds.split(","))
        ids = [t for t in ids if t.split("__")[1] in keep]
    prov = VLLMProvider("http://127.0.0.1:8000/v1", "qwen3-8b")
    st = GenerationSettings(temperature=0.2, top_p=0.8, max_output_tokens=768)
    with EvaluatorClient(allowed_splits=("dev",)) as ev:
        res = await run_split(
            bench=bench,
            split="dev",
            workspace_dir=Path(a.ws),
            provider=prov,
            settings=st,
            method="static",
            experiment="E0arb2dev",
            seed=11,
            concurrency=8,
            evaluator=ev,
            task_ids=ids,
            network_label=f"arb2_scheduling_{a.label}",
            harness_factory=SandboxedHarness,
        )
    row = {
        "label": a.label,
        "run_id": res["run_id"],
        "n": res["n"],
        "non_ok": res["non_ok"],
        "official": res["official"],
    }
    print(json.dumps(row))
    with open(a.out, "a") as f:
        f.write(json.dumps(row) + "\n")


ap = argparse.ArgumentParser()
ap.add_argument("--ws")
ap.add_argument("--label")
ap.add_argument("--out")
ap.add_argument("--worlds", default="")
asyncio.run(main(ap.parse_args()))
