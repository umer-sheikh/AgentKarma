"""PRIVATE -> public-safe export: family-level pilot results (no opaque variant ids) + figure + workflow DOT.

Usage: python -I benchmark_private/analysis/repairbench_pilot_assets.py --csv <activation csv> --single-csv <csv> --out experiments/steps/04_controlled_benchmark
"""

import argparse
import csv
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from agentkarma.evaluation.plots import INK, SERIES, apply_style, save  # noqa: E402

ORDER = ["healthy", "serialization_drop", "wrong_field_mapping", "context_truncation", "missing_verification_predicate"]
COMPONENT = {"healthy": "—", "serialization_drop": "edge retriever_a→integrator", "wrong_field_mapping": "agent retriever_b (tool adapter)",
             "context_truncation": "agent integrator (context policy)", "missing_verification_predicate": "agent verifier (predicate)"}


def wilson(k, n, z=1.96):
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--single-csv", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = list(csv.DictReader(open(a.csv)))
    single = list(csv.DictReader(open(a.single_csv)))
    out = Path(a.out)
    (out / "tables").mkdir(parents=True, exist_ok=True)
    table = []
    for fam in ORDER:
        rs = [r for r in rows if r["mutation"] == fam]
        k = sum(float(r["success"]) for r in rs)
        n = len(rs)
        on = [float(r["success"]) for r in rs if r["flag_on"] == "True"]
        off = [float(r["success"]) for r in rs if r["flag_on"] == "False"]
        lo, hi = wilson(k, n)
        table.append({"condition": f"B0 · {fam}", "faulty_component": COMPONENT[fam], "n_worlds": n, "success": k / n,
                      "wilson_low": lo, "wilson_high": hi, "feasible": sum(float(r["feasible"]) for r in rs) / n,
                      "success_flag_on": f"{sum(on):.0f}/{len(on)}" if on else "",
                      "success_flag_off": f"{sum(off):.0f}/{len(off)}" if off else ""})
    k = sum(float(r["success"]) for r in single)
    lo, hi = wilson(k, len(single))
    table.append({"condition": "B1 · single agent (same tools)", "faulty_component": "—", "n_worlds": len(single),
                  "success": k / len(single), "wilson_low": lo, "wilson_high": hi,
                  "feasible": sum(float(r["feasible"]) for r in single) / len(single), "success_flag_on": "", "success_flag_off": ""})
    with open(out / "tables/pilot_dev_by_fault.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(table[0]))
        w.writeheader()
        w.writerows(table)
    md = ["| condition | faulty component | worlds | success [95% Wilson] | feasible | success when activation flag on | flag off |",
          "|---|---|---:|---|---:|---:|---:|"]
    for t in table:
        md.append(f"| {t['condition']} | {t['faulty_component']} | {t['n_worlds']} | {t['success']:.3f} [{t['wilson_low']:.3f}, {t['wilson_high']:.3f}] | "
                  f"{t['feasible']:.3f} | {t['success_flag_on'] or '—'} | {t['success_flag_off'] or '—'} |")
    (out / "tables/pilot_dev_by_fault.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))

    apply_style()
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(5.6, 2.6))
    labels = [t["condition"].replace("B0 · ", "").replace("_", " ") for t in table]
    for i, t in enumerate(table):
        col = SERIES[0] if i < len(ORDER) else SERIES[1]
        ax.errorbar(t["success"], i, xerr=[[t["success"] - t["wilson_low"]], [t["wilson_high"] - t["success"]]],
                    fmt="o", color=col, ms=5, lw=1.4, capsize=2)
    ax.set_yticks(range(len(table)), labels)
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    ax.set_xlabel("task success on dev worlds (95% Wilson CI)")
    ax.set_title(f"AgentRepairBench inventory pilot, B0 per planted fault vs B1 (n={table[0]['n_worlds']} worlds each)",
                 fontsize=8.5, color=INK)
    save(fig, out / "figures/pilot_dev_by_fault")

    # workflow diagram (schematic) of the network topology, from the healthy network.yaml
    import yaml
    net = yaml.safe_load((ROOT / "benchmark_private/repairbench/reference_networks/inventory/network.yaml").read_text())
    lines = ["digraph inventory {", "  rankdir=LR; node [shape=box, style=rounded, fontsize=10];"]
    for ag in net["agents"]:
        tools = ", ".join(ag.get("allowed_tools", [])) or "no tools"
        lines.append(f'  {ag["id"]} [label="{ag["id"]}\\n({tools})"];')
    for e in net["edges"]:
        lines.append(f'  {e["sender"]} -> {e["recipient"]} [fontsize=8, label="{e.get("contract") or ""}"];')
    lines.append("}")
    (out / "figures").mkdir(exist_ok=True)
    (out / "figures/inventory_workflow.dot").write_text("\n".join(lines))


if __name__ == "__main__":
    main()
