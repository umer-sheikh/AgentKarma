"""Trace graph, snapshots, replay and probes (mock worker; synthetic fixtures)."""

import asyncio
import json
import random

import pytest

from agentkarma.providers.base import GenerationSettings, ModelProvider, ModelResponse, request_hash
from agentkarma.runtime.graph import export_trace_graph, to_networkx, validate_trace
from agentkarma.runtime.registry import Workspace
from agentkarma.runtime.replay import (
    IncompatiblePatches,
    ProbeHarness,
    ProbeOp,
    affected_agents,
    combine,
    interaction_contrasts,
    replay,
)
from agentkarma.runtime.schemas import TaskContext
from agentkarma.runtime.session import run_task
from agentkarma.runtime.tools import ToolRegistry

TASK = TaskContext(task_id="t1", benchmark="toy", public={"q": "add"})
SET = GenerationSettings(max_output_tokens=64)


class ComputingMock(ModelProvider):
    """Deterministic worker whose outputs depend on the delivered inputs (so interventions propagate).
    With noise>0 the join agent adds seeded random noise: stochastic, but reproducible per seed."""

    name = "computing-mock"

    def __init__(self, a=2, b=3, noise=0.0):
        self.model_id = "mock"
        self.a, self.b, self.noise = a, b, noise
        self.calls: list[tuple[str, int]] = []

    def generate(self, messages, settings):
        agent = settings.extra["agent_id"]
        self.calls.append((agent, settings.seed))
        body = json.loads(messages[-1]["content"]) if messages[-1]["content"].startswith("{") else {}
        inbox = body.get("inbox", [])
        if agent == "planner":
            out = {"plan": "p", "route_b": True}
        elif agent == "a":
            o = {"value": self.a, "unit": "cm"}
            out = {"action": "final", "output": o} if body.get("tools") else o
        elif agent == "b":
            out = {"value": self.b}
        elif agent == "join":
            tot = sum(m["payload"].get("value") or 0 for m in inbox)
            if self.noise and random.Random(settings.seed).random() < self.noise:
                tot += 1
            out = {"total": tot}
        else:
            tot = next((m["payload"]["total"] for m in inbox if "total" in m["payload"]), -1)
            out = {"answer": tot, "verdict": "accept"}
        text = json.dumps(out)
        return ModelResponse(text=text, usage={"input_tokens": 10, "output_tokens": 5}, model_id=self.model_id,
                             latency_ms=0, finish_reason="stop", request_hash=request_hash(self.model_id, messages, settings),
                             provider=self.name)


def score10(final):
    return 1.0 if final and final.get("answer") == 10 else 0.0


def base_run(ws_dir, prov):
    return asyncio.run(run_task(ws_dir, prov, TASK, tools=ToolRegistry(), settings=SET))


def test_trace_validation_and_export(toy_ws, tmp_path):
    r = base_run(toy_ws, ComputingMock())
    edges = [e.id for e in Workspace(toy_ws).spec.edges if not e.feedback]
    v = validate_trace(r.trace.events, edges)
    assert v.ok, v.errors
    assert v.stats["edge_coverage"] == 1.0 and v.stats["frac_events_reaching_final"] > 0.5
    g = to_networkx(r.trace.events)
    types = {d["type"] for *_, d in g.edges(data=True)}
    assert {"produced", "consumed", "derived_from", "control_dependency"} <= types
    assert all(not d["observed"] for *_, d in g.edges(data=True) if d["type"] == "precedes")
    paths = export_trace_graph(r.trace.events, tmp_path / "t1")
    assert all(p.exists() and p.stat().st_size > 0 for p in paths.values())
    # corrupt: parent pointing forward must be caught
    bad = [e.model_copy(deep=True) for e in r.trace.events]
    bad[2].parent_ids = [bad[5].event_id]
    assert not validate_trace(bad).ok


