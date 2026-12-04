"""PRIVATE analysis: per-variant success on the final v2 dev split, split by the fault's activation flag.

  python benchmark_private/analysis/arb2_activation.py
    -> experiments/steps/04b_benchmark_complete/tables/final_dev_activation.md (+ data/final_dev_activation.json)

Reads every `data/final_dev_<domain>*.jsonl` summary (one row per variant run). Runs of variants that are no
longer in the current fault manifest (replaced during step 04b) are listed separately as superseded.
The flag-count column gives the number of worlds with the variant's activation flag on in dev/accept/locked.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "experiments/steps/04b_benchmark_complete"
ORDER = ["healthy", "sham_refactor", "sham_prompt", "serialization_drop", "wrong_field_mapping", "context_truncation",
         "stale_memory_selection", "missing_verification_predicate", "wrong_routing_condition", "interacting_pair_a",
         "interacting_pair_b", "multi_repair", "heldout_boundary", "heldout_ordering", "heldout_rounding"]


def _fmt(c):
    return f"{int(c[0])}/{c[1]}" if c[1] else "—"


def main():
    lines = ["| domain | variant (family) | kind | role | component(s) | flag | flagged worlds dev/accept/locked | "
             "dev success | flag on | flag off | non-ok |",
             "|---|---|---|---|---|---|---|---:|---:|---:|---:|"]
    rows_out, superseded = [], []
    for d in ("inventory", "scheduling", "records"):
        files = sorted((OUT / "data").glob(f"final_dev_{d}*.jsonl"))
        if not files:
            continue
        priv = ROOT / f"benchmark_private/data/repairbench/v2/{d}"
        fm = json.loads((priv / "fault_manifest.json").read_text())
        gold = {s: json.loads((priv / f"gold_{s}.json").read_text()) for s in ("dev", "accept", "locked")}
        runs = [json.loads(x) for p in files for x in p.read_text().splitlines()]
        for r in runs:
            results = [json.loads(x) for x in
                       (ROOT / "artifacts/runs" / r["run_id"] / "task_results.jsonl").read_text().splitlines()]
            if r["variant"] not in fm:
                superseded.append({"domain": d, "variant_id": r["variant"], "run_id": r["run_id"], "n": len(results),
                                   "success": sum(float(t["scores"]["success"]) for t in results) / len(results),
                                   "non_ok": sum(t.get("status") != "ok" for t in results)})
                continue
            m = fm[r["variant"]]
            flag = m["activation_flag"]
            on, off, nonok = [0, 0], [0, 0], 0
            for t in results:
                wid = t["task_id"].split("__", 1)[1]
                nonok += t.get("status") != "ok"
                tgt = on if (flag and gold["dev"][wid]["flags"].get(flag)) else off
                tgt[0] += float(t["scores"]["success"])
                tgt[1] += 1
            counts = {s: (sum(bool(e["flags"].get(flag)) for e in g.values()) if flag else None) for s, g in gold.items()}
            n = on[1] + off[1]
            rows_out.append({"domain": d, "variant_id": r["variant"], "mutation": m["mutation"], "family": m["family"],
                             "kind": m["kind"], "role": m["role"], "components": m["components"], "flag": flag,
                             "flag_counts": counts, "success": (on[0] + off[0]) / n, "on": on, "off": off,
                             "non_ok": nonok, "run_id": r["run_id"], "n": n})
    rows_out.sort(key=lambda x: (x["domain"], ORDER.index(x["mutation"]) if x["mutation"] in ORDER else 99))
    for x in rows_out:
        fc = "—" if x["flag_counts"]["dev"] is None else "/".join(str(x["flag_counts"][s]) for s in ("dev", "accept", "locked"))
        lines.append(f"| {x['domain']} | {x['mutation']} ({x['family']}) | {x['kind']} | {x['role']} | "
                     f"{', '.join(x['components']) or '—'} | {x['flag'] or '—'} | {fc} | {x['success']:.2f} | "
                     f"{_fmt(x['on'])} | {_fmt(x['off'])} | {x['non_ok']} |")
    if superseded:
        lines += ["", "Superseded variants (replaced during step 04b; not part of the released benchmark):", "",
                  "| domain | variant id | run | dev success | non-ok |", "|---|---|---|---:|---:|"]
        lines += [f"| {s['domain']} | {s['variant_id']} | `{s['run_id']}` | {s['success']:.2f} | {s['non_ok']} |"
                  for s in superseded]
    (OUT / "tables").mkdir(exist_ok=True)
    (OUT / "tables/final_dev_activation.md").write_text("\n".join(lines) + "\n")
    (OUT / "data/final_dev_activation.json").write_text(json.dumps({"rows": rows_out, "superseded": superseded}, indent=1))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
