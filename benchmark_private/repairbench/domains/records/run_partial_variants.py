"""PRIVATE (experimenter-side): run one-off partial workspaces with the 8B worker on dev worlds.

Used to check interacting pairs (each half of a pair alone = the state after a single valid repair) and the
alternative repair locations of multi_repair. Workspaces are built under /tmp from the reference network;
nothing is added to the benchmark.

  PYTHONNOUSERSITE=1 .venv/bin/python benchmark_private/repairbench/domains/records/run_partial_variants.py \
      --out benchmark_private/repairbench/domains/records/results/partials.jsonl [--only-flagged]
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
DDIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


M = _load("rec_mut", DDIR / "mutations.py")


def partial_workspaces(tmp: Path) -> dict[str, Path]:
    out = {}
    for pair in ("interacting_pair_a", "interacting_pair_b"):
        for k, (rel, old, new) in enumerate(M.MUTATIONS[pair]["edits"]):
            d = tmp / f"{pair}_half{k}"
            if d.exists():
                shutil.rmtree(d)
            shutil.copytree(DDIR / "reference_network", d, ignore=shutil.ignore_patterns("__pycache__"))
            p = d / rel
            assert p.read_text().count(old) == 1
            p.write_text(p.read_text().replace(old, new))
            out[f"{pair}_half{k}"] = d
    # multi_repair: planted fault + an alternative repair elsewhere
    for alt, (old, new) in {
        "multi_repair_alt_contract": ('"orders": [{k: r.get(k) for k in ORDER_FIELDS} for r in payload.get("orders", [])]',
                                      '"orders": [dict({k: r.get(k) for k in ORDER_FIELDS}, account_no=_acct(r.get("account_no"))) '
                                      'for r in payload.get("orders", [])]'),
        "multi_repair_alt_join": ('mine = [o for o in orders if o.get("account_no") == cur.get("account_no")',
                                  'mine = [o for o in orders if _acct(o.get("account_no")) == _acct(cur.get("account_no"))'),
    }.items():
        d = tmp / alt
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(DDIR / "reference_network", d, ignore=shutil.ignore_patterns("__pycache__"))
        M.apply(d, "multi_repair")
        h = d / "harness.py"
        assert h.read_text().count(old) == 1
        h.write_text(h.read_text().replace(old, new))
        out[alt] = d
    return out


FLAG = {"interacting_pair_a": "void_payment_matters", "interacting_pair_b": "unusable_latest_matters",
        "multi_repair": "account_format_matters"}


async def run(a) -> None:
    from agentkarma.benchmarks.repairbench.v2 import RepairBenchV2
    from agentkarma.evaluation.client import EvaluatorClient
    from agentkarma.evaluation.runner import run_split
    from agentkarma.programming.sandbox import SandboxedHarness
    from agentkarma.providers.base import GenerationSettings
    from agentkarma.providers.vllm import VLLMProvider
    from agentkarma.utils import load_env

    bench = RepairBenchV2("records")
    fm = json.loads((ROOT / "benchmark_private/data/repairbench/v2/records/fault_manifest.json").read_text())
    gold = json.loads((ROOT / f"benchmark_private/data/repairbench/v2/records/gold_{a.split}.json").read_text())
    healthy = next(v for v, m in fm.items() if m["mutation"] == "healthy")
    prov = VLLMProvider(load_env().get("QWEN_BASE_URL", "http://127.0.0.1:8000/v1"), "qwen3-8b")
    st = GenerationSettings(temperature=0.2, top_p=0.8, max_output_tokens=768)
    wss = partial_workspaces(Path(a.tmp))
    with EvaluatorClient(allowed_splits=(a.split,)) as ev:
        for name, ws in wss.items():
            base = next(k for k in FLAG if name.startswith(k))
            ids = bench.list_tasks(a.split, healthy)
            if a.only_flagged:
                ids = [t for t in ids if gold[t.split("__", 1)[1]]["flags"][FLAG[base]]]
            res = await run_split(bench=bench, split=a.split, workspace_dir=ws, provider=prov, settings=st,
                                  method="static", experiment=a.experiment, seed=a.seed, concurrency=a.concurrency,
                                  evaluator=ev, task_ids=ids, network_label=f"arb2_records_partial_{name}",
                                  harness_factory=SandboxedHarness)
            row = {"partial": name, "split": a.split, "run_id": res["run_id"], "n": res["n"], "non_ok": res["non_ok"],
                   "official": res["official"], "task_ids": ids}
            print(json.dumps({k: v for k, v in row.items() if k != "task_ids"}), flush=True)
            with open(a.out, "a") as f:
                f.write(json.dumps(row) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--tmp", default="/tmp/akrb2_records_partials")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--experiment", default="E0arb2rec_partials")
    ap.add_argument("--only-flagged", action="store_true")
    ap.add_argument("--out", required=True)
    asyncio.run(run(ap.parse_args()))


if __name__ == "__main__":
    main()