def test_snapshots_capture_inputs(toy_ws):
    r = base_run(toy_ws, ComputingMock())
    ids = [s.snapshot_id for s in r.snapshots]
    assert ids == ["t1:planner:r0", "t1:a:r0", "t1:b:r0", "t1:join:r0", "t1:final:r0"]
    join = next(s for s in r.snapshots if s.agent_id == "join")
    assert len(join.inbox) == 2 and join.event_index > 0
    r2 = base_run(toy_ws, ComputingMock())
    assert [s.state_hash for s in r.snapshots] == [s.state_hash for s in r2.snapshots]


def test_noop_replay_all_recorded_is_identical_and_original_untouched(toy_ws):
    prov = ComputingMock()
    r = base_run(toy_ws, prov)
    before = r.trace.prefix_hash()
    n_calls = len(prov.calls)
    rr = asyncio.run(replay(r, Workspace(toy_ws), TASK, prov, live_agents=set(), settings=SET))
    assert rr.first_divergence == len(r.trace.events) and rr.prefix_identical
    assert rr.provider_stats["live_calls"] == 0 and rr.provider_stats["replayed_calls"] == 5
    assert len(prov.calls) == n_calls  # no model calls made
    assert r.trace.prefix_hash() == before  # original trajectory not mutated
    assert rr.run.trace.prefix_hash() == before


def test_output_override_replays_only_descendants(toy_ws):
    prov = ComputingMock()
    r = base_run(toy_ws, prov)
    live = affected_agents(Workspace(toy_ws).spec, ["agent:a"], include_self=False)
    assert live == {"join", "final"}
    rr = asyncio.run(replay(r, Workspace(toy_ws), TASK, prov, live_agents=live, settings=SET,
                            overrides={("a", 0): {"value": 7, "unit": "cm"}}))
    assert rr.run.final_output["answer"] == 10
    st = rr.provider_stats
    assert st["live_calls"] == 2 and st["replayed_calls"] == 2 and st["hash_mismatch"] == 0  # planner, b replayed
    first_a = next(e.index for e in r.trace.events if e.agent_id == "a" and e.kind == "model_call")
    assert rr.prefix_identical and rr.first_divergence == first_a
    assert rr.changed_event_ids and all(e.startswith("t1:e") for e in rr.changed_event_ids)


def test_incomplete_dependency_falls_back_to_live(toy_ws):
    prov = ComputingMock()
    r = base_run(toy_ws, prov)
    # wrongly claim nothing downstream is affected: join's request no longer matches -> live
    rr = asyncio.run(replay(r, Workspace(toy_ws), TASK, prov, live_agents=set(), settings=SET,
                            overrides={("a", 0): {"value": 7, "unit": "cm"}}))
    assert rr.provider_stats["hash_mismatch"] == 2  # join and final went live
    assert rr.run.final_output["answer"] == 10


def test_component_patch_probe_with_matched_noop(toy_ws):
    prov = ComputingMock()
    r = base_run(toy_ws, prov)
    ws = Workspace(toy_ws)
    harness = (toy_ws / "harness.py").read_text()
    # feasible contract patch on edge a->join: scale the value (a deterministic, legal adapter change)
    op = ProbeOp(name="scale", files={"harness.py": harness.replace(
        '"value": payload.get("value")', '"value": payload.get("value") * 2 + 1')}, components=["edge:a->join"])
    ph = ProbeHarness(original=r, workspace=ws, task=TASK, provider=prov, settings=SET, score_fn=score10)
    live, comps = ph.live_set([op])
    assert comps == ["edge:a->join"] and live == {"join", "final"}
    recs = asyncio.run(ph.probe(op, repetitions=3))
    assert [x.condition for x in recs] == ["noop", "intervention"] * 3
    noop, inter = recs[0], recs[1]
    assert noop.delta is None and noop.score == 0.0 and inter.score == 0.0  # 2*2+1+3 = 8, still wrong
    assert inter.delta == 0.0 and inter.patch_hash and inter.prefix_identical
    assert all(x.cost_live_calls == 2 for x in recs)  # both conditions charged
    assert recs[0].seed == recs[1].seed and recs[2].seed != recs[0].seed  # paired seeds per replicate


