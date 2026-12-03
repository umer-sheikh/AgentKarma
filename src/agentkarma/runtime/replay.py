"""Counterfactual replay and matched probes.

Replay re-executes a recorded task with an intervention:
- Agents *not* affected by the intervention are served their **recorded** model responses, but only
  when the request (messages + settings, excluding seed) hashes identically to the recorded request.
  On any mismatch the call goes live. That is the conservative fallback when dependency
  information is incomplete.
- Affected agents (intervened components and all their workflow descendants) call the live worker.
- The original TaskRun is never mutated. Each replay builds fresh memory, budget, tool state and trace.

A *probe* pairs every intervention replicate with a **matched no-op replay**: same live set, same
settings and seed, no change. The effect is then d = mean_k [R(intervention_k) - R(noop_k)]. Both
conditions are charged. A *pair probe* runs the four conditions 0 / A / B / AB with identical single
patches and reports the interaction contrast J = R_AB - R_A - R_B + R_0.
"""

from __future__ import annotations

import shutil
import tempfile
import threading
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import networkx as nx
from pydantic import BaseModel, Field

from agentkarma.providers.base import GenerationSettings, ModelProvider, ModelResponse, settings_hash
from agentkarma.runtime.registry import HarnessExecutor, NetworkSpec, Workspace
from agentkarma.runtime.scheduler import Scheduler, TaskRun
from agentkarma.runtime.schemas import TaskContext, TraceEvent
from agentkarma.runtime.session import make_context
from agentkarma.runtime.tools import ToolRegistry
from agentkarma.runtime.trace import PayloadStore
from agentkarma.utils import canonical_json, sha256_obj, sha256_text


# ---------------------------------------------------------------------------------------------
# Recording and replay provider
# ---------------------------------------------------------------------------------------------
@dataclass
class RecordedCall:
    input_hash: str
    settings_hash: str | None
    text: str
    usage: dict[str, int]
    finish_reason: str | None = None
    request_hash: str | None = None
    model_id: str | None = None


def recording_from_run(run: TaskRun) -> dict[tuple[str, int, int], RecordedCall]:
    rec: dict[tuple[str, int, int], RecordedCall] = {}
    counters: dict[tuple[str, int], int] = defaultdict(int)
    for e in run.trace.events:
        if e.kind != "model_call" or e.status == "override":
            continue
        key = (e.agent_id or "", e.round)
        i = counters[key]
        counters[key] += 1
        payload = run.trace.store.get(e.payload_ref) if e.payload_ref else {}
        rec[(key[0], key[1], i)] = RecordedCall(input_hash=e.input_hash or "", settings_hash=e.info.get("settings_hash"),
                                                text=payload.get("response", ""), usage=dict(e.usage),
                                                finish_reason=e.info.get("finish_reason"),
                                                request_hash=e.info.get("request_hash"), model_id=e.info.get("model_id"))
    return rec


class ReplayProvider(ModelProvider):
    name = "replay"

    def __init__(self, live: ModelProvider, recording: dict[tuple[str, int, int], RecordedCall], live_agents: set[str]):
        self.live = live
        self.model_id = live.model_id
        self.recording = recording
        self.live_agents = set(live_agents)
        self._counters: dict[tuple[str, int], int] = defaultdict(int)
        self._lock = threading.Lock()
        self.stats = {"replayed_calls": 0, "live_calls": 0, "live_input_tokens": 0, "live_output_tokens": 0,
                      "hash_mismatch": 0, "missing_record": 0}

    def generate(self, messages: list[dict], settings: GenerationSettings) -> ModelResponse:
        agent = settings.extra.get("agent_id", "?")
        rnd = int(settings.extra.get("round", 0))
        with self._lock:
            i = self._counters[(agent, rnd)]
            self._counters[(agent, rnd)] += 1
        rec = self.recording.get((agent, rnd, i))
        reason = "live_agent"
        if agent not in self.live_agents:
            if rec is None:
                reason = "missing_record"
            elif rec.input_hash != sha256_obj(messages) or (rec.settings_hash and rec.settings_hash != settings_hash(settings)):
                reason = "hash_mismatch"
            else:
                with self._lock:
                    self.stats["replayed_calls"] += 1
                return ModelResponse(text=rec.text, usage=rec.usage, model_id=rec.model_id or self.model_id,
                                     latency_ms=0.0, finish_reason=rec.finish_reason,
                                     request_hash=rec.request_hash or "", provider=self.name, meta={"replayed": True})
        resp = self.live.generate(messages, settings)
        with self._lock:
            self.stats["live_calls"] += 1
            self.stats["live_input_tokens"] += resp.usage.get("input_tokens", 0)
            self.stats["live_output_tokens"] += resp.usage.get("output_tokens", 0)
            if reason in ("hash_mismatch", "missing_record"):
                self.stats[reason] += 1
        resp.meta = {**resp.meta, "replayed": False, "live_reason": reason}
        return resp


