"""Network workspace loading, component versioning and harness execution.

A *network workspace* is a directory containing
  network.yaml   agents, typed edges, entry/terminal, feedback bound, worker budget
  prompts/*.md   prompt sections (editable)
  harness.py     pure functions: context builders, edge contracts, routing conditions,
                 tool-result adapters, memory writers, output validators (editable)

Editable harness code is only reached through a HarnessExecutor, which calls a function by name
with JSON-serialisable arguments. The trusted original code may run in-process. Candidate patches
run in a sandboxed subprocess (programming/sandbox.py, step 06), so the host never imports
model-written code.
"""

from __future__ import annotations

import abc
import ast
import hashlib
import importlib.util
import json
import sys
import uuid
from pathlib import Path
from typing import Any

import networkx as nx
import yaml
from pydantic import BaseModel, Field

from agentkarma.runtime.schemas import AgentSpec, EdgeSpec


class NetworkSpec(BaseModel):
    name: str
    schema_version: str = "1"
    agents: list[AgentSpec]
    edges: list[EdgeSpec]
    entry: list[str]
    terminal: str
    max_feedback_rounds: int = 0
    worker_budget: dict[str, int] = Field(default_factory=dict)
    harness_module: str = "harness.py"

    def agent(self, agent_id: str) -> AgentSpec:
        for a in self.agents:
            if a.id == agent_id:
                return a
        raise KeyError(agent_id)

    def graph(self, include_feedback: bool = False) -> nx.DiGraph:
        g = nx.DiGraph()
        for a in self.agents:
            g.add_node(a.id, role=a.role)
        for e in self.edges:
            if e.feedback and not include_feedback:
                continue
            g.add_edge(e.sender, e.recipient, id=e.id, feedback=e.feedback)
        return g

    def validate_structure(self) -> None:
        ids = [a.id for a in self.agents]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate agent ids")
        for e in self.edges:
            if e.sender not in ids or e.recipient not in ids:
                raise ValueError(f"edge {e.id} references unknown agent")
        if len({e.id for e in self.edges}) != len(self.edges):
            raise ValueError("duplicate edges")
        g = self.graph()
        if not nx.is_directed_acyclic_graph(g):
            raise ValueError("non-feedback edges must form a DAG; mark back-edges feedback: true")
        for s in self.entry:
            if s not in ids:
                raise ValueError(f"unknown entry {s}")
        if self.terminal not in ids:
            raise ValueError("unknown terminal")
        if self.max_feedback_rounds < 0 or self.max_feedback_rounds > 3:
            raise ValueError("max_feedback_rounds must be in [0,3] (bounded cycles)")


def _file_digest(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _function_sources(path: Path) -> dict[str, str]:
    """Source of each top-level harness function *including its dependencies*.

    A function's versioned source is its own code plus, transitively, every top-level helper function
    and module-level assignment (constants such as field lists) whose name it references. So a fault
    planted in a shared constant changes the version of exactly the components that use it.
    Parsed via AST (no import needed).
    """
    src = path.read_text()
    tree = ast.parse(src)
    defs: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            defs[node.name] = ast.get_source_segment(src, node) or ""
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                if isinstance(t, ast.Name):
                    defs[t.id] = ast.get_source_segment(src, node) or ""

    def names_in(code: str) -> set[str]:
        try:
            return {n.id for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Name)}
        except SyntaxError:
            return set()

    out = {}
    for name, code in defs.items():
        if not code.startswith("def "):
            continue
        seen, stack = {name}, [name]
        while stack:
            for ref in names_in(defs[stack.pop()]):
                if ref in defs and ref not in seen:
                    seen.add(ref)
                    stack.append(ref)
        out[name] = "\n\n".join(defs[n] for n in sorted(seen))
    return out


class Workspace:
    """A versioned network workspace on disk."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        raw = yaml.safe_load((self.root / "network.yaml").read_text())
        self.spec = NetworkSpec(**raw)
        self.spec.validate_structure()
        self._fn_src = _function_sources(self.root / self.spec.harness_module)
        self._prompt_cache: dict[str, str] = {}

    # ----- versioning ------------------------------------------------------------------
    def files(self) -> list[Path]:
        return sorted(p for p in self.root.rglob("*") if p.is_file() and "__pycache__" not in p.parts)

    def network_version(self) -> str:
        h = hashlib.sha256()
        for p in self.files():
            h.update(str(p.relative_to(self.root)).encode())
            h.update(_file_digest(p).encode())
        return "sha256:" + h.hexdigest()

    def prompt(self, rel: str) -> str:
        if rel not in self._prompt_cache:
            p = (self.root / rel).resolve()
            if self.root not in p.parents:
                raise ValueError(f"prompt path escapes workspace: {rel}")
            self._prompt_cache[rel] = p.read_text()
        return self._prompt_cache[rel]

    def _fn(self, name: str | None) -> str:
        return self._fn_src.get(name, "") if name else ""

    def component_versions(self) -> dict[str, str]:
        """Content hash per editable component: agents (prompt+context+adapters+validator) and edges."""
        out: dict[str, str] = {}
        for a in self.spec.agents:
            parts = {
                "spec": a.model_dump(),
                "prompt": self.prompt(a.prompt_file),
                "context_builder": self._fn(a.context_builder),
                "validator": self._fn(a.output_validator),
                "tool_adapters": {k: self._fn(v) for k, v in sorted(a.context_policy.get("tool_adapters", {}).items())},
                "memory_writers": {k: self._fn(v) for k, v in sorted(a.memory.get("write", {}).items())},
                "skills": {s: self.prompt(s) for s in a.skills},
            }
            out[f"agent:{a.id}"] = "sha256:" + hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()
        for e in self.spec.edges:
            parts = {"spec": e.model_dump(), "contract": self._fn(e.contract), "condition": self._fn(e.condition)}
            out[e.id] = "sha256:" + hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()
        return out


class HarnessExecutor(abc.ABC):
    """Calls a named harness function with JSON-serialisable args; returns JSON-serialisable output."""

    @abc.abstractmethod
    def call(self, fn: str, *args: Any) -> Any: ...

    def has(self, fn: str) -> bool:
        return True

    def close(self) -> None:  # pragma: no cover - default no-op
        return None


class InProcessHarness(HarnessExecutor):
    """Trusted executor: imports harness.py into the host. Use ONLY for unpatched reference code
    written by the engineers (and for tests). Candidate patches must use SandboxedHarness."""

    def __init__(self, ws: Workspace):
        path = ws.root / ws.spec.harness_module
        mod_name = f"agentkarma_ws_{uuid.uuid4().hex}"
        spec = importlib.util.spec_from_file_location(mod_name, path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        prev = sys.dont_write_bytecode
        sys.dont_write_bytecode = True  # never write __pycache__ into a workspace
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.dont_write_bytecode = prev
        self._mod = mod
        self._mod_name = mod_name

    def has(self, fn: str) -> bool:
        return callable(getattr(self._mod, fn, None))

    def call(self, fn: str, *args: Any) -> Any:
        f = getattr(self._mod, fn, None)
        if not callable(f):
            raise AttributeError(f"harness function {fn!r} not found")
        # JSON round-trip enforces the same contract as the sandboxed executor
        args = json.loads(json.dumps(list(args)))
        return json.loads(json.dumps(f(*args)))

    def close(self) -> None:
        sys.modules.pop(self._mod_name, None)
