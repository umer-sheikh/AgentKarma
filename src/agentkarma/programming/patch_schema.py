"""Typed persistent patch manifest (manuscript §4.6, spec §6.3)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from agentkarma.utils import canonical_json, sha256_text

Operator = Literal["prompt", "skill", "context", "memory", "tool_adapter", "message_contract", "routing", "validator"]


class ReplaceText(BaseModel):
    op: Literal["replace_text"] = "replace_text"
    file: str  # prompts/*.md, skills/*.md or harness.py
    old: str
    new: str


class ReplaceFunction(BaseModel):
    op: Literal["replace_function"] = "replace_function"
    function: str  # top-level function name in harness.py
    source: str  # complete new `def ...` source for that function


class AddFunction(BaseModel):
    op: Literal["add_function"] = "add_function"
    source: str  # new top-level helper function (must not shadow an existing name)


class SetAgentField(BaseModel):
    op: Literal["set_agent_field"] = "set_agent_field"
    agent: str
    field: Literal["context_policy", "memory", "skills", "output_validator"]
    value: Any


class SetEdgeField(BaseModel):
    op: Literal["set_edge_field"] = "set_edge_field"
    edge: str  # "sender->recipient"
    field: Literal["contract", "required_fields", "condition"]
    value: Any


class AddFile(BaseModel):
    op: Literal["add_file"] = "add_file"
    file: str  # skills/<name>.md only
    content: str


PatchOp = Annotated[ReplaceText | ReplaceFunction | AddFunction | SetAgentField | SetEdgeField | AddFile, Field(discriminator="op")]


class PatchManifest(BaseModel):
    patch_id: str
    parent_version: str
    hypothesis_id: str | None = None
    targets: list[str]
    operator: Operator
    ops: list[PatchOp]
    expected_old_hashes: dict[str, str] = Field(default_factory=dict)  # file -> sha256 of parent content
    reason: str = ""
    expected_benefit: str = ""
    risk: str = ""
    tests: list[str] = Field(default_factory=list)

    def content_hash(self) -> str:
        return "sha256:" + sha256_text(canonical_json([o.model_dump() for o in self.ops]))
