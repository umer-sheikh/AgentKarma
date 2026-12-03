"""Aggregate step-02 replay data -> metrics.csv, tables/noop_variance.md, figures/noop_variance.{pdf,svg,png}.

Usage: python scripts/analysis/noop_variance_report.py --data experiments/steps/02_trace_replay/data \
           --out experiments/steps/02_trace_replay
All numbers come from data/noop_variance.jsonl; the plotted per-task values are saved as CSV.
"""

import argparse
import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path

import numpy as np

from agentkarma.evaluation.plots import INK, SERIES, apply_style, save
from agentkarma.evaluation.statistics import bootstrap_ci

POINTS = ["P_verifier", "P_reasoner", "P_planner"]
LABEL = {"P_verifier": "verifier only", "P_reasoner": "reasoner→", "P_planner": "full rerun"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = [json.loads(x) for x in (Path(a.data) / "noop_variance.jsonl").read_text().splitlines()]
    meta = json.loads((Path(a.data) / "noop_variance_meta.json").read_text())
    out = Path(a.out)
    metrics, per_task_rows = [], []

    def add(metric, value, unit, num, den, lo=None, hi=None, cond=""):
        metrics.append({"metric": metric, "value": value, "unit": unit, "numerator": num, "denominator": den,
                        "ci_low": lo, "ci_high": hi, "condition": cond, "run_id": "s02_noop_variance"})

    fr = [r for r in rows if r["condition"] == "full_record"]
    ident = sum(r["identical"] and r["prefix_hash_equal"] for r in fr)
    add("full_record_replay_identical_rate", ident / len(fr), "fraction", ident, len(fr), cond="no live agents")
    add("full_record_replay_live_calls", sum(r["live_calls"] for r in fr), "calls", "", len(fr), cond="must be 0")

    by = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["condition"] in POINTS:
            by[r["condition"]][r["task_id"]].append(r)
    plot = {}
    for p in POINTS:
        sds, absdev, chg, anyvar, live_calls, live_tok, pref, mism = [], [], [], [], [], [], [], 0
        tids = sorted(by[p])
        for t in tids:
            rs = by[p][t]
            s = [r["joint_f1"] for r in rs]
            sd = statistics.stdev(s) if len(s) > 1 else 0.0
            sds.append(sd)
            absdev.append(float(np.mean([abs(x - rs[0]["orig_joint_f1"]) for x in s])))
            chg.append(float(np.mean([r["answer_changed"] for r in rs])))
            anyvar.append(max(s) > min(s))
            live_calls += [r["live_calls"] for r in rs]
            live_tok += [r["live_input_tokens"] + r["live_output_tokens"] for r in rs]
            pref += [r["prefix_identical"] for r in rs]
            mism += sum(r["hash_mismatch"] for r in rs)
            per_task_rows.append({"point": p, "task_id": t, "K": len(s), "orig_joint_f1": rs[0]["orig_joint_f1"],
                                  "mean_joint_f1": float(np.mean(s)), "sd_joint_f1": sd, "mean_abs_dev_from_orig": absdev[-1],
                                  "answer_change_rate": chg[-1], "any_variation": max(s) > min(s)})
        plot[p] = (sds, chg)
        m, lo, hi = bootstrap_ci(sds)
        add("within_task_sd_joint_f1", m, "joint F1", "", len(sds), lo, hi, p)
        pooled = float(np.sqrt(np.mean(np.square(sds))))
        add("pooled_within_task_sd_joint_f1", pooled, "joint F1", "", len(sds), cond=p)
        m, lo, hi = bootstrap_ci(absdev)
        add("mean_abs_dev_from_original_joint_f1", m, "joint F1", "", len(absdev), lo, hi, p)
        m, lo, hi = bootstrap_ci(chg)
        add("answer_change_rate_vs_original", m, "fraction", "", len(chg), lo, hi, p)
        add("tasks_with_any_score_variation", sum(anyvar) / len(anyvar), "fraction", sum(anyvar), len(anyvar), cond=p)
        add("mean_live_calls_per_replay", float(np.mean(live_calls)), "calls", sum(live_calls), len(live_calls), cond=p)
        add("mean_live_tokens_per_replay", float(np.mean(live_tok)), "tokens", sum(live_tok), len(live_tok), cond=p)
        add("prefix_identical_rate", sum(pref) / len(pref), "fraction", sum(pref), len(pref), cond=p)
        add("hash_mismatch_calls", mism, "calls", mism, len(pref), cond=p)
        # noise floor of a paired probe effect d with K reps: SE ~ sqrt(2)*sigma/sqrt(K) (no-CRN upper bound)
        for K in (1, 3, 5):
            add(f"probe_effect_se_upper_K{K}", float(np.sqrt(2) * pooled / np.sqrt(K)), "joint F1", "", len(sds), cond=p)

    ss = defaultdict(list)
    for r in rows:
        if r["condition"] == "same_seed_repeat":
            ss[r["task_id"]].append(r["final_json"])
    same = sum(len(set(v)) == 1 for v in ss.values())
    add("same_seed_live_repeat_identical_rate", same / len(ss), "fraction", same, len(ss), cond="P_reasoner, seed fixed")

    with open(out / "metrics.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(metrics[0]))
        w.writeheader()
        w.writerows(metrics)
    (out / "tables").mkdir(exist_ok=True)
    with open(out / "tables" / "noop_variance_per_task.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(per_task_rows[0]))
        w.writeheader()
        w.writerows(per_task_rows)
    md = ["| snapshot point | live agents | within-task SD of joint F1, mean [95% CI] | pooled SD | answer-change rate vs original [95% CI] | tasks with any variation | live calls / replay |",
          "|---|---|---|---:|---|---:|---:|"]
    get = {(m["metric"], m["condition"]): m for m in metrics}
    for p in POINTS:
        s, c = get[("within_task_sd_joint_f1", p)], get[("answer_change_rate_vs_original", p)]
        md.append(f"| {p} | {', '.join(meta['points'][p])} | {s['value']:.3f} [{s['ci_low']:.3f}, {s['ci_high']:.3f}] | "
                  f"{get[('pooled_within_task_sd_joint_f1', p)]['value']:.3f} | {c['value']:.3f} [{c['ci_low']:.3f}, {c['ci_high']:.3f}] | "
                  f"{get[('tasks_with_any_score_variation', p)]['numerator']}/{get[('tasks_with_any_score_variation', p)]['denominator']} | "
                  f"{get[('mean_live_calls_per_replay', p)]['value']:.2f} |")
    (out / "tables" / "noop_variance.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    for m in metrics:
        if m["condition"] in ("", "no live agents", "must be 0", "P_reasoner, seed fixed"):
            print(m["metric"], m["value"], f"({m['numerator']}/{m['denominator']})")

    apply_style()
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(6.4, 2.5))
    rng = np.random.default_rng(0)
    for ax, idx, ylab in ((axes[0], 0, "within-task SD of joint F1\n(K=%d no-op replays)" % meta["K"]),
                          (axes[1], 1, "answer-change rate\nvs. original run")):
        for i, p in enumerate(POINTS):
            v = np.array(plot[p][idx])
            ax.scatter(i + rng.uniform(-0.12, 0.12, len(v)), v, s=14, color=SERIES[0], alpha=0.55, linewidths=0)
            m, lo, hi = bootstrap_ci(v)
            ax.errorbar(i + 0.28, m, yerr=[[m - lo], [hi - m]], fmt="o", color=INK, ms=4, lw=1.2, capsize=2)
        ax.set_xticks(range(len(POINTS)), [LABEL[p] for p in POINTS])
        ax.set_ylabel(ylab)
        ax.set_xlim(-0.5, len(POINTS) - 0.4)
        ax.set_ylim(bottom=0)
    fig.suptitle(f"No-op replay variance, HotpotQA pilot (n={meta['n']} tasks; dots = tasks, black = mean ± 95% CI)",
                 fontsize=8.5, color=INK)
    fig.tight_layout()
    paths = save(fig, out / "figures" / "noop_variance")
    print("figures:", [str(p) for p in paths])


if __name__ == "__main__":
    main()
