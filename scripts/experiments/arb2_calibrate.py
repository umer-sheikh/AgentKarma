"""Step 04b: capability calibration of AgentRepairBench v2 (which task sizes suit the small model).

For each domain, the HEALTHY reference network is run on calibration worlds cal_L1..cal_L4 with
  * the small worker  (Qwen3-8B, seeds from configs/benchmarks/arb2.yaml), and
  * a capable worker  (Claude Sonnet 5.5, one seed; stage s04b_benchmark, guarded).
The pre-registered rule (configs/benchmarks/arb2.yaml) picks the frozen level per domain. Per-world tiers:
  T1 small-solvable   : Qwen3-8B healthy solves the world in >= half of its seeds
  T2 capable-only     : capable worker solves it, Qwen3-8B does not
  T3 unsolved         : neither solves it (inspect: possible ill-posed world or harness limit)
Calibration worlds are disjoint from dev/accept/locked (separate seed base); no method ever runs on them.

  python scripts/experiments/arb2_calibrate.py run    --domain scheduling   # executes (GPU + <= ~$1.5 Claude)
  python scripts/experiments/arb2_calibrate.py decide                        # applies the rule, writes tables
  python scripts/experiments/arb2_calibrate.py tiers  --domain D --split locked   # per-world tiers on a final split
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "experiments/steps/04b_benchmark_complete"
CFG = yaml.safe_load((ROOT / "configs/benchmarks/arb2.yaml").read_text())
PY = str(ROOT / ".venv/bin/python")
CAPABLE = "claude-sonnet-5-5"


def _run(domain, split, worker, seeds, out, cap):
    env = dict(os.environ, PYTHONNOUSERSITE="1")
    if worker != "qwen3-8b":
        env |= {"ALLOW_REAL_CLAUDE": "1", "OPT_MAX_USD": str(cap)}
    cmd = [PY, str(ROOT / "scripts/experiments/arb2_run.py"), "--domain", domain, "--split", split, "--variants", "healthy",
           "--worker", worker, "--seeds", *map(str, seeds), "--experiment", "E0cal", "--tag", f"{split}_{worker}",
           "--out", str(out), "--concurrency", "8" if worker == "qwen3-8b" else "4"]
    log = OUT / "logs" / f"cal_{domain}_{split}_{worker}.log"
    with open(log, "a") as f:
        return subprocess.call(cmd, stdout=f, stderr=subprocess.STDOUT, env=env, cwd=ROOT)


def per_world(rows):
    """{(worker, world_id): [success per seed]} from run folders listed in summary rows."""
    res = defaultdict(list)
    for r in rows:
        for line in (ROOT / "artifacts/runs" / r["run_id"] / "task_results.jsonl").read_text().splitlines():
            t = json.loads(line)
            wid = t["task_id"].split("__", 1)[1]
            res[(r["worker"], r["split"], wid)].append(float(t["scores"]["success"]) if t.get("scores") else 0.0)
    return res


def tier(small, capable):
    s = sum(small) / len(small) if small else 0.0
    if s >= 0.5:
        return "T1_small_solvable"
    if capable and max(capable) >= 1.0:
        return "T2_capable_only"
    return "T3_unsolved"


def cmd_run(a):
    (OUT / "logs").mkdir(parents=True, exist_ok=True)
    (OUT / "data").mkdir(parents=True, exist_ok=True)
    out = OUT / "data" / f"cal_runs_{a.domain}.jsonl"
    for lv in CFG["calibration"]["levels"]:
        split = f"cal_L{lv}"
        rc1 = _run(a.domain, split, "qwen3-8b", CFG["calibration"]["small_model_seeds"], out, 0)
        rc2 = _run(a.domain, split, CAPABLE, [11], out, a.cap)
        print(f"{a.domain} {split}: qwen rc={rc1} capable rc={rc2}", flush=True)


def cmd_decide(a):
    rule_small, rule_cap = 0.75, 0.90
    table, chosen, tiers_all = [], {}, {}
    for d in CFG["domains"]:
        p = OUT / "data" / f"cal_runs_{d}.jsonl"
        if not p.exists():
            continue
        rows = [json.loads(x) for x in p.read_text().splitlines()]
        pw = per_world(rows)
        best = None
        for lv in CFG["calibration"]["levels"]:
            split = f"cal_L{lv}"
            worlds = sorted({w for (wk, s, w) in pw if s == split})
            if not worlds:
                continue
            small = [x for w in worlds for x in pw.get(("qwen3-8b", split, w), [])]
            cap = [x for w in worlds for x in pw.get((CAPABLE, split, w), [])]
            tiers = {w: tier(pw.get(("qwen3-8b", split, w), []), pw.get((CAPABLE, split, w), [])) for w in worlds}
            tiers_all[f"{d}/{split}"] = tiers
            sm, cm = (sum(small) / len(small) if small else None), (sum(cap) / len(cap) if cap else None)
            ok = sm is not None and cm is not None and sm >= rule_small and cm >= rule_cap
            table.append({"domain": d, "level": lv, "n_worlds": len(worlds), "small_success": sm, "small_runs": len(small),
                          "capable_success": cm, "capable_runs": len(cap), "meets_rule": ok,
                          **{t: sum(v == t for v in tiers.values()) for t in ("T1_small_solvable", "T2_capable_only", "T3_unsolved")}})
            if ok:
                best = lv
        chosen[d] = best or 1
    (OUT / "data" / "calibration_table.json").write_text(json.dumps({"rule": CFG["calibration"]["rule"], "rows": table,
                                                                    "chosen_level": chosen, "tiers": tiers_all}, indent=1))
    lines = ["| domain | level | worlds | Qwen3-8B healthy success (runs) | Sonnet 5.5 healthy success (runs) | T1 small-solvable | T2 capable-only | T3 unsolved | meets rule |",
             "|---|---:|---:|---|---|---:|---:|---:|---|"]
    for r in table:
        f = lambda x: "—" if x is None else f"{x:.2f}"  # noqa: E731
        lines.append(f"| {r['domain']} | {r['level']} | {r['n_worlds']} | {f(r['small_success'])} ({r['small_runs']}) | "
                     f"{f(r['capable_success'])} ({r['capable_runs']}) | {r['T1_small_solvable']} | {r['T2_capable_only']} | "
                     f"{r['T3_unsolved']} | {'yes' if r['meets_rule'] else 'no'} |")
    (OUT / "tables").mkdir(parents=True, exist_ok=True)
    (OUT / "tables" / "calibration.md").write_text("\n".join(lines) + f"\n\nChosen level per domain: {chosen}\n")
    print("\n".join(lines))
    print("chosen:", chosen)


def cmd_tiers(a):
    out = OUT / "data" / f"tier_runs_{a.domain}_{a.split}.jsonl"
    rc1 = _run(a.domain, a.split, "qwen3-8b", CFG["calibration"]["small_model_seeds"], out, 0)
    rc2 = _run(a.domain, a.split, CAPABLE, [11], out, a.cap)
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    pw = per_world(rows)
    worlds = sorted({w for (_, s, w) in pw if s == a.split})
    tiers = {w: tier(pw.get(("qwen3-8b", a.split, w), []), pw.get((CAPABLE, a.split, w), [])) for w in worlds}
    priv = ROOT / f"benchmark_private/data/repairbench/v2/{a.domain}/tiers_{a.split}.json"
    priv.write_text(json.dumps(tiers, indent=1, sort_keys=True))
    counts = {t: sum(v == t for v in tiers.values()) for t in ("T1_small_solvable", "T2_capable_only", "T3_unsolved")}
    print(json.dumps({"domain": a.domain, "split": a.split, "rc": [rc1, rc2], "counts": counts}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "decide", "tiers"])
    ap.add_argument("--domain")
    ap.add_argument("--split")
    ap.add_argument("--cap", type=float, default=1.6, help="per-invocation Claude cap (USD)")
    a = ap.parse_args()
    {"run": cmd_run, "decide": cmd_decide, "tiers": cmd_tiers}[a.cmd](a)


if __name__ == "__main__":
    main()
