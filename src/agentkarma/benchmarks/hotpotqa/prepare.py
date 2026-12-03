"""Deterministic HotpotQA split preparation (public tasks + private gold + hashed manifest).

Source: HF mirror `hotpotqa/hotpot_qa` (distractor) at a pinned revision, converted to the official
JSON layout (D013). Splits (seed fixed, partitioned once, upfront):
  pilot  50 train  | opt 200 train | accept 100 train   (train pools: level=hard only, D015)
  locked 300 dev   (official dev distractor = "validation"; called *sampled official dev*, never "test")
All pools are stratified by question type in the dev proportions.
"""

from __future__ import annotations

import json
import random
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq

from agentkarma.benchmarks.base import assert_public
from agentkarma.utils import repo_root, sha256_file, sha256_obj

SEED = 20261204
COUNTS = {"pilot": 50, "opt": 200, "accept": 100}
LOCKED = 300


def _rows(path: Path) -> list[dict]:
    return pq.read_table(path).to_pylist()


def _official(r: dict) -> dict:
    return {
        "_id": r["id"], "question": r["question"], "answer": r["answer"], "type": r["type"], "level": r["level"],
        "supporting_facts": [[t, int(i)] for t, i in zip(r["supporting_facts"]["title"], r["supporting_facts"]["sent_id"], strict=True)],
        "context": [[t, list(s)] for t, s in zip(r["context"]["title"], r["context"]["sentences"], strict=True)],
    }


def _public(o: dict) -> dict:
    rec = {"task_id": o["_id"], "question": o["question"],
           "context": [{"title": t, "sentences": s} for t, s in o["context"]]}
    assert_public(rec)
    return rec


def _alloc(total: int, props: dict[str, float]) -> dict[str, int]:
    raw = {k: total * v for k, v in props.items()}
    out = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - out[k], reverse=True)[: total - sum(out.values())]:
        out[k] += 1
    return out


def prepare(src_dir: Path, public_dir: Path, private_dir: Path, manifest_path: Path, hf_revision: str) -> dict:
    dev = [_official(r) for r in _rows(src_dir / "distractor/validation-00000-of-00001.parquet")]
    train = []
    for f in sorted((src_dir / "distractor").glob("train-*.parquet")):
        train += [_official(r) for r in _rows(f) if r["level"] == "hard"]
    by_type_dev: dict[str, list[dict]] = defaultdict(list)
    for o in dev:
        by_type_dev[o["type"]].append(o)
    props = {t: len(v) / len(dev) for t, v in sorted(by_type_dev.items())}
    rng = random.Random(SEED)

    splits: dict[str, list[dict]] = {}
    # train pools: one shuffled order per type, then consecutive disjoint slices
    by_type_train: dict[str, list[dict]] = defaultdict(list)
    for o in sorted(train, key=lambda o: o["_id"]):
        by_type_train[o["type"]].append(o)
    for t in by_type_train:
        rng.shuffle(by_type_train[t])
    cursor = {t: 0 for t in by_type_train}
    for name, n in COUNTS.items():
        quota = _alloc(n, props)
        items = []
        for t, q in sorted(quota.items()):
            items += by_type_train[t][cursor[t]: cursor[t] + q]
            cursor[t] += q
        splits[name] = sorted(items, key=lambda o: o["_id"])
    quota = _alloc(LOCKED, props)
    locked = []
    for t, q in sorted(quota.items()):
        pool = sorted(by_type_dev[t], key=lambda o: o["_id"])
        rng.shuffle(pool)
        locked += pool[:q]
    splits["locked"] = sorted(locked, key=lambda o: o["_id"])

    ids = {k: [o["_id"] for o in v] for k, v in splits.items()}
    allids = [i for v in ids.values() for i in v]
    assert len(allids) == len(set(allids)), "splits are not disjoint"
    # questions must also be disjoint (guards against duplicated questions across train/dev)
    qs = [o["question"].strip().lower() for v in splits.values() for o in v]
    assert len(qs) == len(set(qs)), "duplicate question text across splits"

    public_dir.mkdir(parents=True, exist_ok=True)
    private_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    for name, items in splits.items():
        pub = public_dir / f"{name}.jsonl"
        with open(pub, "w") as f:
            for o in items:
                f.write(json.dumps(_public(o), ensure_ascii=False) + "\n")
        gold = private_dir / f"gold_{name}.json"
        gold.write_text(json.dumps(items, ensure_ascii=False))
        files[name] = {"public": str(pub), "public_sha256": sha256_file(pub), "gold_sha256": sha256_file(gold)}
    manifest = {
        "benchmark": "hotpotqa_distractor",
        "source": {"hf_dataset": "hotpotqa/hotpot_qa", "config": "distractor", "revision": hf_revision,
                   "official_scorer": "hotpotqa/hotpot@3635853 hot_evaluate_v1.py",
                   "license": "CC BY-SA 4.0 (data), Apache-2.0 (scorer)"},
        "seed": SEED,
        "method": "train pools from level=hard only; stratified by type with dev proportions; disjoint by id and question text",
        "dev_type_proportions": props,
        "splits": {k: {"n": len(v), "source_split": "validation" if k == "locked" else "train",
                       "by_type": {t: sum(o["type"] == t for o in v) for t in props},
                       "ids_sha256": sha256_obj(sorted(ids[k])), "ids": ids[k], **files[k]}
                   for k, v in splits.items()},
        "locked_name": "sampled official dev (distractor), NOT the official test set",
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=1))
    return manifest


def default_paths() -> dict[str, Path]:
    r = repo_root()
    return {"src": r / "data/public/hotpotqa", "public": r / "data/public/hotpotqa/public",
            "private": r / "benchmark_private/data/hotpotqa", "manifest": r / "data/manifests/hotpotqa_splits.json"}
