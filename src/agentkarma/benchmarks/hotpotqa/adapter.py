"""HotpotQA public-task adapter (worker-facing). Contains no labels."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from agentkarma.benchmarks.base import Benchmark, assert_public
from agentkarma.runtime.schemas import TaskContext
from agentkarma.utils import repo_root, sha256_file


class HotpotQA(Benchmark):
    name = "hotpotqa"

    def __init__(self, manifest_path: Path | None = None, verify_hashes: bool = True):
        self.manifest_path = manifest_path or repo_root() / "data/manifests/hotpotqa_splits.json"
        self.manifest = json.loads(self.manifest_path.read_text())
        self.verify = verify_hashes

    @lru_cache(maxsize=8)  # noqa: B019 - small, process-lifetime cache
    def _split(self, split: str) -> dict[str, dict]:
        info = self.manifest["splits"][split]
        p = Path(info["public"])
        if self.verify and sha256_file(p) != info["public_sha256"]:
            raise RuntimeError(f"public split file hash mismatch for {split}")
        out = {}
        for line in p.read_text().splitlines():
            rec = json.loads(line)
            assert_public(rec)
            out[rec["task_id"]] = rec
        if sorted(out) != sorted(info["ids"]):
            raise RuntimeError(f"split {split} ids differ from manifest")
        return out

    def list_tasks(self, split: str) -> list[str]:
        return list(self.manifest["splits"][split]["ids"])

    def load_public_task(self, split: str, task_id: str) -> TaskContext:
        rec = self._split(split)[task_id]
        return TaskContext(task_id=task_id, benchmark="hotpotqa", group_id=task_id,
                           public={"question": rec["question"], "context": rec["context"]})

    def to_prediction(self, task: TaskContext, final_output: dict | None) -> dict:
        if not final_output:
            return {"answer": "", "sp": []}
        sp = []
        for f in final_output.get("supporting_facts", []) or []:
            if isinstance(f, dict) and "title" in f and "sent_id" in f:
                sp.append([str(f["title"]), int(f["sent_id"])])
        return {"answer": str(final_output.get("answer", "")), "sp": sp}
