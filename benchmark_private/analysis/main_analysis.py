"""PRIVATE analysis of the main study (steps 10/12/13): locked recovery, regression, localization, cost.

  python benchmark_private/analysis/main_analysis.py
     -> experiments/steps/10_controlled_main/{data/main_results.csv, data/main_summary.json, tables/*.md}

Definitions (fixed before looking at main-study results; D029):
- Locked evaluation: 15 worlds per variant, Claude-free deploy path. Activation flags come from the private gold.
- on/off success: mean success on locked worlds where the variant's activation flag is on / off.
- healthy reference: static healthy network of the same domain on the same worlds.
- fixed: on-success >= healthy reference on those worlds - 0.10. For variants without flag-on locked worlds,
  `fixed` is undefined.
- regression: static-variant off-success minus method off-success (positive = method broke fault-free worlds).
- false_accept (controls): the run accepted >= 1 patch on a healthy/sham variant.
- first_target_hit: the first component the method attempted (selected target, else the changed components of
  the first patch) intersects the fault's components. Recorded for the main faults only.
- accepted_hit: some accepted patch changed a fault component.
- cost: Claude USD and worker task runs from the optimization summary.

Paired comparisons over the 27 main faults: AK vs each baseline on `fixed` (exact two-sided sign test on
discordant pairs) and on on-success (mean paired difference, world-cluster-free bootstrap over variants).
"""

from __future__ import annotations

import csv
import glob
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "experiments/steps/10_controlled_main"
DOMAINS = ("inventory", "scheduling", "records")
TOL = 0.10


def _eval_dir(method: str, ckpt: str) -> Path | None:
    c = sorted(glob.glob(str(ROOT / f"artifacts/runs/E10main__{method}__ckpt_{ckpt}__locked__s11__*")))
    return Path(c[-1]) if c else None


def _task_success(d: Path) -> dict[str, float]:
    out = {}
    for line in (d / "task_results.jsonl").read_text().splitlines():
        t = json.loads(line)
        out[t["task_id"].split("__", 1)[1]] = float(t["scores"].get("success", t["scores"].get("joint_f1", 0.0)))
    return out


def _mean(xs):
    xs = list(xs)
    return float(np.mean(xs)) if xs else None


