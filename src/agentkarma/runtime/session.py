"""Helpers to build a RunContext and run a task on a workspace."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agentkarma.providers.base import GenerationSettings, ModelProvider
from agentkarma.runtime.agent import RunContext
from agentkarma.runtime.budget import WorkerBudget
from agentkarma.runtime.memory import TaskMemory
from agentkarma.runtime.registry import HarnessExecutor, InProcessHarness, Workspace
from agentkarma.runtime.scheduler import Scheduler, TaskRun
from agentkarma.runtime.schemas import TaskContext
from agentkarma.runtime.tools import ToolRegistry
from agentkarma.runtime.trace import PayloadStore


def make_context(workspace: Workspace, provider: ModelProvider, *, run_id: str = "adhoc",
                 tools: ToolRegistry | None = None, harness: HarnessExecutor | None = None,
                 settings: GenerationSettings | None = None, store: PayloadStore | None = None,
                 tool_state: dict[str, Any] | None = None, memory: dict[str, Any] | None = None,
                 overrides: dict | None = None) -> RunContext:
    wb = workspace.spec.worker_budget
    return RunContext(
        run_id=run_id, workspace=workspace, harness=harness or InProcessHarness(workspace), provider=provider,
        tools=tools or ToolRegistry(), budget=WorkerBudget(**wb), memory=TaskMemory(memory),
        store=store or PayloadStore(), component_versions=workspace.component_versions(),
        network_version=workspace.network_version(), base_settings=settings or GenerationSettings(),
        tool_state=tool_state or {}, overrides=overrides or {},
    )


async def run_task(workspace_dir: Path | Workspace, provider: ModelProvider, task: TaskContext,
                   **kw: Any) -> TaskRun:
    ws = workspace_dir if isinstance(workspace_dir, Workspace) else Workspace(Path(workspace_dir))
    rt = make_context(ws, provider, **kw)
    return await Scheduler(rt).run(task)
