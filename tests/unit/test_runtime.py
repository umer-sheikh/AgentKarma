"""Runtime tests with the deterministic mock worker (synthetic fixtures; not results)."""

import asyncio

import pytest
import yaml

from agentkarma.providers.mock import MockProvider
from agentkarma.runtime.agent import extract_json
from agentkarma.runtime.registry import Workspace
from agentkarma.runtime.scheduler import Scheduler
from agentkarma.runtime.schemas import TaskContext
from agentkarma.runtime.session import make_context, run_task
from agentkarma.runtime.tools import Tool, ToolRegistry

TASK = TaskContext(task_id="t1", benchmark="toy", public={"q": "add"})


def tools():
    reg = ToolRegistry()
    reg.register(Tool("lookup", "look up a value", {"type": "object", "properties": {"k": {"type": "string"}},
                                                   "required": ["k"]}, lambda st, k: {"v": st["kv"][k]}))
    reg.register(Tool("explode", "always fails", {"type": "object"}, lambda st: 1 / 0))
    return reg


def happy_script(**over):
    s = {
        "planner": [{"plan": "p", "route_b": True}],
        "a": [{"action": "final", "output": {"value": 2, "unit": "cm"}}],
        "b": [{"value": 3}],
        "join": [{"total": 5}],
        "final": [{"answer": 5, "verdict": "accept"}],
    }
    s.update(over)
    return s


def run(ws, script, **kw):
    return asyncio.run(run_task(ws, MockProvider(script), TASK, tools=tools(), tool_state={"kv": {"x": 7}}, **kw))


def kinds(r):
    return [e.kind for e in r.trace.events]


def test_fan_out_fan_in_and_final(toy_ws):
    r = run(toy_ws, happy_script())
    assert r.status == "ok" and r.final_output == {"answer": 5, "verdict": "accept"}
    ev = r.trace.events
    assert ev[0].kind == "task_start" and ev[-1].kind == "task_end"
    # join consumed exactly the two delivered messages (fan-in) from a and b
    inv = next(e for e in ev if e.kind == "agent_invocation" and e.agent_id == "join")
    delivered = {e.event_id for e in ev if e.kind == "message_delivered" and e.agent_id == "join"}
    assert set(inv.parent_ids) == delivered and len(delivered) == 2
    # a and b are in the same level; commit order follows topological node order (a before b)
    a_inv = next(e.index for e in ev if e.kind == "agent_invocation" and e.agent_id == "a")
    b_inv = next(e.index for e in ev if e.kind == "agent_invocation" and e.agent_id == "b")
    assert a_inv < b_inv
    # parents always point to earlier events; ids unique
    pos = {e.event_id: e.index for e in ev}
    assert len(pos) == len(ev)
    assert all(pos[p] < e.index for e in ev for p in e.parent_ids)


def test_trace_is_deterministic(toy_ws):
    h1 = run(toy_ws, happy_script()).trace.prefix_hash()
    h2 = run(toy_ws, happy_script()).trace.prefix_hash()
    assert h1 == h2


def test_tool_call_adapter_and_failed_tool(toy_ws):
    r = run(toy_ws, happy_script(a=[
        {"action": "tool", "tool": "explode", "args": {}},
        {"action": "tool", "tool": "lookup", "args": {"k": "x"}},
        {"action": "final", "output": {"value": 7, "unit": "m"}},
    ]))
    trs = [e for e in r.trace.events if e.kind == "tool_result"]
    assert [t.status for t in trs] == ["error", "ok"]
    assert r.trace.store.get(trs[1].payload_ref) == {"raw": {"v": 7}, "adapted": {"value": 7}, "adapter": "adapt_lookup"}
    assert r.status == "ok"


def test_tool_not_permitted(toy_ws):
    r = run(toy_ws, happy_script(a=[{"action": "tool", "tool": "lookup", "args": {"k": "missing"}},
                                    {"action": "final", "output": {"value": 1}}]))
    tr = next(e for e in r.trace.events if e.kind == "tool_result")
    assert tr.status == "error"


def test_invalid_json_retry_charged_once(toy_ws):
    r = run(toy_ws, happy_script(join=["not json at all", {"total": 5}]))
    join = r.outputs["join"][0]
    assert join.status == "ok" and join.model_calls == 2
    assert any(e.kind == "validation" and e.status == "fail" and e.agent_id == "join" for e in r.trace.events)
    assert r.worker_usage["calls"] == 6  # 5 agents + 1 retry


def test_schema_failure_propagates_as_error_envelope(toy_ws):
    r = run(toy_ws, happy_script(join=["{bad", "{still bad"]))
    assert r.outputs["join"][0].status == "schema_error"
    msg = next(e for e in r.trace.events if e.kind == "message_delivered" and e.agent_id == "final")
    assert msg.status == "schema_error"


def test_absent_context_condition_false(toy_ws):
    r = run(toy_ws, happy_script(planner=[{"plan": "p", "route_b": False}]))
    drops = [e for e in r.trace.events if e.kind == "message_dropped"]
    assert len(drops) == 1 and drops[0].component_id == "edge:planner->b"
    b_out = r.outputs["b"][0]
    assert b_out.status == "abstain" and b_out.error == "skipped" and b_out.model_calls == 0
    inv = next(e for e in r.trace.events if e.kind == "agent_invocation" and e.agent_id == "join")
    assert len(inv.parent_ids) == 1  # only a's message arrived


