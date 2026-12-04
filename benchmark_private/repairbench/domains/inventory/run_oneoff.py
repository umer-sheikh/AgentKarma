"""PRIVATE: run the real worker on a one-off workspace built from the reference network plus a subset of a
mutation's edits (e.g. a pair with one component repaired). Workspaces are created under /tmp.

  python benchmark_private/repairbench/domains/inventory/run_oneoff.py --mutation interacting_pair_a \
      --edits 0 --worlds dev_w003,dev_w007 --tag pa_only0 --out <jsonl>

--edits: comma list of edit indices of the mutation to apply (default: all; empty string = none).
"""

import argparse
import asyncio
import importlib.util
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "src"))
DOM = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


async def main(a):
    from agentkarma.benchmarks.repairbench.v2 import RepairBenchV2
    from agentkarma.evaluation.client import EvaluatorClient
    from agentkarma.evaluation.runner import run_split
    from agentkarma.programming.sandbox import SandboxedHarness
    from agentkarma.providers.base import GenerationSettings
    from agentkarma.providers.vllm import VLLMProvider

    mut = _load("inv_mut", DOM / "mutations.py")
    m = mut.MUTATIONS[a.mutation]
    idx = range(len(m["edits"])) if a.edits == "all" else [int(x) for x in a.edits.split(",") if x != ""]
    ws = Path(tempfile.mkdtemp(prefix=f"arb2inv_{a.tag}_", dir="/tmp")) / "ws"
    shutil.copytree(DOM / "reference_network", ws, ignore=shutil.ignore_patterns("__pycache__"))
    for i in idx:
        rel, old, new = m["edits"][i]
        t = (ws / rel).read_text()
        assert t.count(old) == 1
        (ws / rel).write_text(t.replace(old, new))
    for rel, old, new in json.loads(a.extra_edits):  # e.g. an alternative repair location
        t = (ws / rel).read_text()
        assert t.count(old) == 1, old
        (ws / rel).write_text(t.replace(old, new))
    bench = RepairBenchV2("inventory")
    fm = json.loads((ROOT / "benchmark_private/data/repairbench/v2/inventory/fault_manifest.json").read_text())
    hv = next(v for v, x in fm.items() if x["mutation"] == "healthy")
    worlds = a.worlds.split(",")
    ids = [t for t in bench.list_tasks(a.split, hv) if t.split("__", 1)[1] in worlds]
    prov = VLLMProvider("http://127.0.0.1:8000/v1", "qwen3-8b")
    st = GenerationSettings(temperature=0.2, top_p=0.8, max_output_tokens=768)
    with EvaluatorClient(allowed_splits=(a.split,)) as ev:
        res = await run_split(bench=bench, split=a.split, workspace_dir=ws, provider=prov, settings=st, method="oneoff",
                              experiment="E0arb2inv", seed=a.seed, concurrency=8, evaluator=ev, task_ids=ids,
                              network_label=f"arb2_inventory_oneoff_{a.tag}", harness_factory=SandboxedHarness)
    row = {"tag": a.tag, "mutation": a.mutation, "edits": list(idx), "workspace": str(ws), "run_id": res["run_id"],
           "n": res["n"], "official": res["official"]}
    print(json.dumps(row))
    if a.out:
        with open(a.out, "a") as f:
            f.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mutation", required=True)
    ap.add_argument("--edits", default="all")
    ap.add_argument("--worlds", required=True)
    ap.add_argument("--split", default="dev")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--extra-edits", default="[]", help="JSON list of [file, old, new] applied after the mutation edits")
    asyncio.run(main(ap.parse_args()))
