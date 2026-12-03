"""Paired comparison of two runs on the same split (per-task scores from task_results.jsonl).

Usage: python scripts/analysis/compare_runs.py RUN_A RUN_B --out DIR [--group-file gold_types.json]
Writes DIR/compare_<A>_vs_<B>.csv (metric, mean_A, mean_B, diff, CI) and a Markdown table.
"""

import argparse
import csv
import json
from pathlib import Path

from agentkarma.evaluation.statistics import bootstrap_ci, paired_bootstrap_diff
from agentkarma.utils import repo_root

METRICS = ["em", "f1", "sp_em", "sp_f1", "joint_em", "joint_f1"]


def load(run_id):
    p = repo_root() / "artifacts/runs" / run_id / "task_results.jsonl"
    return {r["task_id"]: r for r in map(json.loads, p.read_text().splitlines())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_a")
    ap.add_argument("run_b")
    ap.add_argument("--out", required=True)
    ap.add_argument("--label-a", default="A")
    ap.add_argument("--label-b", default="B")
    a = ap.parse_args()
    A, B = load(a.run_a), load(a.run_b)
    ids = sorted(set(A) & set(B))
    assert ids and len(ids) == len(A) == len(B), "runs must cover the same tasks"
    rows = []
    for m in METRICS + ["worker_input_tokens", "worker_output_tokens", "worker_calls", "latency_ms"]:
        va = [A[i]["scores"][m] if m in METRICS else A[i][m] for i in ids]
        vb = [B[i]["scores"][m] if m in METRICS else B[i][m] for i in ids]
        ma, la, ha = bootstrap_ci(va)
        mb, lb, hb = bootstrap_ci(vb)
        d, dl, dh = paired_bootstrap_diff(va, vb)
        rows.append({"metric": m, "n": len(ids), f"mean_{a.label_a}": ma, f"ci_{a.label_a}": f"[{la:.4f}, {ha:.4f}]",
                     f"mean_{a.label_b}": mb, f"ci_{a.label_b}": f"[{lb:.4f}, {hb:.4f}]",
                     "diff_b_minus_a": d, "diff_ci_low": dl, "diff_ci_high": dh})
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"compare_{a.label_a}_vs_{a.label_b}"
    with open(out / f"{stem}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    md = [f"| metric | n | {a.label_a} | {a.label_b} | {a.label_b}−{a.label_a} [95% paired CI] |", "|---|---:|---:|---:|---|"]
    for r in rows:
        md.append(f"| {r['metric']} | {r['n']} | {r[f'mean_{a.label_a}']:.4f} | {r[f'mean_{a.label_b}']:.4f} | "
                  f"{r['diff_b_minus_a']:+.4f} [{r['diff_ci_low']:+.4f}, {r['diff_ci_high']:+.4f}] |")
    (out / f"{stem}.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
