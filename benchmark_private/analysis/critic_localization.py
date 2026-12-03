"""PRIVATE: score critic localization against hidden fault manifests; critic agreement; public-safe export.

Ranking rule (critic-only, per trace): components ordered by signed credit ascending (most harmful first),
ties broken by confidence descending; unknown votes excluded; components without votes are unranked.
Usage: python -I benchmark_private/analysis/critic_localization.py --opus <jsonl> --sonnet <jsonl> --out <step dir>
"""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[2]


def ranking(votes):
    vs = [v for v in votes if not v.get("unknown")]
    vs.sort(key=lambda v: (v["signed_credit"], -v["confidence"]))
    seen, out = set(), []
    for v in vs:
        if v["component_id"] not in seen:
            seen.add(v["component_id"])
            out.append((v["component_id"], v["signed_credit"]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--opus", required=True)
    ap.add_argument("--sonnet", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    fm = json.loads((ROOT / "benchmark_private/data/repairbench/inventory/fault_manifest.json").read_text())
    opus = [json.loads(x) for x in open(a.opus)]
    sonnet = {r["task_id"]: r for r in map(json.loads, open(a.sonnet))}
    rows = []
    for r in opus:
        if r["family"] != "repairbench_inventory":
            continue
        vid = r["task_id"].split("__")[0]
        f = fm[vid]
        rk = ranking(r["votes"])
        comps = [c for c, _ in rk]
        true = set(f["components"])
        rank = next((i + 1 for i, c in enumerate(comps) if c in true), None)
        neg = [c for c, s in rk if s <= -0.5]
        rows.append({"task_id": r["task_id"], "family": f["family"], "healthy": f["healthy"], "outcome_success": r["outcome"]["success"],
                     "true_components": ";".join(sorted(true)), "top1": comps[0] if comps else "", "rank_of_true": rank,
                     "hit1": int(rank == 1) if true else None, "hit3": int(rank is not None and rank <= 3) if true else None,
                     "rr": (1 / rank if rank else 0.0) if true else None, "n_strong_negative": len(neg),
                     "strong_negative_components": ";".join(neg), "true_credit": next((s for c, s in rk if c in true), None)})
    out = Path(a.out)
    priv = ROOT / "benchmark_private/data/repairbench/inventory/analysis"
    priv.mkdir(parents=True, exist_ok=True)
    with open(priv / "critic_localization_per_trace.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    # public-safe family-level aggregates (no variant ids)
    agg = []
    for fam in ["serialization_loss", "wrong_field_mapping", "context_truncation", "missing_verification_predicate", "healthy"]:
        rs = [r for r in rows if r["family"] == fam]
        if not rs:
            continue
        if fam == "healthy":
            agg.append({"fault_family": fam, "n_traces": len(rs), "hit@1": "", "hit@3": "", "MRR": "",
                        "mean_credit_on_true_component": "",
                        "traces_with_strong_negative_vote": f"{sum(r['n_strong_negative'] > 0 for r in rs)}/{len(rs)}",
                        "outcome_success": f"{sum(r['outcome_success'] for r in rs):.0f}/{len(rs)}"})
            continue
        tc = [r["true_credit"] for r in rs if r["true_credit"] is not None]
        agg.append({"fault_family": fam, "n_traces": len(rs), "hit@1": f"{sum(r['hit1'] for r in rs)}/{len(rs)}",
                    "hit@3": f"{sum(r['hit3'] for r in rs)}/{len(rs)}", "MRR": f"{np.mean([r['rr'] for r in rs]):.3f}",
                    "mean_credit_on_true_component": f"{np.mean(tc):+.2f}" if tc else "not voted",
                    "traces_with_strong_negative_vote": f"{sum(r['n_strong_negative'] > 0 for r in rs)}/{len(rs)}",
                    "outcome_success": f"{sum(r['outcome_success'] for r in rs):.0f}/{len(rs)}"})
    faulty = [r for r in rows if not r["healthy"]]
    agg.append({"fault_family": "ALL faulty", "n_traces": len(faulty), "hit@1": f"{sum(r['hit1'] for r in faulty)}/{len(faulty)}",
                "hit@3": f"{sum(r['hit3'] for r in faulty)}/{len(faulty)}", "MRR": f"{np.mean([r['rr'] for r in faulty]):.3f}",
                "mean_credit_on_true_component": f"{np.mean([r['true_credit'] for r in faulty if r['true_credit'] is not None]):+.2f}",
                "traces_with_strong_negative_vote": f"{sum(r['n_strong_negative'] > 0 for r in faulty)}/{len(faulty)}",
                "outcome_success": f"{sum(r['outcome_success'] for r in faulty):.0f}/{len(faulty)}"})
    (out / "tables").mkdir(parents=True, exist_ok=True)
    with open(out / "tables/critic_localization.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(agg[0]))
        w.writeheader()
        w.writerows(agg)
    md = ["| fault family | traces | Hit@1 | Hit@3 | MRR | mean critic credit on true component | traces with a strong negative vote (≤ −0.5) | task success |",
          "|---|---:|---:|---:|---:|---:|---:|---:|"]
    md += [f"| {g['fault_family']} | {g['n_traces']} | {g['hit@1'] or '—'} | {g['hit@3'] or '—'} | {g['MRR'] or '—'} | "
           f"{g['mean_credit_on_true_component'] or '—'} | {g['traces_with_strong_negative_vote']} | {g['outcome_success']} |" for g in agg]
    # agreement opus vs sonnet on shared traces
    pairs, top1, sign = [], [], []
    for r in opus:
        s = sonnet.get(r["task_id"])
        if not s:
            continue
        a_ = {v["component_id"]: v["signed_credit"] for v in r["votes"] if not v.get("unknown")}
        b_ = {v["component_id"]: v["signed_credit"] for v in s["votes"] if not v.get("unknown")}
        common = sorted(set(a_) & set(b_))
        pairs += [(a_[c], b_[c]) for c in common]
        ra, rb = ranking(r["votes"]), ranking(s["votes"])
        top1.append(int(bool(ra and rb and ra[0][0] == rb[0][0])))
        sign += [int(np.sign(a_[c]) == np.sign(b_[c])) for c in common]
    rho = spearmanr([p[0] for p in pairs], [p[1] for p in pairs]).statistic if len(pairs) > 2 else float("nan")
    md += ["", f"Opus 5.5 vs blinded Sonnet 5.5 on {len(top1)} shared RepairBench traces: top-1 component agreement "
           f"{sum(top1)}/{len(top1)}; sign agreement on commonly voted components {sum(sign)}/{len(sign)}; "
           f"Spearman rho of signed credit {rho:.3f} (n={len(pairs)} component votes)."]
    (out / "tables/critic_localization.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
