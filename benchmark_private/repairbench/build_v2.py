"""PRIVATE build of AgentRepairBench v2 (one domain per call). Run with `python -I`.

  python -I benchmark_private/repairbench/build_v2.py --domain D --phase cal          # variants + cal_L<k> worlds
  python -I benchmark_private/repairbench/build_v2.py --domain D --phase dev --level N # provisional dev worlds (development)
  python -I benchmark_private/repairbench/build_v2.py --domain D --phase final        # dev/accept/locked at the frozen level

Writes (domain D):
  data/repairbench/v2/D/variants/<opaque_id>/            editable workspaces (public, committed)
  data/public/repairbench/v2/D/worlds_<split>.json        tool environments + public task (no labels)
  data/manifests/repairbench_v2_D.json                    split/world/variant/task ids + hashes (public)
  benchmark_private/data/repairbench/v2/D/gold_<split>.json, fault_manifest.json   (evaluator-only)
"""

import argparse
import hashlib
import importlib.util
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REVEALING = ("fault", "bug", "mutat", "inject", "wrong", "drop", "broken", "healthy", "sham", "truncat", "stale", "heldout")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _yaml_scalar_config():
    """Tiny reader for configs/benchmarks/arb2.yaml (python -I: no third-party yaml). Returns dict."""
    cfg = {"splits": {}, "level": {}, "calibration": {}}
    section = None
    for raw in (ROOT / "configs/benchmarks/arb2.yaml").read_text().splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if not line.startswith(" "):
            key, _, val = line.partition(":")
            section = key.strip()
            if val.strip():
                cfg[section] = val.strip().strip('"')
            continue
        key, _, val = line.strip().partition(":")
        val = val.strip()
        if section in ("splits",):
            a, b = val.strip("[]").split(",")
            cfg["splits"][key] = (int(a), int(b))
        elif section == "level":
            cfg["level"][key] = None if val in ("null", "") else int(val)
        elif section == "calibration":
            if val.startswith("["):
                cfg["calibration"][key] = [int(x) for x in val.strip("[]").split(",")]
            elif val.lstrip("-").isdigit():
                cfg["calibration"][key] = int(val)
            else:
                cfg["calibration"][key] = val.strip('"')
    return cfg


def opaque(domain, name):
    return "v" + hashlib.sha256(f"akrb2-{domain}:{name}".encode()).hexdigest()[:6]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def apply_mutation(ws_dir, m, name):
    ref = {}
    for rel, old, new in m["edits"]:
        p = Path(ws_dir) / rel
        text = p.read_text()
        if text.count(old) != 1:
            raise AssertionError(f"mutation {name}: pattern must occur exactly once in {rel}: {old[:60]!r}")
        ref.setdefault(rel, text)
        p.write_text(text.replace(old, new))
    return ref


def build_variants(domain, dmod_dir, mut):
    ref_ws = dmod_dir / "reference_network"
    var_root = ROOT / "data/repairbench/v2" / domain / "variants"
    var_root.mkdir(parents=True, exist_ok=True)
    fault_manifest, variants = {}, {}
    assert len(mut.VARIANTS) == len(set(mut.VARIANTS))
    for name in mut.VARIANTS:
        m = mut.MUTATIONS[name]
        vid = opaque(domain, name)
        dst = var_root / vid
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(ref_ws, dst, ignore=shutil.ignore_patterns("__pycache__"))
        ref_patch = apply_mutation(dst, m, name)
        for p in dst.rglob("*"):
            if p.is_file():
                low = p.read_text().lower()
                bad = [t for t in REVEALING if t in low]
                if bad:
                    raise AssertionError(f"variant {name}: revealing token(s) {bad} in {p.relative_to(dst)}")
        fault_manifest[vid] = {"mutation": name, "family": m["family"], "kind": m["kind"], "role": m.get("role", "main"),
                               "components": m["components"], "activation_flag": m.get("activation"),
                               "notes": m.get("notes", ""), "healthy": m["kind"] == "control",
                               "reference_patch": ref_patch}
        variants[vid] = {"files_sha256": {str(p.relative_to(dst)): sha(p) for p in sorted(dst.rglob("*")) if p.is_file()}}
    # remove stale variant dirs from earlier builds
    for d in var_root.iterdir():
        if d.is_dir() and d.name not in variants:
            shutil.rmtree(d)
    return fault_manifest, variants


