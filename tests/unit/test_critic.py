"""Critic input construction and vote validation (mock provider; synthetic fixture)."""

import asyncio
import json

from agentkarma.credit.critic import Critic, build_input
from agentkarma.providers.mock import MockProvider
from agentkarma.runtime.registry import Workspace
from agentkarma.runtime.schemas import TaskContext
from agentkarma.runtime.session import run_task
from agentkarma.runtime.tools import ToolRegistry

TASK = TaskContext(task_id="t1", benchmark="toy", public={"q": "add"})
SCRIPT = {"planner": [{"plan": "p", "route_b": True}], "a": [{"value": 2, "unit": "cm"}], "b": [{"value": 3}],
          "join": [{"total": 5}], "final": [{"answer": 5, "verdict": "accept"}]}


def setup(toy_ws):
    ws = Workspace(toy_ws)
    r = asyncio.run(run_task(ws, MockProvider(SCRIPT), TASK, tools=ToolRegistry()))
    ci = build_input(r.trace.events, r.trace.store, ws, TASK.public, {"success": 0.0}, "toy")
    return ws, r, ci


def v(**kw):
    base = {"component_id": "edge:a->join", "version": "", "event_ids": ["e1"], "category": "serialization",
            "role": "interface", "signed_credit": -0.8, "local_correctness": False, "confidence": 0.7, "unknown": False,
            "evidence": "unit dropped", "role_violation": "", "proposed_probe": "restore unit", "alternatives": []}
    base.update(kw)
    return base


def test_input_contains_components_trace_and_no_labels(toy_ws):
    ws, r, ci = setup(toy_ws)
    assert "COMPONENTS" in ci.text and "edge:a->join" in ci.text and "TRACE" in ci.text
    assert set(ci.event_index) == {f"e{e.index}" for e in r.trace.events}
    assert "context received" in ci.text and "OUTCOME" in ci.text


def test_vote_validation_and_retry(toy_ws):
    ws, r, ci = setup(toy_ws)
    ver = ci.components["edge:a->join"][:19]
    good = v(version=ver, event_ids=[next(k for k in ci.event_index if k != "e0")])
    bad_comp = v(component_id="agent:ghost", version=ver)
    bad_event = v(version=ver, event_ids=["e999"])
    bad_ver = v(version="sha256:deadbeef0000")
    bad_range = v(version=ver, signed_credit=-3)
    resp = {"task_id": "t1", "summary": "s", "votes": [good, bad_comp, bad_event, bad_ver, bad_range]}
    prov = MockProvider({"critic": ["not json", resp]})
    res = Critic(prov).review(ci)
    assert res.status == "ok" and res.attempts == 2  # one retry after invalid JSON
    assert len(res.votes) == 1 and res.votes[0]["version"] == ci.components["edge:a->join"]
    assert res.votes[0]["event_ids"][0].startswith("t1:e")
    reasons = [" ".join(b["reasons"]) for b in res.rejected]
    assert any("unknown component" in x for x in reasons) and any("unknown event" in x for x in reasons)
    assert any("version" in x for x in reasons) and any("signed_credit" in x for x in reasons)


def test_abstain_after_two_invalid_responses(toy_ws):
    ws, r, ci = setup(toy_ws)
    res = Critic(MockProvider({"critic": ["nope", json.dumps({"votes": "x"})]})).review(ci)
    assert res.status == "abstain" and res.votes == [] and res.attempts == 2
