"""Per-invocation state snapshots (taken before each agent invocation)."""

from __future__ import annotations

import copy
from typing import Any

from pydantic import BaseModel

from agentkarma.utils import sha256_obj


class Snapshot(BaseModel):
    snapshot_id: str  # "<task_id>:<agent_id>:r<round>"
    task_id: str
    agent_id: str
    round: int
    event_index: int  # index of the next event at capture time (= prefix length)
    inbox: list[dict[str, Any]]
    memory: dict[str, Any]
    budget: dict[str, int]
    tool_state: Any
    state_hash: str


def capture(task_id: str, agent_id: str, round_: int, event_index: int, inbox: list[dict], memory: dict,
            budget: dict, tool_state: Any) -> Snapshot:
    body = {"inbox": copy.deepcopy(inbox), "memory": copy.deepcopy(memory), "budget": dict(budget),
            "tool_state": copy.deepcopy(tool_state)}
    return Snapshot(snapshot_id=f"{task_id}:{agent_id}:r{round_}", task_id=task_id, agent_id=agent_id,
                    round=round_, event_index=event_index, state_hash=sha256_obj(body), **body)
