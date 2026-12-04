"""Main-study driver (option B, D029): optimize -> freeze -> Claude-free locked evaluation, plus static baselines.

  PYTHONNOUSERSITE=1 .venv/bin/python scripts/experiments/main_matrix.py --lanes 5            # run / resume
  PYTHONNOUSERSITE=1 .venv/bin/python scripts/experiments/main_matrix.py --dry-run            # print the plan

Resumable:
- an optimization run with `summary.json` is skipped;
- an evaluation whose key is in `data/eval_done.jsonl` is skipped;
- a partial optimization dir (no summary.json, e.g. killed by the Slurm time limit) is moved to
  `artifacts/optimization/_interrupted/` with an INVALID.md and the run is restarted from scratch;
- `touch experiments/steps/10_controlled_main/STOP` drains the driver: no new item starts, running ones finish.

The plan is resolved from the private fault manifests (host-side driver only). The optimizer subprocess
receives opaque variant ids, never fault metadata. Each optimization is a separate `agentkarma optimize`
subprocess with its own per-run Claude cap (OPT_MAX_USD) on stage s09_13_main. Evaluations run with
ANTHROPIC_API_KEY removed.

Work items are ordered so that partial completion stays balanced:
1. static baselines;
2. main faults, interleaved over domains with all methods of a variant together;
3. controls, held-out, ablations;
4. HotpotQA.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "experiments/steps/10_controlled_main"
AK = [str(ROOT / ".venv/bin/agentkarma")]
CONFIG = "configs/experiments/main.yaml"
DOMAINS = ("inventory", "scheduling", "records")
EXPERIMENT = "E10main"
_lock = threading.Lock()


def manifests() -> dict[str, dict]:
    return {d: json.loads((ROOT / f"benchmark_private/data/repairbench/v2/{d}/fault_manifest.json").read_text()) for d in DOMAINS}


def plan(cfg: dict) -> list[dict]:
    mx, fms = cfg["matrix"], manifests()
    by_dom = {d: {m["mutation"]: vid for vid, m in fm.items()} for d, fm in fms.items()}
    items: list[dict] = []
    # 1. static baselines (all 42 variants + hotpotqa) -- evaluation only
    for d in DOMAINS:
        for name, vid in sorted(by_dom[d].items()):
            items.append({"kind": "static", "group": "static", "benchmark": "arb2", "domain": d, "variant": vid, "name": name})
    items.append({"kind": "static", "group": "static", "benchmark": "hotpotqa", "domain": None, "variant": None, "name": "hotpotqa"})
    # 2. main faults, interleaved over domains
    main = {d: [m["mutation"] for m in fms[d].values() if m["role"] == "main" and m["kind"] in ("node", "edge", "pair")]
            for d in DOMAINS}
    order = ["serialization_drop", "wrong_field_mapping", "context_truncation", "stale_memory_selection",
             "missing_verification_predicate", "wrong_routing_condition", "interacting_pair_a", "interacting_pair_b", "multi_repair"]
    for name in order:
        for d in DOMAINS:
            if name in main[d]:
                for meth in mx["main_faults"]["methods"]:
                    items.append({"kind": "opt", "group": "main_faults", "benchmark": "arb2", "domain": d,
                                  "variant": by_dom[d][name], "name": name, "method": meth})
    assert sum(len(v) for v in main.values()) == 27, {d: len(v) for d, v in main.items()}
    # 3. controls, held-out, ablations
    for grp, sel in (("controls", lambda m: m["kind"] in ("control", "sham")),
                     ("heldout_transfer", lambda m: m["role"] == "heldout")):
        for d in DOMAINS:
            for m in fms[d].values():
                if sel(m):
                    for meth in mx[grp]["methods"]:
                        items.append({"kind": "opt", "group": grp, "benchmark": "arb2", "domain": d,
                                      "variant": by_dom[d][m["mutation"]], "name": m["mutation"], "method": meth})
    for name in mx["ablations"]["variants"]:
        for d in DOMAINS:
            for meth in mx["ablations"]["methods"]:
                items.append({"kind": "opt", "group": "ablations", "benchmark": "arb2", "domain": d,
                              "variant": by_dom[d][name], "name": name, "method": meth})
    # 4. natural benchmark
    for meth in mx["natural"]["methods"]:
        items.append({"kind": "opt", "group": "natural", "benchmark": "hotpotqa", "domain": None, "variant": None,
                      "name": "hotpotqa", "method": meth})
    return items


def label(it: dict) -> str:
    return f"arb2_{it['domain']}_{it['variant']}" if it["benchmark"] == "arb2" else "hotpotqa_five_agent"


def run_id(it: dict, seed: int, tag: str) -> str:
    return f"opt__{it['method']}__{label(it)}__s{seed}__{tag}"


def sh(cmd: list[str], log: Path, env: dict) -> int:
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a") as f:
        f.write(f"\n$ {' '.join(cmd)}\n")
        f.flush()
        return subprocess.call(cmd, stdout=f, stderr=subprocess.STDOUT, env=env, cwd=ROOT)


def note(msg: str) -> None:
    with _lock:
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {msg}"
        print(line, flush=True)
        with open(OUT / "logs" / "driver_events.log", "a") as f:
            f.write(line + "\n")


def optimize(it: dict, a) -> str | None:
    rid = run_id(it, a.seed, a.tag)
    d = ROOT / "artifacts/optimization" / rid
    if (d / "summary.json").exists():
        return rid
    if d.exists():  # interrupted earlier (no summary.json): preserve it as INVALID, then rerun
        dst = ROOT / "artifacts/optimization/_interrupted" / f"{rid}__{time.strftime('%Y%m%dT%H%M%S')}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        d.rename(dst)
        (dst / "INVALID.md").write_text("# INVALID: interrupted optimization run\n\nNo summary.json: the process was killed "
                                       "before completion (e.g. Slurm job time limit). Kept for spend accounting; the run "
                                       "was restarted from scratch under the original run id.\n")
        note(f"[interrupted] moved partial run to {dst.relative_to(ROOT)}; restarting")
    env = dict(os.environ, ALLOW_REAL_CLAUDE="1", OPT_MAX_USD=str(a.run_cap), PYTHONNOUSERSITE="1")
    cmd = AK + ["optimize", "--method", it["method"], "--benchmark", it["benchmark"], "--config", CONFIG,
                "--stage", "s09_13_main", "--seed", str(a.seed), "--tag", a.tag]
    if it["benchmark"] == "arb2":
        cmd += ["--domain", it["domain"], "--variant", it["variant"]]
    t0 = time.time()
    rc = sh(cmd, OUT / "logs" / "optimize" / f"{rid}.log", env)
    note(f"[optimize] {rid} ({it['group']}/{it['name']}) rc={rc} wall={time.time() - t0:.0f}s")
    return rid if (d / "summary.json").exists() else None


def evaluate(ckpt: str, it: dict, a, method_label: str, source_run: str | None) -> None:
    split = "locked"
    key = f"{ckpt}|{method_label}|{source_run}|{it['benchmark']}|{it.get('domain')}|{it.get('variant')}|{split}|{a.seed}"
    done = OUT / "data" / "eval_done.jsonl"
    with _lock:
        if done.exists() and any(json.loads(x)["key"] == key for x in done.read_text().splitlines()):
            return
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"} | {"PYTHONNOUSERSITE": "1"}
    cmd = AK + ["evaluate", "--checkpoint", ckpt, "--benchmark", it["benchmark"], "--split", split, "--no-critic",
                "--experiment", EXPERIMENT, "--method", method_label, "--seed", str(a.seed), "--concurrency", str(a.eval_conc)]
    if it["benchmark"] == "arb2":
        cmd += ["--domain", it["domain"], "--variant", it["variant"]]
    t0 = time.time()
    rc = sh(cmd, OUT / "logs" / "evaluate" / f"eval__{method_label}__{label(it)}__{ckpt}.log", env)
    if rc == 0:
        with _lock, open(done, "a") as f:
            f.write(json.dumps({"key": key, "checkpoint": ckpt, "method": method_label, "source_run": source_run,
                                **{k: it.get(k) for k in ("group", "benchmark", "domain", "variant", "name")},
                                "split": split}) + "\n")
    note(f"[evaluate] {method_label} {label(it)} ckpt={ckpt} rc={rc} wall={time.time() - t0:.0f}s")


def work(it: dict, a) -> None:
    if (OUT / "STOP").exists():
        return
    from agentkarma.benchmarks.repairbench.v2 import RepairBenchV2
    from agentkarma.evaluation.deploy import freeze

    try:
        if it["kind"] == "static":
            src = (RepairBenchV2(it["domain"]).workspace_for(it["variant"]) if it["benchmark"] == "arb2"
                   else ROOT / "configs/networks/hotpotqa/five_agent")
            m = freeze(src, label=f"static_{label(it)}", source={"static_variant": label(it)})
            evaluate(m["checkpoint_id"], it, a, "static", None)
            return
        rid = optimize(it, a)
        if rid is None:
            return
        m = freeze(ROOT / "artifacts/optimization" / rid / "live_ws", label=f"{rid}_final", source={"optimization_run": rid})
        evaluate(m["checkpoint_id"], it, a, it["method"], rid)
    except Exception as e:  # one failing item must not stop the matrix; it is logged and retried on resume
        note(f"[error] {it.get('method', 'static')} {label(it)}: {type(e).__name__}: {str(e)[:300]}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--tag", default="main")
    ap.add_argument("--run-cap", type=float, default=1.5)
    ap.add_argument("--lanes", type=int, default=5)
    ap.add_argument("--eval-conc", type=int, default=6)
    ap.add_argument("--groups", default=None, help="comma list: static,main_faults,controls,heldout_transfer,ablations,natural")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = yaml.safe_load((ROOT / CONFIG).read_text())
    items = plan(cfg)
    if a.groups:
        items = [it for it in items if it["group"] in a.groups.split(",")]
    (OUT / "data").mkdir(parents=True, exist_ok=True)
    (OUT / "logs").mkdir(parents=True, exist_ok=True)
    (OUT / "data" / "main_plan.json").write_text(json.dumps(items, indent=1))
    from collections import Counter

    print(json.dumps(Counter(f"{it['group']}:{it.get('method', 'static')}" for it in items), indent=1))
    if a.dry_run:
        return
    note(f"driver start: {len(items)} items, lanes={a.lanes}, run_cap={a.run_cap}")
    with ThreadPoolExecutor(a.lanes) as ex:
        list(ex.map(lambda it: work(it, a), items))
    note("driver done")


if __name__ == "__main__":
    main()
