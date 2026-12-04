"""Build one-off single-fault workspaces for the interacting pairs and check them with the oracle worker."""

import asyncio
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import oracle as O

D = O.D
M = O.M
W = O.W
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
singles = {}
for pair in ("interacting_pair_a", "interacting_pair_b"):
    for k, e in zip(("producer", "consumer"), M.MUTATIONS[pair]["edits"], strict=True):
        singles[f"{pair}_{k}_only"] = [e]
for name, edits in singles.items():
    d = OUT / name
    if d.exists():
        shutil.rmtree(d)
    shutil.copytree(D / "reference_network", d)
    M.MUTATIONS[name] = {"edits": edits}
    M.apply(d, name)
gold = json.loads(Path("benchmark_private/data/repairbench/v2/scheduling/gold_dev.json").read_text())
worlds = [gold[k]["world"] for k in sorted(gold)]
for name in list(singles) + ["interacting_pair_a", "interacting_pair_b", "healthy"]:
    ws = O.ws_for(name, OUT) if name in M.VARIANTS else O.Workspace(OUT / name)
    succ = [asyncio.run(O.run_one(ws, w))[0] for w in worlds]
    print(
        f"{name:40s} oracle success {sum(succ):.0f}/{len(worlds)}  fails={[i for i, s in enumerate(succ) if s == 0]}"
    )
