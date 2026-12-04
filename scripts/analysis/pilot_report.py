"""Step 08 pilot analysis (experimenter-side; reads the private fault manifest only for scoring localization).

Outputs (experiments/steps/08_pilot_protocol/):
  data/pilot_runs.csv          one row per optimization run (outcomes, localization, costs, frozen eval)
  data/pilot_eval.csv          one row per frozen-checkpoint evaluation (incl. static baselines)
  tables/pilot_results.md      paper-style table (fault family names; variant ids are private mapping)
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "experiments/steps/08_pilot_protocol"
FM = json.loads((ROOT / "benchmark_private/data/repairbench/inventory/fault_manifest.json").read_text())
HEALTHY = next(v for v, m in FM.items() if m["family"] == "healthy")


def healthy_version() -> str:
    from agentkarma.runtime.registry import Workspace
    return Workspace(ROOT / f"data/repairbench/inventory/variants/{HEALTHY}").network_version()


def eval_run(ckpt: str, label: str, split: str) -> dict | None:
    cands = sorted((ROOT / "artifacts/runs").glob(f"E0pilot__{label}__ckpt_{ckpt}__{split}__s11__*"))
    if not cands:
        return None
    m = json.loads((cands[-1] / "run_manifest.json").read_text())
    rows = [json.loads(x) for x in (cands[-1] / "task_results.jsonl").read_text().splitlines()]
    return {"run_id": m["run_id"], "official": m.get("official"), "n": len(rows), "status": m.get("status")}


def main() -> None:
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    hv = healthy_version()
    plan = json.loads((OUT / "data/pilot_plan.json").read_text())
    done = [json.loads(x) for x in (OUT / "data/eval_done.jsonl").read_text().splitlines()] if (OUT / "data/eval_done.jsonl").exists() else []
    # evaluations are keyed by checkpoint content: identical networks (e.g. a run that accepted nothing == the static
    # variant) were evaluated once under the first label and that evaluation is reused (same network, seed, tasks)
    by_ckpt = {(d["checkpoint"], d["split"]): d for d in done}
    rows = []
    for r in plan:
        label = f"inventory_{r['variant']}" if r["benchmark"] == "repairbench" else "hotpotqa_five_agent"
        rid = f"opt__{r['method']}__{label}__s11__pilot"
        d = ROOT / "artifacts/optimization" / rid
        if not (d / "summary.json").exists():
            rows.append({"run_id": rid, "method": r["method"], "status": "not_finished"})
            continue
        s = json.loads((d / "summary.json").read_text())
        eps = [json.loads(x) for x in (d / "episodes.jsonl").read_text().splitlines()]
        atts = [json.loads(x) for x in (d / "patch_attempts.jsonl").read_text().splitlines()] if (d / "patch_attempts.jsonl").exists() else []
        fam = FM[r["variant"]]["family"] if r["benchmark"] == "repairbench" else "natural"
        true_c = set(FM[r["variant"]]["components"]) if r["benchmark"] == "repairbench" else set()
        acc = [a for a in atts if a["outcome"] == "accepted"]
        first_sel = next((e.get("targets") for e in eps if e.get("targets")), None)
        first_changed = next((e.get("changed_components") for e in eps if e.get("changed_components")), None)
        split = "locked" if r["benchmark"] == "repairbench" else "pilot"
        ev = by_ckpt.get((s["final_version"].split(":")[1][:16], split))
        er = eval_run(ev["checkpoint"], ev["label"], ev["split"]) if ev else None
        rows.append({
            "run_id": rid, "method": r["method"], "benchmark": r["benchmark"], "fault_family": fam, "status": s["status"],
            "episodes": s["episodes_run"], "attempts": len(atts), "accepted": len(acc),
            "outcomes": "|".join(e.get("outcome", "") for e in eps),
            "first_selected": "|".join(first_sel or []), "first_changed": "|".join(first_changed or []),
            "first_change_hits_fault": (bool(true_c & set(first_changed or [])) if true_c else None),
            "accepted_hits_fault": (any(true_c & set(a["targets"]) for a in acc) if true_c else None),
            "final_equals_healthy": (s["final_version"] == hv) if r["benchmark"] == "repairbench" else None,
            "claude_usd": round(s["costs"]["claude_usd"], 4), "worker_task_runs": s["costs"]["worker_task_runs"],
            "probe_replays": s["costs"].get("probe_replays", 0), "wall_s": s["wall_s"],
            "final_ckpt": s["final_version"].split(":")[1][:16], "eval_split": ev["split"] if ev else None,
            "eval_reused_from": (ev["label"] if ev and ev["label"] != r["method"] else None),
            "eval_primary": (er["official"].get("success", er["official"].get("joint_f1")) if er and er["official"] else None),
            "eval_n": er["n"] if er else None, "eval_run_id": er["run_id"] if er else None})
    from agentkarma.runtime.registry import Workspace
    statics = []
    srcs = [("repairbench", v, ROOT / f"data/repairbench/inventory/variants/{v}", "locked") for v in sorted(FM)]
    srcs.append(("hotpotqa", None, ROOT / "configs/networks/hotpotqa/five_agent", "pilot"))
    for bench, v, wsd, split in srcs:
        ck = Workspace(wsd).network_version().split(":")[1][:16]
        d = by_ckpt.get((ck, split))
        if d is None:
            continue
        er = eval_run(ck, d["label"], split)
        fam = FM[v]["family"] if bench == "repairbench" else "natural"
        d = {"benchmark": bench, "split": split, "label": d["label"]}
        statics.append({"benchmark": d["benchmark"], "fault_family": fam, "split": d["split"], "eval_label": d["label"],
                        "primary": (er["official"].get("success", er["official"].get("joint_f1")) if er else None),
                        "n": er["n"] if er else None, "run_id": er["run_id"] if er else None})
    (OUT / "data").mkdir(exist_ok=True)
    for name, data in (("pilot_runs.csv", rows), ("pilot_eval_static.csv", statics)):
        if data:
            keys = sorted({k for x in data for k in x}, key=lambda k: list(data[0]).index(k) if k in data[0] else 99)
            with open(OUT / "data" / name, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=keys)
                w.writeheader()
                w.writerows(data)
    st = {(x["benchmark"], x["fault_family"]): x["primary"] for x in statics}
    lines = ["| benchmark | fault family | method | outcomes per episode | accepted | first change hits fault | final = healthy | frozen eval (split, n) | static | Claude $ | worker runs |",
             "|---|---|---|---|---:|---|---|---|---|---:|---:|"]
    f2 = lambda x: "—" if x is None else (f"{x:.3f}" if isinstance(x, float) else str(x))  # noqa: E731
    for x in rows:
        if x.get("status") == "not_finished":
            lines.append(f"| | | {x['method']} | not finished | | | | | | | |")
            continue
        lines.append(f"| {x['benchmark']} | {x['fault_family']} | {x['method']} | {x['outcomes']} | {x['accepted']} | "
                     f"{f2(x['first_change_hits_fault'])} | {f2(x['final_equals_healthy'])} | {f2(x['eval_primary'])} ({x['eval_split']}, {x['eval_n']}) | "
                     f"{f2(st.get((x['benchmark'], x['fault_family'])))} | {x['claude_usd']:.3f} | {x['worker_task_runs']} |")
    (OUT / "tables").mkdir(exist_ok=True)
    (OUT / "tables/pilot_results.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