def sign_test(wins: int, losses: int) -> float:
    n = wins + losses
    if n == 0:
        return 1.0
    k = min(wins, losses)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def boot_ci(diffs: list[float], seed: int = 0, n: int = 10_000) -> tuple[float, float]:
    g = np.asarray(diffs, float)
    if len(g) == 0:
        return (float("nan"), float("nan"))
    idx = np.random.default_rng(seed).integers(0, len(g), size=(n, len(g)))
    m = g[idx].mean(axis=1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def first_target(ep_rows: list[dict]) -> list[str]:
    for r in ep_rows:
        if r.get("outcome") in (None, "no_failures_in_batch"):
            continue
        return list(r.get("targets") or r.get("changed_components") or [])
    return []


def main() -> None:
    evals = [json.loads(x) for x in (OUT / "data/eval_done.jsonl").read_text().splitlines()]
    fms = {d: json.loads((ROOT / f"benchmark_private/data/repairbench/v2/{d}/fault_manifest.json").read_text()) for d in DOMAINS}
    gold = {d: json.loads((ROOT / f"benchmark_private/data/repairbench/v2/{d}/gold_locked.json").read_text()) for d in DOMAINS}
    succ: dict[tuple, dict[str, float]] = {}
    for e in evals:
        d = _eval_dir(e["method"], e["checkpoint"])
        if d is not None and (d / "task_results.jsonl").exists():
            succ[(e["method"], e.get("domain"), e.get("variant"), e.get("source_run"))] = _task_success(d)
    static = {(dom, v): s for (m, dom, v, _), s in succ.items() if m == "static"}
    healthy = {dom: next(v for v, m in fms[dom].items() if m["family"] == "healthy") for dom in DOMAINS}
    rows = []
    for (meth, dom, vid, src), s in sorted(succ.items(), key=lambda kv: str(kv[0])):
        if dom is None:  # hotpotqa handled in step 11
            continue
        fm = fms[dom][vid]
        flag = fm["activation_flag"]
        worlds = sorted(s)
        on = [w for w in worlds if flag and fm["kind"] not in ("control", "sham") and gold[dom][w]["flags"].get(flag)]
        off = [w for w in worlds if w not in on]
        st, hl = static.get((dom, vid), {}), static.get((dom, healthy[dom]), {})
        row = {"method": meth, "domain": dom, "variant": vid, "name": fm["mutation"], "family": fm["family"], "kind": fm["kind"],
               "role": fm["role"], "n": len(worlds), "n_on": len(on), "success": _mean(s.values()),
               "on_success": _mean(s[w] for w in on), "off_success": _mean(s[w] for w in off),
               "static_on": _mean(st[w] for w in on if w in st), "static_off": _mean(st[w] for w in off if w in st),
               "healthy_on": _mean(hl[w] for w in on if w in hl), "source_run": src}
        row["fixed"] = (None if not on or row["healthy_on"] is None else int(row["on_success"] >= row["healthy_on"] - TOL))
        row["regression"] = (None if row["static_off"] is None or row["off_success"] is None
                             else row["static_off"] - row["off_success"])
        if src:
            od = ROOT / "artifacts/optimization" / src
            summ = json.loads((od / "summary.json").read_text())
            eps = [json.loads(x) for x in (od / "episodes.jsonl").read_text().splitlines()]
            acc = [r for r in eps if r.get("outcome") == "accepted"]
            comps = set(fm["components"])
            ft = first_target(eps)
            row.update({"claude_usd": summ["costs"]["claude_usd"], "worker_task_runs": summ["costs"]["worker_task_runs"],
                        "opt_status": summ["status"], "n_accepted": len(acc),
                        "accepted_components": ";".join(sorted({c for r in acc for c in r.get("changed_components") or []})),
                        "first_target": ";".join(ft),
                        "first_target_hit": (int(bool(comps & set(ft))) if comps and ft else (0 if comps else None)),
                        "accepted_hit": (int(any(comps & set(r.get("changed_components") or []) for r in acc)) if comps else None),
                        "false_accept": int(bool(acc)) if fm["kind"] in ("control", "sham") else None})
        rows.append(row)
    (OUT / "data").mkdir(exist_ok=True)
    keys = sorted({k for r in rows for k in r})
    with open(OUT / "data/main_results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    summary = summarize(rows)
    (OUT / "data/main_summary.json").write_text(json.dumps(summary, indent=1, default=str))
    write_tables(rows, summary)
    print(json.dumps(summary["by_method_main"], indent=1, default=str))


def summarize(rows: list[dict]) -> dict:
    main = [r for r in rows if r["role"] == "main" and r["kind"] in ("node", "edge", "pair")]
    by = defaultdict(list)
    for r in main:
        by[r["method"]].append(r)
    agg = {}
    for m, rs in by.items():
        fx = [r["fixed"] for r in rs if r["fixed"] is not None]
        agg[m] = {"n_variants": len(rs), "fixed": sum(fx), "fixed_rate": _mean(fx), "on_success": _mean(r["on_success"] for r in rs if r["on_success"] is not None),
                  "locked_success": _mean(r["success"] for r in rs),
                  "regression_mean": _mean(r["regression"] for r in rs if r["regression"] is not None),
                  "first_target_hit": _mean(r["first_target_hit"] for r in rs if r.get("first_target_hit") is not None),
                  "accepted_hit": _mean(r["accepted_hit"] for r in rs if r.get("accepted_hit") is not None),
                  "claude_usd_total": sum(r.get("claude_usd") or 0 for r in rs),
                  "claude_usd_per_fix": (sum(r.get("claude_usd") or 0 for r in rs) / sum(fx)) if sum(fx) else None,
                  "worker_task_runs": sum(r.get("worker_task_runs") or 0 for r in rs)}
    key = {(r["method"], r["domain"], r["variant"]): r for r in main}
    paired = {}
    for b in sorted(by):
        if b == "agentkarma":
            continue
        common = [(key[("agentkarma", d, v)], key[(b, d, v)]) for (m, d, v) in key if m == "agentkarma" and ("agentkarma", d, v) in key and (b, d, v) in key]
        both = [(a, c) for a, c in common if a["fixed"] is not None and c["fixed"] is not None]
        wins = sum(a["fixed"] > c["fixed"] for a, c in both)
        losses = sum(a["fixed"] < c["fixed"] for a, c in both)
        diffs = [a["on_success"] - c["on_success"] for a, c in common if a["on_success"] is not None and c["on_success"] is not None]
        paired[f"agentkarma_vs_{b}"] = {"n_pairs": len(both), "ak_only_fixed": wins, "baseline_only_fixed": losses,
                                         "sign_test_p": sign_test(wins, losses), "on_success_diff_mean": _mean(diffs),
                                         "on_success_diff_ci95": boot_ci(diffs)}
    ctrl = [r for r in rows if r["kind"] in ("control", "sham") and r["method"] != "static"]
    controls = {m: {"n": len([r for r in ctrl if r["method"] == m]),
                    "false_accepts": sum(r.get("false_accept") or 0 for r in ctrl if r["method"] == m),
                    "regression_mean": _mean(r["regression"] for r in ctrl if r["method"] == m and r["regression"] is not None)}
                for m in sorted({r["method"] for r in ctrl})}
    static_main = [r for r in rows if r["method"] == "static" and r["role"] == "main" and r["kind"] in ("node", "edge", "pair")]
    return {"by_method_main": agg, "static_main_on_success": _mean(r["on_success"] for r in static_main if r["on_success"] is not None),
            "paired_vs_agentkarma": paired, "controls": controls, "tolerance": TOL}


def write_tables(rows: list[dict], s: dict) -> None:
    (OUT / "tables").mkdir(exist_ok=True)
    f = lambda x, p=2: "—" if x is None else (f"{x:.{p}f}" if isinstance(x, float) else str(x))  # noqa: E731
    order = ["agentkarma", "raw_history", "raw_history_ledger", "lowest_karma", "random"]
    lines = ["| method | variants | fixed | fixed rate | flag-on success | locked success | regression (mean) | first-target hit | accepted hit | Claude $ | $ per fix | worker tasks |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for m in order:
        a = s["by_method_main"].get(m)
        if a:
            lines.append(f"| {m} | {a['n_variants']} | {a['fixed']} | {f(a['fixed_rate'])} | {f(a['on_success'])} | {f(a['locked_success'])} | "
                         f"{f(a['regression_mean'])} | {f(a['first_target_hit'])} | {f(a['accepted_hit'])} | {f(a['claude_usd_total'])} | "
                         f"{f(a['claude_usd_per_fix'])} | {a['worker_task_runs']} |")
    lines += ["", f"Static (no repair) mean flag-on success over main faults: {f(s['static_main_on_success'])}", "",
              "| comparison | pairs | AK only fixed | baseline only fixed | sign-test p | Δ flag-on success (AK − baseline) [95% CI] |",
              "|---|---:|---:|---:|---:|---|"]
    for k, p in s["paired_vs_agentkarma"].items():
        lo, hi = p["on_success_diff_ci95"]
        lines.append(f"| {k} | {p['n_pairs']} | {p['ak_only_fixed']} | {p['baseline_only_fixed']} | {f(p['sign_test_p'], 3)} | "
                     f"{f(p['on_success_diff_mean'])} [{f(lo)}, {f(hi)}] |")
    lines += ["", "| controls: method | runs | false accepts | regression (mean) |", "|---|---:|---:|---:|"]
    lines += [f"| {m} | {c['n']} | {c['false_accepts']} | {f(c['regression_mean'])} |" for m, c in s["controls"].items()]
    (OUT / "tables/main_summary.md").write_text("\n".join(lines) + "\n")
    per = ["| domain | fault | kind | flagged locked | static on | " + " | ".join(order) + " |", "|---|---|---|---:|---:|" + "---:|" * len(order)]
    idx = {(r["method"], r["domain"], r["name"]): r for r in rows}
    for d in DOMAINS:
        for name in sorted({r["name"] for r in rows if r["domain"] == d}):
            st = idx.get(("static", d, name))
            if not st or st["role"] != "main" or st["kind"] not in ("node", "edge", "pair"):
                continue
            cells = []
            for m in order:
                r = idx.get((m, d, name))
                cells.append("—" if not r else f"{f(r['on_success'])}{'✓' if r['fixed'] else ''}")
            per.append(f"| {d} | {name} | {st['kind']} | {st['n_on']} | {f(st['on_success'])} | " + " | ".join(cells) + " |")
    (OUT / "tables/per_fault_on_success.md").write_text("\n".join(per) + "\n\n✓ = fixed (flag-on success ≥ healthy − 0.10).\n")


if __name__ == "__main__":
    main()
