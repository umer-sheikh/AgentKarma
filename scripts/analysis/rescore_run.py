"""Re-score saved predictions of a run with the *current* evaluator (no re-execution).

Writes <run>/task_results.rescored_<tag>.jsonl and <run>/metrics.rescored_<tag>.csv; the original
task_results.jsonl / metrics.csv are left untouched. Usage: rescore_run.py RUN_ID --tag v2
"""

import argparse
import csv
import json

from agentkarma.evaluation.client import EvaluatorClient
from agentkarma.evaluation.statistics import bootstrap_ci
from agentkarma.utils import repo_root


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_ids", nargs="+")
    ap.add_argument("--tag", required=True)
    a = ap.parse_args()
    with EvaluatorClient() as ev:
        for rid in a.run_ids:
            d = repo_root() / "artifacts/runs" / rid
            man = json.loads((d / "run_manifest.json").read_text())
            rows = [json.loads(x) for x in (d / "task_results.jsonl").read_text().splitlines()]
            out = []
            for r in rows:
                s = ev.score(man["benchmark"], man["split"], r["task_id"], r["prediction"])
                out.append({**r, "scores": s, "rescored_tag": a.tag})
            with open(d / f"task_results.rescored_{a.tag}.jsonl", "w") as f:
                for r in out:
                    f.write(json.dumps(r) + "\n")
            keys = [k for k in out[0]["scores"] if isinstance(out[0]["scores"][k], (int, float)) and k != "cost_gap"]
            with open(d / f"metrics.rescored_{a.tag}.csv", "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["metric", "value", "ci_low", "ci_high", "n", "run_id", "rescored_tag"])
                for k in keys:
                    m, lo, hi = bootstrap_ci([r["scores"][k] for r in out])
                    w.writerow([k, m, lo, hi, len(out), rid, a.tag])
            print(rid, " ".join(f"{k}={sum(r['scores'][k] for r in out) / len(out):.3f}" for k in keys))


if __name__ == "__main__":
    main()
