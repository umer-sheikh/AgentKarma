"""PRIVATE: per-variant success on a split, split by each variant's activation flag (evaluator-side analysis).

  python -I benchmark_private/repairbench/domains/inventory/analyze_dev.py <summary.jsonl> [--split dev] [--detail]

<summary.jsonl> = rows written by scripts/experiments/arb2_run.py --out (one per variant x seed).
"""

import argparse
import collections
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
PRIV = ROOT / "benchmark_private/data/repairbench/v2/inventory"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("summary", nargs="+")
    ap.add_argument("--split", default="dev")
    ap.add_argument("--detail", action="store_true")
    a = ap.parse_args()
    fm = json.loads((PRIV / "fault_manifest.json").read_text())
    gold = json.loads((PRIV / f"gold_{a.split}.json").read_text())
    order = {"healthy": 0}
    rows = []
    for s in a.summary:
        rows += [json.loads(x) for x in Path(s).read_text().splitlines() if x.strip()]
    res = collections.defaultdict(dict)  # mutation -> wid -> (success, status, err)
    for r in rows:
        name = fm[r["variant"]]["mutation"]
        for line in (ROOT / "artifacts/runs" / r["run_id"] / "task_results.jsonl").read_text().splitlines():
            t = json.loads(line)
            res[name][t["group_id"]] = (float(t["scores"].get("success", 0.0)), t["status"], t.get("error_type"))
    healthy = res.get("healthy", {})
    names = sorted(res, key=lambda n: (order.get(n, 1), [fm[v]["mutation"] for v in sorted(fm)].index(n)))
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("m", Path(__file__).parent / "mutations.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        names = [n for n in m.VARIANTS if n in res]
    except Exception:  # noqa: BLE001
        pass
    print(f"{'variant':32s} {'n':>3s} {'succ':>6s} {'healthy':>7s} | flag {'on':>9s} {'off':>9s} | H on")
    for n in names:
        meta = next(v for v in fm.values() if v["mutation"] == n)
        flag = meta["activation_flag"]
        d = res[n]
        succ = sum(x[0] for x in d.values())
        hs = sum(healthy[w][0] for w in d if w in healthy)
        on = [w for w in d if flag and gold[w]["flags"].get(flag)]
        off = [w for w in d if not (flag and gold[w]["flags"].get(flag))]
        on_s = f"{sum(d[w][0] for w in on):.0f}/{len(on)}" if flag else "-"
        off_s = f"{sum(d[w][0] for w in off):.0f}/{len(off)}" if flag else "-"
        h_on = f"{sum(healthy[w][0] for w in on if w in healthy):.0f}/{len([w for w in on if w in healthy])}" if flag else "-"
        print(f"{n:32s} {len(d):3d} {succ / max(1, len(d)):6.2f} {hs / max(1, len(d)):7.2f} | {str(flag)[:22]:22s} "
              f"{on_s:>5s} {off_s:>5s} | {h_on}")
        if a.detail:
            for w in sorted(d):
                fl = gold[w]["flags"].get(flag) if flag else None
                print(f"    {w} succ={d[w][0]:.0f} status={d[w][1]} flag={fl} healthy={healthy.get(w, ('-',))[0]}")


if __name__ == "__main__":
    main()
