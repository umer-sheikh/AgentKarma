"""Step 08 pilot driver: optimize -> freeze -> Claude-free evaluation, plus static baselines. Resumable.

Each optimization run is a separate `agentkarma optimize` subprocess (own CostGuard, per-run cap OPT_MAX_USD,
stage s08_pilot). Evaluations run with ANTHROPIC_API_KEY removed from the environment. RepairBench pilot-v1.1
'locked' worlds serve as the pilot evaluation split (the main study regenerates fresh worlds, benchmark v2);
HotpotQA checkpoints are evaluated on the 50-task 'pilot' split (never on the locked dev sample).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "experiments/steps/08_pilot_protocol"
AK = [str(ROOT / ".venv/bin/agentkarma")]


def runs(variants: list[str], healthy: str) -> list[dict]:
    out = []
    for v in variants:
        for m in ("agentkarma", "raw_history", "lowest_karma", "random"):
            out.append({"method": m, "benchmark": "repairbench", "variant": v, "batch": 4})
    out.append({"method": "agentkarma", "benchmark": "repairbench", "variant": healthy, "batch": 4})
    for m in ("agentkarma", "raw_history"):
        out.append({"method": m, "benchmark": "hotpotqa", "variant": None, "batch": 6})
    return out


def run_id(r: dict, seed: int, tag: str) -> str:
    label = f"inventory_{r['variant']}" if r["benchmark"] == "repairbench" else "hotpotqa_five_agent"
    return f"opt__{r['method']}__{label}__s{seed}__{tag}"


def sh(cmd: list[str], log: Path, env: dict) -> int:
    with open(log, "a") as f:
        f.write(f"\n$ {' '.join(cmd)}\n")
        f.flush()
        return subprocess.call(cmd, stdout=f, stderr=subprocess.STDOUT, env=env, cwd=ROOT)


def optimize(r: dict, a) -> str:
    rid = run_id(r, a.seed, a.tag)
    d = ROOT / "artifacts/optimization" / rid
    if (d / "summary.json").exists():
        return rid
    if d.exists():
        raise SystemExit(f"partial run dir exists (inspect/mark INVALID manually): {d}")
    env = dict(os.environ, ALLOW_REAL_CLAUDE="1", OPT_MAX_USD=str(a.run_cap), PYTHONNOUSERSITE="1")
    cmd = AK + ["optimize", "--method", r["method"], "--benchmark", r["benchmark"], "--episodes", str(a.episodes),
                "--batch-size", str(r["batch"]), "--stage", "s08_pilot", "--seed", str(a.seed), "--tag", a.tag]
    if r["variant"]:
        cmd += ["--variant", r["variant"]]
    rc = sh(cmd, OUT / "logs" / f"{rid}.log", env)
    print(f"[optimize] {rid} rc={rc}", flush=True)
    return rid


def evaluate(ckpt: str, r: dict, a, label: str) -> None:
    split = "locked" if r["benchmark"] == "repairbench" else "pilot"
    done = OUT / "data" / "eval_done.jsonl"
    key = f"{ckpt}|{r['benchmark']}|{r.get('variant')}|{split}|{a.seed}"
    if done.exists() and any(json.loads(x)["key"] == key for x in done.read_text().splitlines()):
        return
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"} | {"PYTHONNOUSERSITE": "1"}
    cmd = AK + ["evaluate", "--checkpoint", ckpt, "--benchmark", r["benchmark"], "--split", split, "--no-critic",
                "--experiment", "E0pilot", "--method", label, "--seed", str(a.seed), "--concurrency", "8"]
    if r["variant"]:
        cmd += ["--variant", r["variant"]]
    rc = sh(cmd, OUT / "logs" / f"eval__{label}__{ckpt}.log", env)
    if rc == 0:
        with open(done, "a") as f:
            f.write(json.dumps({"key": key, "checkpoint": ckpt, "label": label, **r, "split": split}) + "\n")
    print(f"[evaluate] {label} {ckpt} rc={rc}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--episodes", type=int, default=3)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--tag", default="pilot")
    ap.add_argument("--run-cap", type=float, default=1.6)
    ap.add_argument("--lanes", type=int, default=2)
    ap.add_argument("--only", default=None, help="comma list of methods")
    a = ap.parse_args()
    from agentkarma.benchmarks.repairbench.adapter import RepairBenchInventory
    from agentkarma.evaluation.deploy import freeze

    bench = RepairBenchInventory()
    man = json.loads((ROOT / "benchmark_private/data/repairbench/inventory/fault_manifest.json").read_text())
    healthy = next(v for v, m in man.items() if m["family"] == "healthy")
    faulty = [v for v in bench.variants() if v != healthy]
    plan = runs(faulty, healthy)
    if a.only:
        plan = [r for r in plan if r["method"] in a.only.split(",")]
    (OUT / "data" / "pilot_plan.json").write_text(json.dumps(plan, indent=1))
    # static baselines (no optimization): original variant workspaces
    statics = []
    for v in bench.variants():
        m = freeze(bench.workspace_for(v), label=f"static_{v}", source={"static_variant": v})
        statics.append((m["checkpoint_id"], {"method": "static", "benchmark": "repairbench", "variant": v}))
    m = freeze(ROOT / "configs/networks/hotpotqa/five_agent", label="static_hotpotqa_five_agent", source={"static": "hotpotqa"})
    statics.append((m["checkpoint_id"], {"method": "static", "benchmark": "hotpotqa", "variant": None}))

    def lane(r):
        rid = optimize(r, a)
        d = ROOT / "artifacts/optimization" / rid
        if not (d / "summary.json").exists():
            return
        m = freeze(d / "live_ws", label=f"{rid}_final", source={"optimization_run": rid})
        evaluate(m["checkpoint_id"], r, a, r["method"])

    with ThreadPoolExecutor(a.lanes) as ex:
        list(ex.map(lane, plan))
    for ck, r in statics:
        evaluate(ck, r, a, "static")
    print("pilot matrix done", flush=True)


if __name__ == "__main__":
    main()