# ---------------------------------------------------------------------------------------------
# Affected set
# ---------------------------------------------------------------------------------------------
def affected_agents(spec: NetworkSpec, components: Iterable[str], include_self: bool = True) -> set[str]:
    g = spec.graph(include_feedback=spec.max_feedback_rounds > 0)
    out: set[str] = set()
    for c in components:
        if c.startswith("agent:"):
            roots = {c.split(":", 1)[1]}
        elif c.startswith("edge:"):
            roots = {c.split("->", 1)[1]}
        elif c.startswith("tool:"):
            t = c.split(":", 1)[1]
            roots = {a.id for a in spec.agents if t in a.allowed_tools}
        else:
            raise ValueError(f"unknown component id {c!r}")
        for r in roots:
            out |= nx.descendants(g, r)
            if include_self:
                out.add(r)
    return out


def changed_components(base: Workspace, other: Workspace) -> set[str]:
    a, b = base.component_versions(), other.component_versions()
    return {k for k in set(a) | set(b) if a.get(k) != b.get(k)}


# ---------------------------------------------------------------------------------------------
# Replay
# ---------------------------------------------------------------------------------------------
def _event_sig(e: TraceEvent) -> str:
    d = e.model_dump(exclude={"elapsed_ms", "run_id"})
    d["info"] = {k: v for k, v in d["info"].items() if k != "replayed"}
    return canonical_json(d)


@dataclass
class ReplayResult:
    run: TaskRun
    first_divergence: int  # index of first differing event (len(original) if identical)
    prefix_identical: bool  # original[:d] == replay[:d] by full signature
    changed_event_ids: list[str]
    provider_stats: dict[str, int]
    live_agents: list[str]


async def replay(original: TaskRun, workspace: Workspace, task: TaskContext, provider: ModelProvider, *,
                 live_agents: set[str], settings: GenerationSettings,
                 overrides: dict[tuple[str, int], dict] | None = None,
                 tool_state_factory: Callable[[], Any] | None = None, memory_init: dict | None = None,
                 harness: HarnessExecutor | None = None, run_id: str | None = None,
                 store: PayloadStore | None = None, tools: ToolRegistry | None = None) -> ReplayResult:
    used = {e.info.get("tool") for e in original.trace.events if e.kind == "tool_call"}
    missing = sorted(t for t in used if t and (tools is None or t not in tools.tools))
    if missing:
        raise ValueError(f"replay needs the original tool registry; missing tools {missing}")
    rp = ReplayProvider(provider, recording_from_run(original), live_agents)
    rt = make_context(workspace, rp, run_id=run_id or f"replay-{uuid.uuid4().hex[:8]}", harness=harness, tools=tools,
                      settings=settings, store=store or original.trace.store,
                      tool_state=tool_state_factory() if tool_state_factory else None, memory=memory_init,
                      overrides=overrides or {})
    new = await Scheduler(rt).run(task)
    o, n = original.trace.events, new.trace.events
    d = 0
    while d < min(len(o), len(n)) and _event_sig(o[d]) == _event_sig(n[d]):
        d += 1
    if d == min(len(o), len(n)) and len(o) == len(n):
        d = len(o)
    return ReplayResult(run=new, first_divergence=d,
                        prefix_identical=[_event_sig(x) for x in o[:d]] == [_event_sig(x) for x in n[:d]],
                        changed_event_ids=[e.event_id for e in n[d:]], provider_stats=dict(rp.stats),
                        live_agents=sorted(live_agents))


