"""Task-scoped agent memory. Reset per task; reads/writes are trace events."""

from __future__ import annotations

import copy
from typing import Any


class TaskMemory:
    def __init__(self, initial: dict[str, Any] | None = None):
        self._data: dict[str, Any] = copy.deepcopy(initial or {})

    def read(self, key: str, default: Any = None) -> Any:
        return copy.deepcopy(self._data.get(key, default))

    def write(self, key: str, value: Any) -> None:
        self._data[key] = copy.deepcopy(value)

    def keys(self) -> list[str]:
        return sorted(self._data)

    def snapshot(self) -> dict[str, Any]:
        return copy.deepcopy(self._data)
