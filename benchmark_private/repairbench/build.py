"""PRIVATE build of AgentRepairBench (inventory pilot). Run: python -I benchmark_private/repairbench/build.py

Writes
  data/repairbench/inventory/variants/<opaque_id>/   editable faulty/healthy workspaces (public, committed)
  data/public/repairbench/inventory/worlds_<split>.json  task environments for tools (public, no labels)
  data/manifests/repairbench_inventory.json          split/world/variant/task ids + hashes (public)
  benchmark_private/data/repairbench/inventory/gold_<split>.json  worlds + optimal solutions + flags
  benchmark_private/data/repairbench/inventory/fault_manifest.json  variant -> fault, components, ref patch
"""

import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from inventory_world import activation_flags, gen_world, solve  # noqa: E402
from mutations import MUTATIONS, PILOT_VARIANTS, apply  # noqa: E402

SALT = "akrb-inventory-v1"
SPLITS = {"dev": (100000, 12), "accept": (200000, 6), "locked": (300000, 12)}


def opaque(name):
    return "v" + hashlib.sha256(f"{SALT}:{name}".encode()).hexdigest()[:6]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def public_world(w):
    keep = ("world_id", "family", "products", "suppliers", "stock", "constraints")
    pw = {k: w[k] for k in keep}
    pw["vendors"] = [{k: v[k] for k in ("record_id", "supplier_id", "lead_time_days", "price_list")} for v in w["vendors"]]
    pw["public_task"] = {"request": w["request"], "supplier_ids": list(w["suppliers"]), "product_ids": list(w["products"])}
    return pw


def main():
    ref_ws = HERE / "reference_networks" / "inventory"
    var_root = ROOT / "data/repairbench/inventory/variants"
    pub_root = ROOT / "data/public/repairbench/inventory"
    priv_root = ROOT / "benchmark_private/data/repairbench/inventory"
    for d in (var_root, pub_root, priv_root):
        d.mkdir(parents=True, exist_ok=True)

    fault_manifest, variants = {}, {}
    for name in PILOT_VARIANTS:
        vid = opaque(name)
        dst = var_root / vid
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(ref_ws, dst, ignore=shutil.ignore_patterns("__pycache__"))
        ref_patch = apply(dst, name)
        m = MUTATIONS[name]
        fault_manifest[vid] = {"mutation": name, "family": m["family"], "components": m["components"],
                               "fault_kind": m.get("fault_kind"), "activation_flag": m["activation"],
                               "healthy": name == "healthy", "reference_patch": ref_patch}
        variants[vid] = {"files_sha256": {str(p.relative_to(dst)): sha(p) for p in sorted(dst.rglob("*")) if p.is_file()}}

    worlds_all, manifest_splits = {}, {}
    seen_hash = set()
    for split, (base, n) in SPLITS.items():
        worlds = [gen_world(base + i, f"{split}_w{i:03d}") for i in range(n)]
        gold = {}
        for w in worlds:
            h = hashlib.sha256(json.dumps({k: w[k] for k in ("stock", "vendors", "constraints")}, sort_keys=True).encode()).hexdigest()
            assert h not in seen_hash, "duplicate world across splits"
            seen_hash.add(h)
            best, opt = solve(w)
            gold[w["world_id"]] = {"world": w, "optimal_cost": best, "optimal_options": opt, "flags": activation_flags(w)}
        pub_p = pub_root / f"worlds_{split}.json"
        pub_p.write_text(json.dumps({w["world_id"]: public_world(w) for w in worlds}, sort_keys=True))
        (priv_root / f"gold_{split}.json").write_text(json.dumps(gold, sort_keys=True))
        tasks = [f"{vid}__{w['world_id']}" for vid in sorted(variants) for w in worlds]
        manifest_splits[split] = {"n_worlds": n, "world_seed_base": base, "world_ids": [w["world_id"] for w in worlds],
                                  "n_tasks": len(tasks), "task_ids": tasks, "public_worlds": str(pub_p.relative_to(ROOT)),
                                  "public_worlds_sha256": sha(pub_p), "gold_sha256": sha(priv_root / f"gold_{split}.json")}
        worlds_all[split] = worlds
    (priv_root / "fault_manifest.json").write_text(json.dumps(fault_manifest, indent=1, sort_keys=True))
    manifest = {"benchmark": "agentrepairbench", "domain": "inventory", "version": "pilot-v1",
                "variants": {vid: {"workspace": f"data/repairbench/inventory/variants/{vid}", **v} for vid, v in sorted(variants.items())},
                "splits": manifest_splits,
                "note": "variant ids are opaque; fault metadata and reference patches are evaluator-only",
                "fault_manifest_sha256": sha(priv_root / "fault_manifest.json")}
    mp = ROOT / "data/manifests/repairbench_inventory.json"
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(json.dumps(manifest, indent=1))
    print(json.dumps({s: {"worlds": v["n_worlds"], "tasks": v["n_tasks"]} for s, v in manifest_splits.items()}))
    print("variants:", sorted(variants))


if __name__ == "__main__":
    main()
