"""Frozen deployment: freeze a checkpoint and evaluate it with NO critic, NO Claude, NO ledger writes.

This module must never import agentkarma.providers.anthropic or the anthropic SDK (tested). Checkpoints
contain model-written harness code, so they always run through the namespace sandbox.
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from agentkarma.runtime.registry import Workspace
from agentkarma.utils import repo_root

CKPT_ROOT = "artifacts/checkpoints"


def freeze(workspace_dir: Path, label: str, source: dict | None = None) -> dict:
    ws = Workspace(workspace_dir)
    cid = ws.network_version().split(":")[1][:16]
    d = repo_root() / CKPT_ROOT / cid
    if not d.exists():
        shutil.copytree(ws.root, d / "ws", ignore=shutil.ignore_patterns("__pycache__"))
    now = datetime.now(timezone.utc).isoformat()
    mp = d / "checkpoint.json"
    if mp.exists():
        # identical network content frozen again (e.g. a repair that restores a known network): keep the first
        # record and append an alias, never overwrite provenance
        man = json.loads(mp.read_text())
        alias = {"label": label, "frozen_utc": now, "source": source or {}}
        if all(x.get("label") != label for x in [man] + man.get("aliases", [])):
            man.setdefault("aliases", []).append(alias)
    else:
        man = {"checkpoint_id": cid, "network_version": ws.network_version(), "component_versions": ws.component_versions(),
               "label": label, "frozen_utc": now, "source": source or {}}
    tmp = mp.with_suffix(".json.tmp")
    with open(tmp, "w") as f:
        json.dump(man, f, indent=1)
    tmp.replace(mp)
    return man


def _assert_no_frontier() -> None:
    bad = [m for m in ("agentkarma.providers.anthropic", "anthropic") if m in sys.modules]
    if bad:
        raise RuntimeError(f"frontier model modules loaded in deployment path: {bad}")


async def evaluate_checkpoint(checkpoint_id: str, bench, split: str, provider, settings, *, seed: int, concurrency: int,
                              experiment: str, method: str, task_ids: list[str] | None = None) -> dict:
    from agentkarma.evaluation.client import EvaluatorClient
    from agentkarma.evaluation.runner import run_split
    from agentkarma.programming.sandbox import SandboxedHarness

    _assert_no_frontier()
    d = repo_root() / CKPT_ROOT / checkpoint_id / "ws"
    man = json.loads((d.parent / "checkpoint.json").read_text())
    if Workspace(d).network_version() != man["network_version"]:
        raise RuntimeError("checkpoint contents do not match the frozen network version")
    with EvaluatorClient(allow_locked=(split == "locked")) as ev:
        res = await run_split(bench=bench, split=split, workspace_dir=d, provider=provider, settings=settings, method=method,
                              experiment=experiment, seed=seed, concurrency=concurrency, evaluator=ev, task_ids=task_ids,
                              network_label=f"ckpt_{checkpoint_id}", harness_factory=SandboxedHarness)
    _assert_no_frontier()
    return res
