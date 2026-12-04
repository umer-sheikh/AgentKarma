"""AgentRepairBench v2 public adapter (any domain). Exposes tasks, tools and variant workspaces only."""

from __future__ import annotations

import copy
import importlib
import json
from functools import lru_cache
from pathlib import Path

from agentkarma.benchmarks.base import Benchmark, assert_public
from agentkarma.runtime.schemas import TaskContext
from agentkarma.runtime.tools import ToolRegistry
from agentkarma.utils import repo_root, sha256_file

DOMAINS = ("inventory", "scheduling", "records")


class RepairBenchV2(Benchmark):
    primary_metric = "success"
    scoring_version = "arb2"

    def __init__(self, domain: str, manifest_path: Path | None = None):
        assert domain in DOMAINS, domain
        self.domain = domain
        self.name = f"arb2_{domain}"
        self.manifest_path = manifest_path or repo_root() / f"data/manifests/repairbench_v2_{domain}.json"
        self.manifest = json.loads(self.manifest_path.read_text())
        self.metric_keys = tuple(self.manifest["metric_keys"])
        self.prediction_keys = tuple(self.manifest["prediction_keys"])
        self._tools = importlib.import_module(f"agentkarma.benchmarks.repairbench.tools_{domain}")
        self._split_of: dict[str, str] = {}

    @lru_cache(maxsize=16)  # noqa: B019
    def _worlds(self, split: str) -> dict[str, dict]:
        info = self.manifest["splits"][split]
        p = repo_root() / info["public_worlds"]
        if sha256_file(p) != info["public_worlds_sha256"]:
            raise RuntimeError(f"world file hash mismatch for {self.name}/{split}")
        return json.loads(p.read_text())

    def split_content_hash(self, split: str) -> str:
        info = self.manifest["splits"][split]
        return f"{info['public_worlds_sha256']}:{self.manifest['fault_manifest_sha256']}:{info.get('level')}"

    def splits(self) -> list[str]:
        return sorted(self.manifest["splits"])

    def variants(self) -> list[str]:
        return sorted(self.manifest["variants"])

    def workspace_for(self, variant_id: str) -> Path:
        return repo_root() / self.manifest["variants"][variant_id]["workspace"]

    def list_tasks(self, split: str, variant: str | None = None) -> list[str]:
        ids = self.manifest["splits"][split]["task_ids"]
        return [t for t in ids if variant is None or t.startswith(variant + "__")]

    def load_public_task(self, split: str, task_id: str) -> TaskContext:
        vid, wid = task_id.split("__", 1)
        w = self._worlds(split)[wid]
        public = dict(w["public_task"])
        assert_public(public)
        self._split_of[task_id] = split
        return TaskContext(task_id=task_id, benchmark=self.name, public=public, group_id=wid)

    def tool_registry(self) -> ToolRegistry:
        return self._tools.registry()

    def tool_state_factory(self, task: TaskContext):
        split = self._split_of.get(task.task_id) or next(
            s for s, v in self.manifest["splits"].items() if task.task_id in v["task_ids"])
        w = self._worlds(split)[task.group_id]
        env = {k: v for k, v in w.items() if k != "public_task"}
        return lambda: copy.deepcopy(env)

    def to_prediction(self, task: TaskContext, final_output: dict | None) -> dict:
        if not final_output:
            return {}
        return {k: final_output.get(k) for k in self.prediction_keys}
