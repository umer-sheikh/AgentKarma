"""Temporal execution graph: validation, typed dependency edges, export (JSON/GraphML/DOT).

Edges derived from recorded `parent_ids` are *observed* dependencies. `precedes` edges (consecutive
event order within an agent) are *inferred* and marked as such. Temporal order is not taken to mean
causation.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import networkx as nx

from agentkarma.runtime.schemas import TraceEvent


@dataclass
class TraceValidation:
    ok: bool
    errors: list[str] = field(default_factory=list)
    stats: dict[str, float] = field(default_factory=dict)


def _edge_type(parent: TraceEvent, child: TraceEvent) -> str:
    pk, ck = parent.kind, child.kind
    if ck == "message_delivered" or ck == "message_dropped":
        return "produced"
    if pk == "message_delivered" and ck == "agent_invocation":
        return "consumed"
    if pk == "tool_call" and ck == "tool_result":
        return "tool_result_for"
    if ck == "action" or ck == "task_end":
        return "control_dependency"
    return "derived_from"


def validate_trace(events: list[TraceEvent], workflow_edges: list[str] | None = None) -> TraceValidation:
    errs: list[str] = []
    by_id: dict[str, TraceEvent] = {}
    for i, e in enumerate(events):
        if e.index != i:
            errs.append(f"event {e.event_id}: index {e.index} != position {i}")
        if e.event_id in by_id:
            errs.append(f"duplicate event id {e.event_id}")
        by_id[e.event_id] = e
    for e in events:
        for p in e.parent_ids:
            if p not in by_id:
                errs.append(f"{e.event_id}: unknown parent {p}")
            elif by_id[p].index >= e.index:
                errs.append(f"{e.event_id}: parent {p} is not earlier")
    # delivery/consumption consistency
    for e in events:
        if e.kind == "agent_invocation":
            for mid in e.info.get("consumed_message_ids", []):
                m = by_id.get(mid)
                if m is None or m.kind != "message_delivered":
                    errs.append(f"{e.event_id}: consumed id {mid} is not a delivered message")
                elif m.agent_id != e.agent_id:
                    errs.append(f"{e.event_id}: consumed message {mid} addressed to {m.agent_id}")
        if e.kind == "message_delivered":
            for p in e.parent_ids:
                if by_id.get(p) is not None and by_id[p].kind != "agent_output":
                    errs.append(f"{e.event_id}: delivered message parent {p} is not an agent_output")
    if events and events[0].kind != "task_start":
        errs.append("first event is not task_start")
    if events and events[-1].kind != "task_end":
        errs.append("last event is not task_end")
    stats = graph_stats(events, workflow_edges)
    return TraceValidation(ok=not errs, errors=errs, stats=stats)


def to_networkx(events: list[TraceEvent], include_inferred: bool = True) -> nx.DiGraph:
    g = nx.DiGraph()
    by_id = {e.event_id: e for e in events}
    for e in events:
        g.add_node(e.event_id, index=e.index, kind=e.kind, agent=e.agent_id or "", component=e.component_id or "",
                   status=e.status, round=e.round)
    for e in events:
        for p in e.parent_ids:
            if p in by_id:
                g.add_edge(p, e.event_id, type=_edge_type(by_id[p], e), observed=True)
    if include_inferred:
        last_by_agent: dict[str, str] = {}
        for e in events:
            if e.agent_id and e.kind not in ("message_delivered", "message_dropped"):
                prev = last_by_agent.get(e.agent_id)
                if prev is not None and not g.has_edge(prev, e.event_id):
                    g.add_edge(prev, e.event_id, type="precedes", observed=False)
                last_by_agent[e.agent_id] = e.event_id
    return g


def graph_stats(events: list[TraceEvent], workflow_edges: list[str] | None = None) -> dict[str, float]:
    g = to_networkx(events, include_inferred=False)
    finals = [e.event_id for e in events if e.kind == "action"]
    reach = set()
    for f in finals:
        reach |= nx.ancestors(g, f) | {f}
    delivered_edges = {e.component_id for e in events if e.kind == "message_delivered"}
    stats = {
        "n_events": len(events),
        "n_observed_edges": g.number_of_edges(),
        "frac_events_reaching_final": (len(reach) / len(events)) if events else 0.0,
        "n_model_calls": sum(e.kind == "model_call" for e in events),
        "n_messages_delivered": sum(e.kind == "message_delivered" for e in events),
        "n_messages_dropped": sum(e.kind == "message_dropped" for e in events),
        "n_validation_fail": sum(e.kind == "validation" and e.status == "fail" for e in events),
    }
    if workflow_edges:
        stats["edge_coverage"] = len(delivered_edges & set(workflow_edges)) / len(workflow_edges)
    return stats


def export_trace_graph(events: list[TraceEvent], out_stem: Path) -> dict[str, Path]:
    """Write <stem>.graph.json, <stem>.graphml and <stem>.dot."""
    g = to_networkx(events)
    out_stem.parent.mkdir(parents=True, exist_ok=True)
    paths = {"json": out_stem.with_suffix(".graph.json"), "graphml": out_stem.with_suffix(".graphml"),
             "dot": out_stem.with_suffix(".dot")}
    paths["json"].write_text(json.dumps(nx.node_link_data(g, edges="links"), indent=1, default=str))
    nx.write_graphml(g, paths["graphml"])
    colors = {"agent_invocation": "lightblue", "model_call": "white", "agent_output": "palegreen",
              "message_delivered": "gold", "message_dropped": "orange", "tool_call": "plum", "tool_result": "plum",
              "validation": "salmon", "memory_read": "lightgrey", "memory_write": "lightgrey",
              "task_start": "grey", "task_end": "grey", "action": "red"}
    lines = ["digraph trace {", "  rankdir=LR; node [style=filled, shape=box, fontsize=9];"]
    for n, d in g.nodes(data=True):
        label = f"{d['index']}:{d['kind']}\\n{d['agent']}" + (f"\\n{d['status']}" if d["status"] not in ("ok",) else "")
        lines.append(f'  "{n}" [label="{label}", fillcolor="{colors.get(d["kind"], "white")}"];')
    for u, v, d in g.edges(data=True):
        style = "solid" if d.get("observed") else "dashed"
        lines.append(f'  "{u}" -> "{v}" [label="{d["type"]}", style={style}, fontsize=7];')
    lines.append("}")
    paths["dot"].write_text("\n".join(lines))
    return paths