def test_pair_probe_interaction_contrast(toy_ws):
    prov = ComputingMock(a=2, b=3)
    r = base_run(toy_ws, prov)
    ph = ProbeHarness(original=r, workspace=Workspace(toy_ws), task=TASK, provider=prov, settings=SET,
                      score_fn=score10)
    A = ProbeOp(name="fixA", overrides={"a@0": {"value": 5, "unit": "cm"}})
    B = ProbeOp(name="fixB", overrides={"b@0": {"value": 5}})
    recs = asyncio.run(ph.pair_probe(A, B, repetitions=2))
    J = interaction_contrasts(recs)
    assert len(J) == 2 and all(j["R0"] == 0 and j["RA"] == 0 and j["RB"] == 0 and j["RAB"] == 1 and j["J"] == 1
                               for j in J)


def test_incompatible_pair_rejected_before_spending():
    A = ProbeOp(name="a", files={"harness.py": "x = 1"})
    B = ProbeOp(name="b", files={"harness.py": "x = 2"})
    with pytest.raises(IncompatiblePatches):
        combine(A, B)


def test_stochastic_noop_repetitions_are_not_cached(toy_ws):
    prov = ComputingMock(a=5, b=5, noise=0.5)
    r = asyncio.run(run_task(toy_ws, prov, TASK, tools=ToolRegistry(), settings=SET.model_copy(update={"seed": 0})))
    ph = ProbeHarness(original=r, workspace=Workspace(toy_ws), task=TASK, provider=prov, settings=SET,
                      score_fn=score10, base_seed=100)
    op = ProbeOp(name="none", overrides={"b@0": {"value": 5}})  # identical output: a pure no-op intervention
    n0 = len(prov.calls)
    recs = asyncio.run(ph.probe(op, repetitions=6))
    live_join_calls = [c for c in prov.calls[n0:] if c[0] == "join"]
    assert len(live_join_calls) == 12  # every repetition of both conditions sampled live
    noop_scores = [x.score for x in recs if x.condition == "noop"]
    assert len(set(noop_scores)) == 2  # seeded noise makes no-op replays genuinely vary
    # common random numbers: identical inputs + same seed -> same sample in both arms
    assert all(x.delta == 0.0 for x in recs if x.condition == "intervention")


def test_replay_with_tools_reuses_recordings_and_requires_registry(toy_ws):
    from agentkarma.providers.mock import MockProvider
    from agentkarma.runtime.tools import Tool

    def reg():
        r = ToolRegistry()
        r.register(Tool("lookup", "look up", {"type": "object", "properties": {"k": {"type": "string"}}, "required": ["k"]},
                        lambda st, k: {"v": st["kv"][k]}))
        return r

    script = {"planner": [{"plan": "p", "route_b": True}],
              "a": [{"action": "tool", "tool": "lookup", "args": {"k": "x"}}, {"action": "final", "output": {"value": 7, "unit": "m"}}],
              "b": [{"value": 3}], "join": [{"total": 10}], "final": [{"answer": 10, "verdict": "accept"}]}
    r = asyncio.run(run_task(toy_ws, MockProvider(script), TASK, tools=reg(), tool_state={"kv": {"x": 7}}, settings=SET))
    with pytest.raises(ValueError, match="tool registry"):
        asyncio.run(replay(r, Workspace(toy_ws), TASK, MockProvider({}), live_agents=set(), settings=SET))
    rr = asyncio.run(replay(r, Workspace(toy_ws), TASK, MockProvider({}), live_agents=set(), settings=SET, tools=reg(),
                            tool_state_factory=lambda: {"kv": {"x": 7}}))
    assert rr.provider_stats["hash_mismatch"] == 0 and rr.provider_stats["live_calls"] == 0
    assert rr.first_divergence == len(r.trace.events) and rr.run.final_output == {"answer": 10, "verdict": "accept"}
