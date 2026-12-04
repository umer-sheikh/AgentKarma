"""PRIVATE (step 12, E5): 0/A/B/AB factorial for the 6 interacting pairs on the locked split.

The conditions use engineer-written repairs, not Claude, and run on the deploy path with no API key:
- 0 = the static pair variant (both faults);
- A = fault-1 half repaired (only fault-2 edits applied to the healthy network);
- B = fault-2 half repaired;
- AB = the healthy network.

0 and AB come from the main matrix's static evaluations. This script builds and evaluates A and B
(12 workspaces, 15 locked worlds each).

  PYTHONNOUSERSITE=1 .venv/bin/python benchmark_private/repairbench/pair_factorial.py [--dry-run]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "experiments/steps/12_ablations_interaction"
WS = ROOT / "artifacts/factorial_ws"
DOMAINS = ("inventory", "scheduling", "records")
# edit-index groups per half (fault component); inventory pair_a's verifier half = prompt + validator edits
HALVES = {("inventory", "interacting_pair_a"): [[0], [1, 2]]}


def _mut(d):
    spec = importlib.util.spec_from_file_location(f"mut_{d}", ROOT / f"benchmark_private/repairbench/domains/{d}/mutations.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def build() -> list[dict]:
    items = []
    for d in DOMAINS:
        M = _mut(d)
        fm = json.loads((ROOT / f"benchmark_private/data/repairbench/v2/{d}/fault_manifest.json").read_text())
        vid = {m["mutation"]: v for v, m in fm.items()}
        for pair in ("interacting_pair_a", "interacting_pair_b"):
            edits = M.MUTATIONS[pair]["edits"]
            halves = HALVES.get((d, pair), [[i] for i in range(len(edits))])
            assert len(halves) == 2 and sorted(i for h in halves for i in h) == list(range(len(edits)))
            for k in range(len(halves)):
                # condition "repair half k" = keep only the OTHER half's fault edits
                fault_edits = [edits[i] for h_i, h in enumerate(halves) if h_i != k for i in h]
                name = f"{d}_{pair}_repair{'AB'[k]}"
                dst = WS / name
                if dst.exists():
                    shutil.rmtree(dst)
                shutil.copytree(ROOT / f"benchmark_private/repairbench/domains/{d}/reference_network", dst,
                                ignore=shutil.ignore_patterns("__pycache__"))
                for rel, old, new in fault_edits:
                    p = dst / rel
                    assert p.read_text().count(old) == 1, (name, rel, old[:50])
                    p.write_text(p.read_text().replace(old, new))
                items.append({"name": name, "domain": d, "pair": pair, "variant": vid[pair], "condition": "AB"[k],
                              "repaired_component": M.MUTATIONS[pair]["components"][k], "ws": str(dst)})
    return items


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--concurrency", type=int, default=8)
    a = ap.parse_args()
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from agentkarma.evaluation.deploy import freeze

    items = build()
    (OUT / "data").mkdir(parents=True, exist_ok=True)
    (OUT / "logs").mkdir(parents=True, exist_ok=True)
    done_p = OUT / "data/factorial_done.jsonl"
    done = {json.loads(x)["name"] for x in done_p.read_text().splitlines()} if done_p.exists() else set()
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"} | {"PYTHONNOUSERSITE": "1"}
    for it in items:
        m = freeze(Path(it["ws"]), label=f"factorial_{it['name']}", source={"factorial": it["name"]})
        it["checkpoint"] = m["checkpoint_id"]
        print(it["name"], it["checkpoint"], flush=True)
        if a.dry_run or it["name"] in done:
            continue
        cmd = [str(ROOT / ".venv/bin/agentkarma"), "evaluate", "--checkpoint", it["checkpoint"], "--benchmark", "arb2",
               "--domain", it["domain"], "--variant", it["variant"], "--split", "locked", "--no-critic",
               "--experiment", "E12factorial", "--method", f"repair{it['condition']}", "--seed", "11",
               "--concurrency", str(a.concurrency)]
        with open(OUT / "logs" / f"factorial_{it['name']}.log", "a") as f:
            rc = subprocess.call(cmd, stdout=f, stderr=subprocess.STDOUT, env=env, cwd=ROOT)
        if rc == 0:
            with open(done_p, "a") as f:
                f.write(json.dumps(it) + "\n")
        print(it["name"], "rc", rc, flush=True)


if __name__ == "__main__":
    main()