def build_split(domain, world, split, seeds, level, variants, seen):
    pub_root = ROOT / "data/public/repairbench/v2" / domain
    priv_root = ROOT / "benchmark_private/data/repairbench/v2" / domain
    pub_root.mkdir(parents=True, exist_ok=True)
    priv_root.mkdir(parents=True, exist_ok=True)
    worlds = [world.gen_world(s, f"{split}_w{i:03d}", level) for i, s in enumerate(seeds)]
    gold = {}
    for w in worlds:
        h = world.world_hash(w)
        assert h not in seen, f"duplicate world content across splits ({w['world_id']})"
        seen.add(h)
        gold[w["world_id"]] = {"world": w, "reference": world.solve(w), "flags": world.activation_flags(w), "level": level}
    pub_p = pub_root / f"worlds_{split}.json"
    pub_p.write_text(json.dumps({w["world_id"]: world.public_world(w) for w in worlds}, sort_keys=True))
    gp = priv_root / f"gold_{split}.json"
    gp.write_text(json.dumps(gold, sort_keys=True, default=str))
    tasks = [f"{vid}__{w['world_id']}" for vid in sorted(variants) for w in worlds]
    return {"n_worlds": len(worlds), "level": level, "world_seeds": list(seeds), "world_ids": [w["world_id"] for w in worlds],
            "n_tasks": len(tasks), "task_ids": tasks, "public_worlds": str(pub_p.relative_to(ROOT)),
            "public_worlds_sha256": sha(pub_p), "gold_sha256": sha(gp)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", required=True)
    ap.add_argument("--phase", required=True, choices=["cal", "dev", "final"])
    ap.add_argument("--level", type=int, default=None)
    a = ap.parse_args()
    cfg = _yaml_scalar_config()
    d = a.domain
    ddir = HERE / "domains" / d
    world = _load(f"arb2_world_{d}", ddir / "world.py")
    mut = _load(f"arb2_mut_{d}", ddir / "mutations.py")
    assert world.DOMAIN == d and world.METRIC_KEYS[0] == "success"
    fm, variants = build_variants(d, ddir, mut)
    priv_root = ROOT / "benchmark_private/data/repairbench/v2" / d
    priv_root.mkdir(parents=True, exist_ok=True)
    (priv_root / "fault_manifest.json").write_text(json.dumps(fm, indent=1, sort_keys=True))
    mp = ROOT / f"data/manifests/repairbench_v2_{d}.json"
    old = json.loads(mp.read_text()) if mp.exists() else {}
    splits = dict(old.get("splits", {}))
    seen = set()
    if a.phase == "cal":
        c = cfg["calibration"]
        for lv in c["levels"]:
            base = c["seed_base"] + 1000 * lv
            splits[f"cal_L{lv}"] = build_split(d, world, f"cal_L{lv}", range(base, base + c["worlds_per_level"]), lv, variants, seen)
    elif a.phase == "dev":
        assert a.level is not None, "--phase dev needs --level"
        base, n = cfg["splits"]["dev"]
        splits["dev"] = build_split(d, world, "dev", range(base, base + n), a.level, variants, seen) | {"provisional": True}
        splits.pop("accept", None)
        splits.pop("locked", None)
    else:
        lv = cfg["level"].get(d)
        assert lv is not None, f"level for {d} not frozen in configs/benchmarks/arb2.yaml (run calibration first)"
        assert a.level in (None, lv), "--level disagrees with the frozen level"
        for s in ("dev", "accept", "locked"):
            base, n = cfg["splits"][s]
            splits[s] = build_split(d, world, s, range(base, base + n), lv, variants, seen)
    manifest = {"benchmark": "agentrepairbench", "version": cfg.get("version", "v2"), "domain": d,
                "bench_name": f"arb2_{d}", "prediction_keys": list(world.PREDICTION_KEYS), "metric_keys": list(world.METRIC_KEYS),
                "levels": {str(k): v for k, v in world.LEVELS.items()},
                "variants": {vid: {"workspace": f"data/repairbench/v2/{d}/variants/{vid}", **v} for vid, v in sorted(variants.items())},
                "splits": splits,
                "note": "variant ids are opaque; fault metadata and reference patches are evaluator-only",
                "fault_manifest_sha256": sha(priv_root / "fault_manifest.json")}
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(json.dumps(manifest, indent=1))
    print(json.dumps({s: {"worlds": v["n_worlds"], "level": v["level"], "tasks": v["n_tasks"]} for s, v in splits.items()}))
    print("variants:", sorted(variants))


if __name__ == "__main__":
    main()
