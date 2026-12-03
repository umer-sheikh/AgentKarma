"""PRIVATE (evaluator-side) analysis: fault activation and failure modes per variant on a split.

Usage: python -I benchmark_private/analysis/repairbench_activation.py --split dev --experiment E0pilot --out DIR
Reads fault manifest + gold (private) and task_results.jsonl of the matching runs; writes per-task CSV
and a summary table. Only to be run by the engineer/evaluator, never by an optimizer.
"""

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmark_private/repairbench"))
from inventory_world import options, solve  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--experiment", default="E0pilot")
    ap.add_argument("--method", default="static")
    ap.add_argument("--digest-filter", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--rescored-tag", default=None)
    a = ap.parse_args()
    priv = ROOT / "benchmark_private/data/repairbench/inventory"
    fm = json.loads((priv / "fault_manifest.json").read_text())
    gold = json.loads((priv / f"gold_{a.split}.json").read_text())
    rows = []
    for vid, f in sorted(fm.items()):
        runs = sorted((ROOT / "artifacts/runs").glob(f"{a.experiment}__{a.method}__inventory_{vid}__{a.split}__*"))
        runs = [r for r in runs if (r / "run_manifest.json").exists() and a.digest_filter in r.name
                and json.loads((r / "run_manifest.json").read_text())["status"] == "complete"]
        if not runs:
            continue
        run = max(runs, key=lambda r: json.loads((r / "run_manifest.json").read_text())["started_utc"])
        res_file = run / (f"task_results.rescored_{a.rescored_tag}.jsonl" if a.rescored_tag else "task_results.jsonl")
        for line in res_file.read_text().splitlines():
            r = json.loads(line)
            wid = r["task_id"].split("__", 1)[1]
            g = gold[wid]
            w = g["world"]
            pred = r["prediction"] or {}
            opts = options(w)
            chosen = next((o for o in opts if o["supplier_id"] == pred.get("supplier_id")
                           and o["product_id"] == pred.get("product_id")), None)
            c = w["constraints"]
            reason = "ok"
            if r["scores"]["success"] < 1:
                if chosen is None:
                    reason = "not_a_stock_feasible_option"
                elif chosen["lead_time_days"] > c["max_lead_time_days"]:
                    reason = "violates_lead_time"
                elif pred.get("packs") != chosen["packs"]:
                    reason = "wrong_pack_count"
                elif r["scores"].get("cost_correct", 1.0) < 1:
                    reason = "misdeclared_cost"
                elif chosen["total_cost"] > c["budget_usd"]:
                    reason = "over_budget"
                else:
                    reason = "feasible_not_cheapest"
            flag = f["activation_flag"]
            rows.append({"variant": vid, "mutation": f["mutation"], "run_id": run.name, "world_id": wid,
                         "success": r["scores"]["success"], "feasible": r["scores"]["feasible"],
                         "activation_flag": flag, "flag_on": (g["flags"].get(flag) if flag else None),
                         "failure_reason": reason, "optimal_cost": g["optimal_cost"], "cost_gap": r["scores"]["cost_gap"]})
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sfx = f"_{a.rescored_tag}" if a.rescored_tag else ""
    with open(out / f"activation_{a.split}_{a.method}{sfx}.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    md = ["| variant | mutation | success | feasible | success when flag on | success when flag off | failure reasons |",
          "|---|---|---:|---:|---:|---:|---|"]
    for vid in sorted({r["variant"] for r in rows}):
        rs = [r for r in rows if r["variant"] == vid]
        on = [r["success"] for r in rs if r["flag_on"]]
        off = [r["success"] for r in rs if r["flag_on"] is False]
        reasons = {}
        for r in rs:
            if r["failure_reason"] != "ok":
                reasons[r["failure_reason"]] = reasons.get(r["failure_reason"], 0) + 1
        fmt = lambda v: f"{sum(v):.0f}/{len(v)}" if v else "—"  # noqa: E731
        md.append(f"| {vid} | {rs[0]['mutation']} | {fmt([r['success'] for r in rs])} | {fmt([r['feasible'] for r in rs])} | "
                  f"{fmt(on)} | {fmt(off)} | {json.dumps(reasons)} |")
    (out / f"activation_{a.split}_{a.method}{sfx}.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
