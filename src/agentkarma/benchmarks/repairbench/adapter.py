"""AgentRepairBench public adapter (inventory pilot). Exposes tasks, tools and variant workspaces only."""

from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path

from agentkarma.benchmarks.base import Benchmark, assert_public
from agentkarma.benchmarks.repairbench.inventory_tools import registry
from agentkarma.runtime.schemas import TaskContext
from agentkarma.runtime.tools import ToolRegistry
from agentkarma.utils import repo_root, sha256_file


class RepairBenchInventory(Benchmark):
    name = "repairbench_inventory"
    primary_metric = "success"
    metric_keys = ("success", "feasible", "valid_record", "proof_ok", "cost_correct")
    scoring_version = "v2"

    def __init__(self, manifest_path: Path | None = None):
        self.manifest_path = manifest_path or repo_root() / "data/manifests/repairbench_inventory.json"
        self.manifest = json.loads(self.manifest_path.read_text())

    @lru_cache(maxsize=8)  # noqa: B019
    def _worlds(self, split: str) -> dict[str, dict]:
        info = self.manifest["splits"][split]
        p = repo_root() / info["public_worlds"]
        if sha256_file(p) != info["public_worlds_sha256"]:
            raise RuntimeError(f"world file hash mismatch for {split}")
        return json.loads(p.read_text())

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
        return TaskContext(task_id=task_id, benchmark=self.name, public=public, group_id=wid)

    def tool_registry(self) -> ToolRegistry:
        return registry()

    def tool_state_factory(self, task: TaskContext):
        split = next(s for s, v in self.manifest["splits"].items() if task.task_id in v["task_ids"])
        w = self._worlds(split)[task.group_id]
        env = {k: v for k, v in w.items() if k != "public_task"}
        return lambda: copy.deepcopy(env)

    def to_prediction(self, task: TaskContext, final_output: dict | None) -> dict:
        if not final_output:
            return {}
        return {k: final_output.get(k) for k in ("supplier_id", "product_id", "packs", "total_cost", "proof_ids")}