# ---------------------------------------------------------------------------------------------
# Probes
# ---------------------------------------------------------------------------------------------
class ProbeOp(BaseModel):
    """A feasible intervention: file patches to the workspace and/or replacement agent outputs."""

    name: str
    files: dict[str, str] = Field(default_factory=dict)  # relpath -> new content
    overrides: dict[str, dict] = Field(default_factory=dict)  # "agent@round" -> payload
    components: list[str] = Field(default_factory=list)  # declared targets (validated vs. actual)
    oracle: bool = False  # oracle replacements are diagnostic only and excluded from the ledger

    def patch_hash(self) -> str:
        return "sha256:" + sha256_text(canonical_json({"files": self.files, "overrides": self.overrides}))

    def override_map(self) -> dict[tuple[str, int], dict]:
        out = {}
        for k, v in self.overrides.items():
            a, r = k.split("@")
            out[(a, int(r))] = v
        return out


class IncompatiblePatches(ValueError):
    pass


def combine(a: ProbeOp, b: ProbeOp) -> ProbeOp:
    for p in set(a.files) & set(b.files):
        if a.files[p] != b.files[p]:
            raise IncompatiblePatches(f"both patches edit {p} differently")
    for k in set(a.overrides) & set(b.overrides):
        if a.overrides[k] != b.overrides[k]:
            raise IncompatiblePatches(f"both patches override {k} differently")
    return ProbeOp(name=f"{a.name}+{b.name}", files={**a.files, **b.files}, overrides={**a.overrides, **b.overrides},
                   components=sorted(set(a.components) | set(b.components)), oracle=a.oracle or b.oracle)


class Materialized:
    """A temporary copy of the base workspace with an op's file patches applied."""

    def __init__(self, base: Workspace, op: ProbeOp):
        self.tmp = Path(tempfile.mkdtemp(prefix="ak_ws_"))
        dst = self.tmp / "ws"
        shutil.copytree(base.root, dst, ignore=shutil.ignore_patterns("__pycache__"))
        for rel, content in op.files.items():
            p = (dst / rel).resolve()
            if dst.resolve() not in p.parents:
                raise ValueError(f"patch path escapes workspace: {rel}")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)
        self.workspace = Workspace(dst)

    def cleanup(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)


class ProbeRecord(BaseModel):
    probe_id: str
    task_id: str
    replicate: int
    condition: str
    baseline_score: float | None
    score: float | None
    delta: float | None  # score - matched no-op score of the same replicate (None for the no-op itself)
    cost_live_calls: int
    cost_input_tokens: int
    cost_output_tokens: int
    replayed_calls: int
    component_ids: list[str]
    patch_hash: str | None
    seed: int | None
    first_divergence: int
    prefix_identical: bool
    live_agents: list[str]
    oracle: bool = False
    hash_mismatch_calls: int = 0
    final_output: dict | None = None


