"""Typed runtime records: message envelopes, agent specs/outputs, task context, trace events."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

EventKind = Literal[
    "task_start", "agent_invocation", "model_call", "agent_output", "tool_call", "tool_result",
    "message_delivered", "message_dropped", "memory_read", "memory_write", "validation", "action",
    "task_end",
]


class MessageEnvelope(BaseModel):
    """A message actually delivered along a typed edge (after the edge adapter ran)."""

    model_config = ConfigDict(frozen=True)

    message_id: str
    task_id: str
    sender: str
    recipient: str
    schema_version: str
    payload: dict[str, Any]
    source_event_ids: tuple[str, ...]
    created_event_index: int
    edge_id: str
    round: int = 0


class AgentSpec(BaseModel):
    """Declarative agent harness. Editable components live in the network workspace."""

    id: str
    role: str
    prompt_file: str
    context_builder: str  # name of a function in the workspace harness module
    output_schema: dict[str, Any]
    skills: list[str] = Field(default_factory=list)
    allowed_tools: list[str] = Field(default_factory=list)
    memory: dict[str, Any] = Field(default_factory=dict)  # e.g. {"read": ["key"], "write": ["key"]}
    context_policy: dict[str, Any] = Field(default_factory=dict)
    call_cap: int = 4  # max model calls per activation (tool steps + 1 schema retry)
    max_output_tokens: int | None = None
    guided_json: bool = True
    output_validator: str | None = None  # optional workspace function name for semantic checks


class EdgeSpec(BaseModel):
    sender: str
    recipient: str
    contract: str | None = None  # workspace function name adapting payload; None = identity
    required_fields: list[str] = Field(default_factory=list)
    condition: str | None = None  # workspace function name -> bool; None = always deliver
    feedback: bool = False  # back-edge, only fires within the bounded feedback budget
    schema_version: str = "1"

    @property
    def id(self) -> str:
        return f"edge:{self.sender}->{self.recipient}"


class AgentOutput(BaseModel):
    agent_id: str
    status: Literal["ok", "abstain", "error", "schema_error", "budget_exhausted"]
    payload: dict[str, Any] | None = None
    error: str | None = None
    model_calls: int = 0
    tool_calls: int = 0
    usage: dict[str, int] = Field(default_factory=dict)
    output_event_id: str | None = None


class TaskContext(BaseModel):
    """Public task view. Never contains labels/answers (enforced by benchmark adapters)."""

    task_id: str
    benchmark: str
    public: dict[str, Any]
    group_id: str | None = None
    seed: int = 0


class TraceEvent(BaseModel):
    run_id: str
    task_id: str
    event_id: str
    index: int
    kind: EventKind
    agent_id: str | None = None
    component_id: str | None = None
    component_version: str | None = None
    network_version: str | None = None
    parent_ids: list[str] = Field(default_factory=list)
    observed_dependency: bool = True
    input_hash: str | None = None
    payload_ref: str | None = None
    schema_version: str = "1"
    status: str = "ok"
    usage: dict[str, int] = Field(default_factory=dict)
    elapsed_ms: float = 0.0
    round: int = 0
    info: dict[str, Any] = Field(default_factory=dict)
