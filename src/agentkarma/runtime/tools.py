"""Typed, role-scoped, deterministic tools."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import jsonschema


@dataclass
class Tool:
    name: str
    description: str
    args_schema: dict[str, Any]
    fn: Callable[..., Any]  # fn(state: dict, **args) -> JSON-serialisable result
    roles: set[str] | None = None  # None = any role allowed

    def spec_for_prompt(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "args": self.args_schema}


class ToolError(Exception):
    pass


@dataclass
class ToolRegistry:
    tools: dict[str, Tool] = field(default_factory=dict)

    def register(self, tool: Tool) -> None:
        if tool.name in self.tools:
            raise ValueError(f"duplicate tool {tool.name}")
        self.tools[tool.name] = tool

    def allowed(self, agent_id: str, role: str, allowed_names: list[str]) -> list[Tool]:
        out = []
        for n in allowed_names:
            t = self.tools.get(n)
            if t is None:
                continue
            if t.roles is not None and role not in t.roles and agent_id not in t.roles:
                continue
            out.append(t)
        return out

    def call(self, name: str, args: dict[str, Any], state: dict[str, Any], permitted: list[Tool]) -> Any:
        t = next((x for x in permitted if x.name == name), None)
        if t is None:
            raise ToolError(f"tool {name!r} not permitted for this agent")
        try:
            jsonschema.validate(args, t.args_schema)
        except jsonschema.ValidationError as e:
            raise ToolError(f"invalid args for {name}: {e.message}") from None
        try:
            return t.fn(state, **args)
        except ToolError:
            raise
        except Exception as e:  # noqa: BLE001 - tool failures become observable tool_result errors
            raise ToolError(f"{name} failed: {type(e).__name__}: {e}") from None
