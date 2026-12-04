"""PRIVATE: per-variant dev success vs activation flag for scheduling runs (reads run folders + gold flags).

  python -I benchmark_private/repairbench/domains/scheduling/analyze_dev.py <summary.jsonl> [...]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
PRIV = ROOT / "benchmark_private/data/repairbench/v2/scheduling"


def main(paths):
    fm = json.loads((PRIV / "fault_manifest.json").read_text())
    gold = json.loads((PRIV / "gold_dev.json").read_text())
    rows = {}
    for p in paths:
        for line in Path(p).read_text().splitlines():
            r = json.loads(line)
            rows[r["variant"]] = r  # last row per variant wins
    order = ["healthy", "sham_refactor", "sham_prompt", "serialization_drop", "wrong_field_mapping",
             "context_truncation", "stale_memory_selection", "missing_verification_predicate",
             "wrong_routing_condition", "interacting_pair_a", "interacting_pair_b", "multi_repair",
             "heldout_boundary", "heldout_ordering"]
    by_name = {m["mutation"]: v for v, m in fm.items()}
    print("| variant | component(s) | flag | n | success | flag on: success | flag off: success | non-ok |")
    print("|---|---|---|---:|---:|---:|---:|---:|")
    for name in order:
        vid = by_name[name]
        if vid not in rows:
            continue
        run = ROOT / "artifacts/runs" / rows[vid]["run_id"] / "task_results.jsonl"
        res = [json.loads(x) for x in run.read_text().splitlines()]
        res = {r["task_id"].split("__")[1]: r for r in res}
        flag = fm[vid]["activation_flag"]
        on = [r["scores"]["success"] for w, r in res.items() if flag and gold[w]["flags"][flag]]
        off = [r["scores"]["success"] for w, r in res.items() if not (flag and gold[w]["flags"][flag])]
        allv = [r["scores"]["success"] for r in res.values()]
        nonok = sum(r["status"] != "ok" for r in res.values())
        f = lambda v: f"{sum(v):.0f}/{len(v)}" if v else "-"  # noqa: E731
        print(f"| {name} | {', '.join(fm[vid]['components']) or '-'} | {flag or '-'} | {len(allv)} | "
              f"{sum(allv) / len(allv):.2f} | {f(on)} | {f(off)} | {nonok} |")


if __name__ == "__main__":
    main(sys.argv[1:])
