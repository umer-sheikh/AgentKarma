"""PRIVATE: diagnose failed tasks of one records run (prediction vs reference, agent statuses, validator messages).

  python -I benchmark_private/repairbench/domains/records/diag_run.py <run_id> [--split dev] [--all]
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def payload(run, ref):
    p = run / "payloads" / (ref.split(":", 1)[1] + ".json")
    return json.loads(p.read_text()) if p.exists() else None


def main():
    run = ROOT / "artifacts/runs" / sys.argv[1]
    split = sys.argv[sys.argv.index("--split") + 1] if "--split" in sys.argv else "dev"
    gold = json.loads((ROOT / f"benchmark_private/data/repairbench/v2/records/gold_{split}.json").read_text())
    for line in (run / "task_results.jsonl").read_text().splitlines():
        t = json.loads(line)
        if t["scores"]["success"] == 1.0 and "--all" not in sys.argv:
            continue
        wid = t["task_id"].split("__", 1)[1]
        g = gold[wid]
        print("=" * 100)
        print(t["task_id"], "status", t["status"], "scores", t["scores"])
        print("  flags:", {k: v for k, v in g["flags"].items() if v is True and k != "always"})
        ref = {r["canonical_id"]: r for r in g["reference"]}
        pred = {r.get("canonical_id"): r for r in (t["prediction"].get("records") or [])}
        for cid in sorted(set(ref) | set(pred)):
            a, b = ref.get(cid), pred.get(cid)
            if a != b:
                print(f"  {cid}: ref={a}\n  {' ' * len(cid)}  pred={b}")
        evs = [json.loads(x) for x in (run / t["trace_ref"]).read_text().splitlines()]
        for e in evs:
            if e["kind"] == "validation" and e["status"] == "fail":
                print(f"  VALIDATION {e.get('agent_id')} {e['info']}")
            if e["kind"] == "agent_output" and e["status"] != "ok":
                print(f"  OUTPUT {e.get('agent_id')} {e['status']} {e['info']}")
            if e["kind"] == "message_dropped":
                print(f"  DROPPED {e['component_id']} {e['info']}")


if __name__ == "__main__":
    main()
