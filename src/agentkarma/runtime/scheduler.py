"""Thin async scheduler over a typed agent graph.

- Non-feedback edges form a DAG and are run level by level. Agents in a level run concurrently
  (they share one worker server), but their buffered events are committed in a fixed node order,
  so the trace is deterministic given the same model outputs.
- Each edge applies its contract (editable adapter), checks required fields (logged, not fixed),
  evaluates its routing condition, and deduplicates identical deliveries within a round.
- Non-ok agent outputs propagate downstream as explicit error envelopes.
- Feedback edges re-run the recipient and its descendants, at most `max_feedback_rounds` times.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

import networkx as nx

from agentkarma.runtime.agent import Agent, RunContext
from agentkarma.runtime.schemas import AgentOutput, EdgeSpec, MessageEnvelope, TaskContext
from agentkarma.runtime.snapshot import Snapshot, capture
from agentkarma.runtime.trace import TraceRecorder
from agentkarma.utils import sha256_obj


@dataclass
class TaskRun:
    task_id: str
    status: str
    final_output: dict[str, Any] | None
    outputs: dict[str, list[AgentOutput]]
    trace: TraceRecorder
    worker_usage: dict[str, int]
    rounds: int
    elapsed_ms: float
    deliveries: list[MessageEnvelope] = field(default_factory=list)
    snapshots: list[Snapshot] = field(default_factory=list)


class Scheduler:
    def __init__(self, rt: RunContext):
        self.rt = rt
        self.spec = rt.workspace.spec
        self.agents = {a.id: Agent(a) for a in self.spec.agents}
        g = self.spec.graph()
        self.order = list(nx.lexicographical_topological_sort(g))
        self.levels: list[list[str]] = []
        for gen in nx.topological_generations(g):
            self.levels.append(sorted(gen, key=self.order.index))
        self.in_edges = {a: [e for e in self.spec.edges if e.recipient == a and not e.feedback] for a in self.agents}
        self.out_edges = {a: [e for e in self.spec.edges if e.sender == a] for a in self.agents}
        self.g = g

    # ------------------------------------------------------------------------------------
    def _deliver(self, trace: TraceRecorder, edge: EdgeSpec, out: AgentOutput, task: TaskContext,
                 round_: int, seen: set[str]) -> MessageEnvelope | None:
        cver = self.rt.component_versions.get(edge.id)
        src = [out.output_event_id] if out.output_event_id else []
        if out.status == "ok":
            payload: dict[str, Any] = dict(out.payload or {})
            if edge.condition:
                try:
                    go = bool(self.rt.harness.call(edge.condition, payload, task.public))
                except Exception as e:  # noqa: BLE001
                    trace.emit("validation", parents=src, agent_id=edge.sender, component_id=edge.id,
                               component_version=cver, status="fail", round=round_,
                               info={"stage": "routing", "error": f"{type(e).__name__}: {e}"})
                    go = False
                if not go:
                    trace.emit("message_dropped", parents=src, agent_id=edge.sender, component_id=edge.id,
                               component_version=cver, status="condition_false", round=round_,
                               info={"edge": edge.id, "reason": "condition_false"})
                    return None
            if edge.contract:
                try:
                    payload = self.rt.harness.call(edge.contract, payload)
                except Exception as e:  # noqa: BLE001
                    payload = {"_status": "error", "error": f"contract {edge.contract}: {type(e).__name__}: {e}"}
            missing = [f for f in edge.required_fields if f not in payload]
            if missing and "_status" not in payload:
                trace.emit("validation", parents=src, agent_id=edge.recipient, component_id=edge.id,
                           component_version=cver, status="fail", round=round_,
                           info={"stage": "contract", "missing_fields": missing})
        else:
            payload = {"_status": out.status, "error": out.error}
        key = sha256_obj({"edge": edge.id, "round": round_, "payload": payload})
        if key in seen:
            trace.emit("message_dropped", parents=src, agent_id=edge.sender, component_id=edge.id,
                       component_version=cver, status="duplicate", round=round_,
                       info={"edge": edge.id, "reason": "duplicate"})
            return None
        seen.add(key)
        ev = trace.emit("message_delivered", parents=src, payload=payload, agent_id=edge.recipient,
                        component_id=edge.id, component_version=cver, schema_version=edge.schema_version,
                        status="ok" if "_status" not in payload else payload["_status"], round=round_,
                        input_hash=sha256_obj(payload), info={"edge": edge.id, "sender": edge.sender})
        return MessageEnvelope(message_id=ev.event_id, task_id=task.task_id, sender=edge.sender,
                               recipient=edge.recipient, schema_version=edge.schema_version, payload=payload,
                               source_event_ids=tuple(src), created_event_index=ev.index, edge_id=edge.id,
                               round=round_)

    async def _run_round(self, trace: TraceRecorder, task: TaskContext, round_: int, to_run: set[str],
                         inbox: dict[str, list[MessageEnvelope]], outputs: dict[str, list[AgentOutput]],
                         deliveries: list[MessageEnvelope], snapshots: list[Snapshot]) -> None:
        seen: set[str] = set()
        for level in self.levels:
            ready = []
            for a in level:
                if a not in to_run:
                    continue
                if a in self.spec.entry or inbox.get(a):
                    ready.append(a)
                else:
                    ev = trace.emit("agent_output", agent_id=a, component_id=f"agent:{a}",
                                    component_version=self.rt.component_versions.get(f"agent:{a}"),
                                    status="skipped", round=round_, info={"reason": "no inputs delivered"})
                    outputs.setdefault(a, []).append(AgentOutput(agent_id=a, status="abstain", error="skipped",
                                                                 output_event_id=ev.event_id))
            if not ready:
                continue
            for a in ready:
                snapshots.append(capture(
                    task.task_id, a, round_, len(trace.events),
                    [{"message_id": m.message_id, "sender": m.sender, "edge": m.edge_id, "payload": m.payload}
                     for m in inbox.get(a, [])],
                    self.rt.memory.snapshot(), self.rt.budget.snapshot(), self.rt.tool_state))
            results = await asyncio.gather(*(self.agents[a].execute(list(inbox.get(a, [])), task, self.rt, round_)
                                             for a in ready))
            for a, (out, pend) in zip(ready, results, strict=True):
                trace.commit(pend)
                out.output_event_id = trace.resolve(out.output_event_id) if out.output_event_id else None
                outputs.setdefault(a, []).append(out)
            for a, (out, _) in zip(ready, results, strict=True):
                for e in self.out_edges[a]:
                    if e.feedback:
                        continue
                    if e.recipient not in to_run:
                        continue
                    env = self._deliver(trace, e, out, task, round_, seen)
                    if env is not None:
                        inbox.setdefault(e.recipient, []).append(env)
                        deliveries.append(env)

    async def run(self, task: TaskContext, sink_events: bool = False) -> TaskRun:
        t0 = time.perf_counter()
        trace = TraceRecorder(self.rt.run_id, task.task_id, self.rt.network_version, self.rt.store)
        trace.emit("task_start", payload={"task_id": task.task_id, "benchmark": task.benchmark,
                                          "public": task.public},
                   info={"component_versions": self.rt.component_versions, "seed": task.seed})
        outputs: dict[str, list[AgentOutput]] = {}
        deliveries: list[MessageEnvelope] = []
        inbox: dict[str, list[MessageEnvelope]] = {}
        snapshots: list[Snapshot] = []
        await self._run_round(trace, task, 0, set(self.agents), inbox, outputs, deliveries, snapshots)
        rounds = 0
        while rounds < self.spec.max_feedback_rounds:
            fired = []
            for e in self.spec.edges:
                if not e.feedback or e.sender not in outputs:
                    continue
                out = outputs[e.sender][-1]
                if out.status != "ok":
                    continue
                env = self._deliver(trace, e, out, task, rounds + 1, set())
                if env is not None:
                    fired.append(env)
                    deliveries.append(env)
            if not fired:
                break
            rounds += 1
            rerun: set[str] = set()
            for env in fired:
                rerun |= {env.recipient} | nx.descendants(self.g, env.recipient)
            new_inbox: dict[str, list[MessageEnvelope]] = {}
            for a in rerun:
                # keep messages from senders that are not re-run; re-run senders deliver fresh ones
                new_inbox[a] = [m for m in inbox.get(a, []) if m.sender not in rerun]
            for env in fired:
                new_inbox.setdefault(env.recipient, []).append(env)
            inbox = {**inbox, **new_inbox}
            await self._run_round(trace, task, rounds, rerun, inbox, outputs, deliveries, snapshots)

        term = outputs.get(self.spec.terminal, [])
        final = term[-1] if term else None
        status = final.status if final else "no_terminal_output"
        act = trace.emit("action", parents=[final.output_event_id] if final and final.output_event_id else [],
                         payload=final.payload if final else None, agent_id=self.spec.terminal,
                         component_id=f"agent:{self.spec.terminal}", status=status,
                         info={"final": True})
        trace.emit("task_end", parents=[act.event_id], status=status,
                   usage=self.rt.budget.snapshot(), info={"rounds": rounds})
        return TaskRun(task_id=task.task_id, status=status,
                       final_output=final.payload if final and final.status == "ok" else None,
                       outputs=outputs, trace=trace, worker_usage=self.rt.budget.snapshot(), rounds=rounds,
                       elapsed_ms=(time.perf_counter() - t0) * 1000, deliveries=deliveries,
                       snapshots=snapshots)