@dataclass
class ProbeHarness:
    """Everything a probe needs besides the op. `harness_factory` must be sandboxed for model-written
    patches (step 06); InProcessHarness is acceptable only for engineer-written ops and tests."""

    original: TaskRun
    workspace: Workspace
    task: TaskContext
    provider: ModelProvider
    settings: GenerationSettings
    score_fn: Callable[[dict | None], float]
    tool_state_factory: Callable[[], Any] | None = None
    memory_init: dict | None = None
    harness_factory: Callable[[Workspace], HarnessExecutor] = field(default=None)  # type: ignore[assignment]
    # default: SandboxedHarness for every probe workspace (patched code never runs in-process)
    base_seed: int = 1000
    tools: ToolRegistry | None = None  # the benchmark's tool registry (required if the original run used tools)

    def live_set(self, ops: list[ProbeOp]) -> tuple[set[str], list[str]]:
        comps: set[str] = set()
        live: set[str] = set()
        for op in ops:
            if op.files:
                m = Materialized(self.workspace, op)
                try:
                    ch = changed_components(self.workspace, m.workspace)
                finally:
                    m.cleanup()
                comps |= ch
                live |= affected_agents(self.workspace.spec, ch)
            for (a, _r) in op.override_map():
                comps.add(f"agent:{a}")
                live |= affected_agents(self.workspace.spec, [f"agent:{a}"], include_self=False)
        return live, sorted(comps)

    async def _run(self, op: ProbeOp | None, live: set[str], seed: int) -> ReplayResult:
        settings = self.settings.model_copy(update={"seed": seed})
        if op is None or not op.files:
            ws = self.workspace
            m = None
        else:
            m = Materialized(self.workspace, op)
            ws = m.workspace
        if self.harness_factory is None:
            from agentkarma.programming.sandbox import SandboxedHarness

            h: HarnessExecutor = SandboxedHarness(ws)
        else:
            h = self.harness_factory(ws)
        try:
            return await replay(self.original, ws, self.task, self.provider, live_agents=live, settings=settings,
                                overrides=op.override_map() if op else None, tool_state_factory=self.tool_state_factory,
                                memory_init=self.memory_init, harness=h, tools=self.tools)
        finally:
            h.close()
            if m:
                m.cleanup()

    def _record(self, pid: str, k: int, cond: str, rr: ReplayResult, comps: list[str], op: ProbeOp | None,
                seed: int, noop_score: float | None) -> ProbeRecord:
        sc = self.score_fn(rr.run.final_output)
        st = rr.provider_stats
        return ProbeRecord(
            probe_id=pid, task_id=self.task.task_id, replicate=k, condition=cond,
            baseline_score=self.score_fn(self.original.final_output), score=sc,
            delta=None if noop_score is None else sc - noop_score, cost_live_calls=st["live_calls"],
            cost_input_tokens=st["live_input_tokens"], cost_output_tokens=st["live_output_tokens"],
            replayed_calls=st["replayed_calls"], component_ids=comps, patch_hash=op.patch_hash() if op else None,
            seed=seed, first_divergence=rr.first_divergence, prefix_identical=rr.prefix_identical,
            live_agents=rr.live_agents, oracle=bool(op and op.oracle), hash_mismatch_calls=st["hash_mismatch"],
            final_output=rr.run.final_output)

    async def probe(self, op: ProbeOp, repetitions: int) -> list[ProbeRecord]:
        live, comps = self.live_set([op])
        pid = f"probe-{uuid.uuid4().hex[:10]}"
        out: list[ProbeRecord] = []
        for k in range(repetitions):
            seed = self.base_seed + k
            r0 = await self._run(None, live, seed)
            rec0 = self._record(pid, k, "noop", r0, comps, None, seed, None)
            ra = await self._run(op, live, seed)
            out += [rec0, self._record(pid, k, "intervention", ra, comps, op, seed, rec0.score)]
        return out

    async def pair_probe(self, a: ProbeOp, b: ProbeOp, repetitions: int) -> list[ProbeRecord]:
        ab = combine(a, b)  # raises IncompatiblePatches before spending anything
        live, comps = self.live_set([a, b])
        pid = f"pair-{uuid.uuid4().hex[:10]}"
        out: list[ProbeRecord] = []
        for k in range(repetitions):
            seed = self.base_seed + k
            r0 = await self._run(None, live, seed)
            rec0 = self._record(pid, k, "0", r0, comps, None, seed, None)
            out.append(rec0)
            for cond, op in (("A", a), ("B", b), ("AB", ab)):
                rr = await self._run(op, live, seed)
                out.append(self._record(pid, k, cond, rr, comps, op, seed, rec0.score))
        return out


def interaction_contrasts(records: list[ProbeRecord]) -> list[dict]:
    """Per-replicate J = R_AB - R_A - R_B + R_0 from pair-probe records."""
    by: dict[tuple[str, int], dict[str, float | None]] = defaultdict(dict)
    for r in records:
        by[(r.probe_id, r.replicate)][r.condition] = r.score
    out = []
    for (pid, k), s in sorted(by.items()):
        if all(c in s and s[c] is not None for c in ("0", "A", "B", "AB")):
            out.append({"probe_id": pid, "replicate": k, "R0": s["0"], "RA": s["A"], "RB": s["B"], "RAB": s["AB"],
                        "J": s["AB"] - s["A"] - s["B"] + s["0"]})
    return out