def test_contract_violation_logged_not_fixed(toy_ws):
    # mutate the contract so the unit field is dropped (a serialization fault)
    h = toy_ws / "harness.py"
    h.write_text(h.read_text().replace('"unit": payload.get("unit", "?")', '"dropped": True'))
    r = run(toy_ws, happy_script())
    v = [e for e in r.trace.events if e.kind == "validation" and e.component_id == "edge:a->join"]
    assert v and v[0].info["missing_fields"] == ["unit"]


def test_bounded_cycle_terminates(toy_ws):
    cfg = yaml.safe_load((toy_ws / "network.yaml").read_text())
    cfg["max_feedback_rounds"] = 2
    (toy_ws / "network.yaml").write_text(yaml.safe_dump(cfg))
    always_revise = {"answer": 5, "verdict": "revise"}
    r = run(toy_ws, happy_script(join=[{"total": 5}] * 3, final=[always_revise] * 3))
    assert r.rounds == 2
    assert len(r.outputs["join"]) == 3 and len(r.outputs["final"]) == 3
    # a and b are not descendants of the feedback target, so they ran once
    assert len(r.outputs["a"]) == 1 and len(r.outputs["b"]) == 1
    # in round 1, join consumed the feedback message plus the round-0 messages from a and b
    inv1 = [e for e in r.trace.events if e.kind == "agent_invocation" and e.agent_id == "join" and e.round == 1][0]
    assert len(inv1.parent_ids) == 3


def test_duplicate_delivery_dropped(toy_ws):
    ws = Workspace(toy_ws)
    rt = make_context(ws, MockProvider(happy_script()), tools=tools(), tool_state={"kv": {}})
    sch = Scheduler(rt)
    r = asyncio.run(sch.run(TASK))
    edge = next(e for e in ws.spec.edges if e.id == "edge:join->final")
    out = r.outputs["join"][0]
    seen: set[str] = set()
    first = sch._deliver(r.trace, edge, out, TASK, 5, seen)
    second = sch._deliver(r.trace, edge, out, TASK, 5, seen)
    assert first is not None and second is None
    assert r.trace.events[-1].kind == "message_dropped" and r.trace.events[-1].status == "duplicate"


def test_worker_budget_exhaustion_stops_cleanly(toy_ws):
    cfg = yaml.safe_load((toy_ws / "network.yaml").read_text())
    cfg["worker_budget"]["max_calls"] = 2
    (toy_ws / "network.yaml").write_text(yaml.safe_dump(cfg))
    r = run(toy_ws, happy_script())
    assert r.worker_usage["calls"] == 2
    assert r.outputs["join"][0].status == "budget_exhausted"
    assert r.status == "error" or r.status != "ok"


def test_memory_read_write_events(toy_ws):
    r = run(toy_ws, happy_script(), memory={"notes": {"old": 1}})
    reads = [e for e in r.trace.events if e.kind == "memory_read"]
    writes = [e for e in r.trace.events if e.kind == "memory_write"]
    assert reads and reads[0].status == "ok"
    assert writes and r.trace.store.get(writes[0].payload_ref)["value"] == {"last_total": 5}


def test_component_versions_change_only_for_edited_component(toy_ws):
    v1 = Workspace(toy_ws).component_versions()
    h = toy_ws / "harness.py"
    h.write_text(h.read_text().replace('return {"value": result["v"]}', 'return {"value": result["v"], "x": 1}'))
    v2 = Workspace(toy_ws).component_versions()
    changed = {k for k in v1 if v1[k] != v2[k]}
    assert changed == {"agent:a"}


def test_dag_validation_rejects_unmarked_cycle(toy_ws):
    cfg = yaml.safe_load((toy_ws / "network.yaml").read_text())
    for e in cfg["edges"]:
        e.pop("feedback", None)
    (toy_ws / "network.yaml").write_text(yaml.safe_dump(cfg))
    with pytest.raises(ValueError, match="DAG"):
        Workspace(toy_ws)


@pytest.mark.parametrize("text,expected", [
    ('{"a": 1}', {"a": 1}),
    ('```json\n{"a": 2}\n```', {"a": 2}),
    ('Sure! {"a": {"b": "}"}} trailing', {"a": {"b": "}"}}),
    ('<think>hmm</think>{"a": 3}', {"a": 3}),
])
def test_extract_json(text, expected):
    assert extract_json(text) == expected


def test_extract_json_failure():
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_constant_dependency_changes_only_users(toy_ws):
    h = toy_ws / "harness.py"
    h.write_text(h.read_text().replace("import json\n", "import json\n\nFIELDS = ['value', 'unit']\n", 1).replace(
        'return {"value": payload.get("value"), "unit": payload.get("unit", "?")}',
        "return {k: payload.get(k, '?') for k in FIELDS}"))
    v1 = Workspace(toy_ws).component_versions()
    h.write_text(h.read_text().replace("FIELDS = ['value', 'unit']", "FIELDS = ['value']"))
    v2 = Workspace(toy_ws).component_versions()
    assert {k for k in v1 if v1[k] != v2[k]} == {"edge:a->join"}
