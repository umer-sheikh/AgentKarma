"""Benchmark interface. Public task records only; labels stay in the evaluator process."""

from __future__ import annotations

import abc
from collections.abc import Callable
from typing import Any

from agentkarma.runtime.schemas import TaskContext
from agentkarma.runtime.tools import ToolRegistry

FORBIDDEN_PUBLIC_KEYS = {"answer", "supporting_facts", "sp", "gold", "label", "labels", "fault", "reference"}


class Benchmark(abc.ABC):
    name: str

    @abc.abstractmethod
    def list_tasks(self, split: str) -> list[str]: ...

    @abc.abstractmethod
    def load_public_task(self, split: str, task_id: str) -> TaskContext: ...

    def tool_registry(self) -> ToolRegistry:
        return ToolRegistry()

    def tool_state_factory(self, task: TaskContext) -> Callable[[], Any] | None:
        return None

    @abc.abstractmethod
    def to_prediction(self, task: TaskContext, final_output: dict | None) -> dict: ...


def assert_public(record: dict) -> None:
    """Defense-in-depth: public task records must not carry label-like keys."""
    def walk(x: Any, path: str = "") -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                if k in FORBIDDEN_PUBLIC_KEYS:
                    raise ValueError(f"label-like key {path}/{k} in public task record")
                walk(v, f"{path}/{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]")
    walk(record)
