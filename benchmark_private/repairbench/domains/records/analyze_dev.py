"""PRIVATE: per-variant success vs activation flag for records arb2 runs (evaluator-side analysis).

  python -I benchmark_private/repairbench/domains/records/analyze_dev.py <results.jsonl> [more.jsonl ...] [--split dev]
Reads artifacts/runs/<run_id>/task_results.jsonl for each row and the private gold flags.
"""

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
PRIV = ROOT / "benchmark_private/data/repairbench/v2/records"


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    split = "dev"
    if "--split" in sys.argv:
        split = sys.argv[sys.argv.index("--split") + 1]
        args = [a for a in args if a != split]
    fm = json.loads((PRIV / "fault_manifest.json").read_text())
    gold = json.loads((PRIV / f"gold_{split}.json").read_text())
    rows = [json.loads(line) for p in args for line in Path(p).read_text().splitlines() if line.strip()]
    order = ["healthy", "sham_refactor", "sham_prompt", "serialization_drop", "wrong_field_mapping", "context_truncation",
             "stale_memory_selection", "missing_verification_predicate", "wrong_routing_condition", "interacting_pair_a",
             "interacting_pair_b", "multi_repair", "heldout_boundary", "heldout_ordering"]
    res = {}
    for r in rows:
        name = fm[r["variant"]]["mutation"]
        tr = ROOT / "artifacts/runs" / r["run_id"] / "task_results.jsonl"
        res[name] = (r, [json.loads(x) for x in tr.read_text().splitlines()])
    print(f"{'variant':32s} {'n':>3s} {'succ':>6s} {'flag_on':>10s} {'flag_off':>10s}  non_ok  errors")
    for name in order:
        if name not in res:
            continue
        r, trs = res[name]
        flag = fm[r["variant"]]["activation_flag"]
        on, off = [], []
        for t in trs:
            wid = t["task_id"].split("__", 1)[1]
            f = gold[wid]["flags"].get(flag, False) if flag else False
            (on if f else off).append(t["scores"]["success"])
        errs = Counter(t["error_type"] for t in trs if t["error_type"])
        n = len(trs)
        s = sum(t["scores"]["success"] for t in trs) / n
        fmt = lambda v: f"{int(sum(v))}/{len(v)}" if v else "-"  # noqa: E731
        print(f"{name:32s} {n:3d} {s:6.2f} {fmt(on):>10s} {fmt(off):>10s}  {r['non_ok']:5d}  {dict(errs)}")


if __name__ == "__main__":
    main()
