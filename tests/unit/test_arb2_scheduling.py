"""AgentRepairBench v2, scheduling domain: reference solver, scorer, generator, mutations, tools, harness."""

import asyncio
import importlib.util
import itertools
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from agentkarma.benchmarks.base import assert_public
from agentkarma.benchmarks.repairbench import tools_scheduling as T
from agentkarma.programming.guard import check_harness_source
from agentkarma.providers.mock import MockProvider
from agentkarma.runtime.registry import InProcessHarness, Workspace
from agentkarma.runtime.schemas import TaskContext
from agentkarma.runtime.session import run_task
from agentkarma.runtime.tools import ToolError

ROOT = Path(__file__).resolve().parents[2]
DOM = ROOT / "benchmark_private/repairbench/domains/scheduling"
REF_WS = DOM / "reference_network"
MANIFEST = ROOT / "data/manifests/repairbench_v2_scheduling.json"
REVEALING = ("fault", "bug", "mutat", "inject", "wrong", "drop", "broken", "healthy", "sham", "truncat", "stale",
             "heldout")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


W = _load("arb2_sched_world", DOM / "world.py")
M = _load("arb2_sched_mut", DOM / "mutations.py")


def tiny_world():
    """Hand-built: M-01 shift [0,8]; M-02 shift [1,8] with downtime [2,4) in force (older notice: [5,6)).
    A 2h (both), B 3h (M-01), C 2h release 1 (M-02), D 1h (both); A -> C; B due 3.
    Without due hours: A M-01 [0,2), B M-01 [2,5), C M-02 [4,6) -> makespan 6.
    With B due 3: B M-01 [0,3), A M-01 [3,5), C M-02 [5,7) -> makespan 7 (A on M-02 only fits at [4,6) -> 8)."""
    jobs = [
        {"record_id": "JOB-1", "job_id": "J-A", "title": "a", "booked_hours": 2, "estimate_hours": 2, "earliest_start": 0,
         "eligible_resources": ["M-01", "M-02"], "predecessors": []},
        {"record_id": "JOB-2", "job_id": "J-B", "title": "b", "booked_hours": 3, "estimate_hours": 2, "earliest_start": 0,
         "eligible_resources": ["M-01"], "predecessors": []},
        {"record_id": "JOB-3", "job_id": "J-C", "title": "c", "booked_hours": 2, "estimate_hours": 2, "earliest_start": 1,
         "eligible_resources": ["M-02"], "predecessors": ["J-A"]},
        {"record_id": "JOB-4", "job_id": "J-D", "title": "d", "booked_hours": 1, "estimate_hours": 1, "earliest_start": 0,
         "eligible_resources": ["M-01", "M-02"], "predecessors": []},
    ]
    res = [
        {"record_id": "CAL-1", "resource_id": "M-01", "name": "Lathe 01", "shift_start": 0, "shift_end": 8,
         "downtime_notices": [{"notice_id": "NTC-1", "issued_day": 2, "blocks": []}]},
        {"record_id": "CAL-2", "resource_id": "M-02", "name": "Mill 02", "shift_start": 1, "shift_end": 8,
         "downtime_notices": [{"notice_id": "NTC-2", "issued_day": 1, "blocks": [{"start": 5, "end": 6}]},
                              {"notice_id": "NTC-3", "issued_day": 3, "blocks": [{"start": 2, "end": 4}]}]},
    ]
    brief = {"record_id": "PRJ-1", "project": "p", "dependencies": [{"job_id": "J-A", "successors": ["J-C"]}],
             "due_dates": [{"job_id": "J-B", "due_hour": 3}]}
    w = {"world_id": "t", "seed": 0, "level": 1, "brief": brief, "jobs": jobs, "resources": res, "request": "r"}
    w["public_task"] = {"request": "r", "job_ids": ["J-A", "J-B", "J-C", "J-D"], "resource_ids": ["M-01", "M-02"]}
    return w


def brute_force_makespan(w):
    """Independent check: enumerate every (resource, integer start) per job, keep feasible full schedules
    (per-job options pre-filtered only by the job's own eligibility/shift/downtime/release/due window)."""
    res = {r["resource_id"]: r for r in w["resources"]}
    due = {d["job_id"]: d["due_hour"] for d in w["brief"]["due_dates"]}
    per_job = []
    for j in w["jobs"]:
        opts = []
        for rid in j["eligible_resources"]:
            r = res[rid]
            blocks = W.current_blocks(r)
            for s in range(r["shift_start"], r["shift_end"] + 1):
                e = s + j["booked_hours"]
                if e > r["shift_end"] or s < j["earliest_start"] or e > due.get(j["job_id"], 10 ** 9):
                    continue
                if any(s < b1 and b0 < e for b0, b1 in blocks):
                    continue
                opts.append({"job_id": j["job_id"], "resource_id": rid, "start": s, "end": e})
        per_job.append(opts)
    best = None
    for combo in itertools.product(*per_job):
        mk = max(a["end"] for a in combo)
        if best is not None and mk >= best:
            continue
        valid, feas, _ = W.check_schedule(list(combo), w)
        if valid and feas:
            best = mk
    return best


# ------------------------------------------------------------------------------------------------ solver
def test_solver_hand_computed():
    w = tiny_world()
    sol = W.solve(w)
    assert sol["makespan"] == 7 and sol["makespan_without_due"] == 6
    assert W.check_schedule(sol["schedule"], w)[1]
    assert brute_force_makespan(w) == 7


@pytest.mark.parametrize("seed", [700001, 700002, 700003, 700004])
def test_solver_agrees_with_brute_force_on_generated_worlds(seed):
    w = W.gen_world(seed, "bf", 1)
    assert W.solve(w)["makespan"] == brute_force_makespan(w)


def test_activation_mirror_on_hand_world():
    w = tiny_world()
    out = W.pipeline(w)
    assert W.score(out, w)["success"] == 1.0
    # the older notice ([5,6) instead of [2,4)) lets A run on M-02 at [1,3): infeasible under the notice in force
    assert W.score(W.pipeline(w, notice_pick="oldest"), w)["success"] == 0.0
    # without the due check, the makespan-6 option (B late) is chosen
    assert W.score(W.pipeline(w, verify_due=False), w)["feasible"] == 0.0


# ------------------------------------------------------------------------------------------------ scorer
def _s(rows, mk, proof=("PRJ-1",)):
    return {"assignments": [{"job_id": j, "resource_id": r, "start": s, "end": e} for j, r, s, e in rows],
            "makespan": mk, "proof_ids": list(proof)}


def test_scorer_accepts_equivalent_optimal_schedules():
    w = tiny_world()
    base = [("J-B", "M-01", 0, 3), ("J-A", "M-01", 3, 5), ("J-C", "M-02", 5, 7)]
    for d in [("J-D", "M-02", 1, 2), ("J-D", "M-01", 5, 6), ("J-D", "M-02", 4, 5), ("J-D", "M-01", 6, 7)]:
        s = W.score(_s(base + [d], 7), w)
        assert s["success"] == 1.0 and s["objective_optimal"] == 1.0 and s["proof_ok"] == 1.0, d


def test_scorer_rejects_infeasible_and_suboptimal():
    w = tiny_world()
    ok = [("J-B", "M-01", 0, 3), ("J-A", "M-01", 3, 5), ("J-C", "M-02", 5, 7), ("J-D", "M-02", 1, 2)]
    assert W.score(_s(ok, 7), w)["success"] == 1.0
    cases = {
        "suboptimal": ([("J-B", "M-01", 0, 3), ("J-A", "M-01", 3, 5), ("J-C", "M-02", 6, 8), ("J-D", "M-02", 1, 2)], 8),
        "due violated": ([("J-A", "M-01", 0, 2), ("J-B", "M-01", 2, 5), ("J-C", "M-02", 4, 6), ("J-D", "M-02", 1, 2)], 6),
        "downtime": ([("J-B", "M-01", 0, 3), ("J-A", "M-02", 1, 3), ("J-C", "M-02", 4, 6), ("J-D", "M-01", 3, 4)], 6),
        "dependency": ([("J-B", "M-01", 0, 3), ("J-A", "M-01", 3, 5), ("J-C", "M-02", 4, 6), ("J-D", "M-02", 1, 2)], 6),
        "overlap": ([("J-B", "M-01", 0, 3), ("J-A", "M-01", 2, 4), ("J-C", "M-02", 4, 6), ("J-D", "M-02", 1, 2)], 6),
        "ineligible": ([("J-B", "M-02", 4, 7), ("J-A", "M-01", 0, 2), ("J-C", "M-02", 2, 4), ("J-D", "M-01", 2, 3)], 7),
        "duration": ([("J-B", "M-01", 0, 2), ("J-A", "M-01", 2, 4), ("J-C", "M-02", 4, 6), ("J-D", "M-02", 1, 2)], 6),
        "shift start": ([("J-B", "M-01", 0, 3), ("J-A", "M-01", 3, 5), ("J-C", "M-02", 5, 7), ("J-D", "M-02", 0, 1)], 7),
        "shift": ([("J-B", "M-01", 0, 3), ("J-A", "M-01", 3, 5), ("J-C", "M-02", 7, 9), ("J-D", "M-02", 1, 2)], 9),
    }
    for name, (rows, mk) in cases.items():
        s = W.score(_s(rows, mk), w)
        assert s["success"] == 0.0, name
        if name == "suboptimal":
            assert s["feasible"] == 1.0 and s["objective_optimal"] == 0.0
        else:
            assert s["feasible"] == 0.0, name
    assert W.score(_s(ok, 6), w)["success"] == 0.0 and W.score(_s(ok, 6), w)["makespan_correct"] == 0.0
    assert W.score(_s(ok[:3], 7), w)["valid_record"] == 0.0
    assert W.score(_s(ok + [("J-D", "M-01", 5, 6)], 7), w)["valid_record"] == 0.0
    assert W.score(_s(ok, 7, proof=()), w)["proof_ok"] == 0.0
    assert W.score(None, w)["success"] == 0.0 and W.score({"assignments": "x"}, w)["success"] == 0.0
    assert set(W.score(None, w)) == set(W.METRIC_KEYS) and W.METRIC_KEYS[0] == "success"


# ------------------------------------------------------------------------------------------------ generator
def test_generator_deterministic_and_levels():
    assert W.gen_world(123, "x", 2) == W.gen_world(123, "x", 2)
    assert W.gen_world(123, "x", 2) != W.gen_world(124, "x", 2)
    assert sorted(W.LEVELS) == [1, 2, 3, 4]
    for lv in (1, 2, 3, 4):
        w = W.gen_world(5000 + lv, f"l{lv}", lv)
        assert W.solve(w)["makespan"] is not None
        assert W.score(W.pipeline(w), w)["success"] == 1.0
        ids = [j["record_id"] for j in w["jobs"]] + [r["record_id"] for r in w["resources"]] + [w["brief"]["record_id"]]
        ids += [n["notice_id"] for r in w["resources"] for n in r["downtime_notices"]]
        assert len(ids) == len(set(ids))
        assert set(w["public_task"]) == {"request", "job_ids", "resource_ids"}
        flags = W.activation_flags(w)
        for m in M.MUTATIONS.values():
            assert m["activation"] is None or isinstance(flags[m["activation"]], bool)
    n = [len(W.gen_world(6000 + i, "n", lv)["jobs"]) for lv in (1, 4) for i in range(2)]
    assert n[0] < n[-1]


def test_split_disjointness():
    dev = {W.world_hash(W.gen_world(100000 + i, f"dev_w{i:03d}", 2)) for i in range(6)}
    cal = {W.world_hash(W.gen_world(900000 + 2000 + i, f"cal_w{i:03d}", 2)) for i in range(6)}
    assert len(dev) == 6 and len(cal) == 6 and not dev & cal


# ------------------------------------------------------------------------------------------------ mutations
def test_variant_list():
    assert M.VARIANTS == ["healthy", "sham_refactor", "sham_prompt", "serialization_drop", "wrong_field_mapping",
                          "context_truncation", "stale_memory_selection", "missing_verification_predicate",
                          "wrong_routing_condition", "interacting_pair_a", "interacting_pair_b", "multi_repair",
                          "heldout_boundary", "heldout_ordering"]
    flags = W.activation_flags(W.gen_world(100000, "dev_w000", 2))
    for name in M.VARIANTS:
        m = M.MUTATIONS[name]
        assert m["kind"] in {"control", "sham", "node", "edge", "pair"} and m.get("role", "main") in {"main", "heldout"}
        assert m["activation"] is None or m["activation"] in flags
        assert all(re.fullmatch(r"agent:\w+|edge:\w+->\w+", c) for c in m["components"])
        if m["kind"] == "pair":
            assert len(m["components"]) == 2


@pytest.mark.parametrize("name", M.VARIANTS)
def test_mutation_changes_exactly_declared_components(tmp_path, name):
    base = Workspace(REF_WS).component_versions()
    d = tmp_path / name
    shutil.copytree(REF_WS, d, ignore=shutil.ignore_patterns("__pycache__"))
    before = {p.relative_to(d): p.read_bytes() for p in d.rglob("*") if p.is_file()}
    ref_patch = M.apply(d, name)
    ws = Workspace(d)
    changed = {k for k, v in ws.component_versions().items() if base[k] != v}
    assert changed == set(M.MUTATIONS[name]["components"])
    check_harness_source((d / "harness.py").read_text())
    for p in d.rglob("*"):
        if p.is_file():
            low = p.read_text().lower()
            assert not [t for t in REVEALING if t in low], (name, p.name)
    for rel, content in ref_patch.items():
        (d / rel).write_text(content)
    assert {p.relative_to(d): p.read_bytes() for p in d.rglob("*") if p.is_file()} == before
    assert Workspace(d).component_versions() == base


def test_reference_workspace_clean_and_guarded():
    check_harness_source((REF_WS / "harness.py").read_text())
    for p in REF_WS.rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts:
            low = p.read_text().lower()
            assert not [t for t in REVEALING if t in low], p.name
    spec = Workspace(REF_WS).spec
    assert [a.id for a in spec.agents] == ["planner", "retriever_a", "retriever_b", "integrator", "verifier_finalizer"]
    assert any(a.memory.get("write") for a in spec.agents) and any(a.memory.get("read") for a in spec.agents)
    assert any(e.condition for e in spec.edges)
    assert any(a.context_policy.get("tool_adapters") for a in spec.agents)
    assert any(a.output_validator for a in spec.agents)


# ------------------------------------------------------------------------------------------------ tools
def test_tools_public_only():
    w = W.gen_world(100001, "dev_w001", 2)
    pub = W.public_world(w)
    assert_public(pub["public_task"])
    assert set(pub) == {"brief", "jobs", "resources", "public_task"}
    state = {k: v for k, v in pub.items() if k != "public_task"}
    reg = T.registry()
    assert sorted(reg.tools) == ["get_project_brief", "read_job_specs", "read_resource_calendar"]
    perm = reg.allowed("x", "any", list(reg.tools))
    outs = [reg.call("get_project_brief", {}, state, perm),
            reg.call("read_job_specs", {"job_ids": w["public_task"]["job_ids"]}, state, perm)]
    outs += [reg.call("read_resource_calendar", {"resource_id": r}, state, perm) for r in w["public_task"]["resource_ids"]]
    text = json.dumps(outs) + json.dumps({k: v for k, v in pub.items() if k != "public_task"})
    for bad in ("makespan", "schedule", "flags", "solution", "optimal", "reference"):
        assert bad not in text.lower()
    with pytest.raises(ToolError):
        reg.call("read_job_specs", {"job_ids": ["NOPE"]}, state, perm)
    with pytest.raises(ToolError):
        reg.call("read_resource_calendar", {"resource_id": "NOPE"}, state, perm)
    # information is split: the brief has no durations, job cards no calendars, calendars no dependencies
    assert "booked_hours" not in json.dumps(outs[0]) and "shift_end" not in json.dumps(outs[1])
    assert "successors" not in json.dumps(outs[2:])


# ------------------------------------------------------------------------------------------------ harness
def _results(msgs):
    return [json.loads(m["content"][len("TOOL_RESULT "):]) for m in msgs
            if m["role"] == "user" and m["content"].startswith("TOOL_RESULT ")]


def oracle(agent, msgs, i):
    """Faithful scripted worker: calls the tools, copies data exactly, picks the first problem-free option."""
    user0 = msgs[1]["content"]
    res = _results(msgs)
    if agent == "planner":
        if not res:
            return {"action": "tool", "tool": "get_project_brief", "args": {}}
        r = res[-1]
        jids = json.loads(user0.split("Job ids: ")[1].split("\n")[0])
        rids = json.loads(user0.split("Resource ids: ")[1].split("\n")[0])
        return {"action": "final", "output": {"brief_record_id": r["record_id"], "job_ids": jids, "resource_ids": rids,
                                              "precedence": r["precedence"], "due_dates": r["due_dates"]}}
    if agent == "retriever_a":
        if not res:
            return {"action": "tool", "tool": "read_job_specs", "args": {"job_ids": json.loads(user0.split(": ", 1)[1])}}
        return {"action": "final", "output": {"records": res[-1]["records"]}}
    if agent == "retriever_b":
        ids = json.loads(user0.split(": ", 1)[1])
        if len(res) < len(ids):
            return {"action": "tool", "tool": "read_resource_calendar", "args": {"resource_id": ids[len(res)]}}
        keys = ("record_id", "resource_id", "shift_start", "shift_end", "downtime_notices")
        return {"action": "final", "output": {"resources": [{k: r[k] for k in keys} for r in res]}}
    opts = [json.loads(line[2:]) for line in user0.splitlines() if line.startswith("- {")]
    if agent == "integrator":
        return {"options": opts}
    c = json.loads(user0.split("Plan constraints: ")[1].split("\n")[0])
    for o in opts:
        if not o["problems"]:
            return {"option_id": o["option_id"], "assignments": o["assignments"], "makespan": o["makespan"],
                    "proof_ids": [c.get("brief_record_id")], "note": "ok"}
    o = opts[0] if opts else {"option_id": "none", "assignments": [], "makespan": 0}
    return {"option_id": o["option_id"], "assignments": o["assignments"], "makespan": o["makespan"] or 0,
            "proof_ids": [], "note": "none"}


def _run(ws, w):
    task = TaskContext(task_id="t__" + w["world_id"], benchmark="arb2_scheduling", public=w["public_task"],
                       group_id=w["world_id"])
    env = json.loads(json.dumps({k: v for k, v in W.public_world(w).items() if k != "public_task"}))
    r = asyncio.run(run_task(ws, MockProvider(responder=oracle), task, tools=T.registry(), tool_state=env))
    return W.score({k: (r.final_output or {}).get(k) for k in W.PREDICTION_KEYS}, w), r


def test_harness_functions_smoke():
    w = W.gen_world(100002, "dev_w002", 2)
    ws = Workspace(REF_WS)
    h = InProcessHarness(ws)
    pub = w["public_task"]
    brief = h.call("adapt_brief", T.get_project_brief(W.public_world(w)))
    assert {"before", "after"} <= set(brief["precedence"][0]) and brief["record_id"] == w["brief"]["record_id"]
    jobs = h.call("adapt_jobs", T.read_job_specs(W.public_world(w), pub["job_ids"]))
    assert [j["hours"] for j in jobs["records"]] == [x["booked_hours"] for x in w["jobs"]]
    cal = {"resources": [{k: v for k, v in T.read_resource_calendar(W.public_world(w), r).items() if k not in ("name", "note")}
                         for r in pub["resource_ids"]]}
    mem = h.call("remember_downtime", cal)
    assert mem == {r["resource_id"]: [list(b) for b in W.current_blocks(r)] for r in w["resources"]}
    plan = {"brief_record_id": brief["record_id"], "job_ids": pub["job_ids"], "resource_ids": pub["resource_ids"],
            "precedence": brief["precedence"], "due_dates": brief["due_dates"]}
    assert h.call("plan_contract", plan) == plan and h.call("plan_in_scope", plan, pub) is True
    for fn, agent in (("build_planner", "planner"), ("build_jobs", "retriever_a"), ("build_calendar", "retriever_b")):
        msgs = h.call(fn, "p", {}, pub, [{"sender": "planner", "edge": "", "round": 0, "payload": plan}], {}, [],
                      ws.spec.agent(agent).context_policy)
        assert msgs[0]["role"] == "system" and msgs[-1]["role"] == "user"
    inbox = [{"sender": "planner", "edge": "", "round": 0, "payload": plan},
             {"sender": "retriever_a", "edge": "", "round": 0, "payload": h.call("job_contract", jobs)},
             {"sender": "retriever_b", "edge": "", "round": 0, "payload": h.call("calendar_contract", cal)}]
    msgs = h.call("build_integrator", "p", {}, pub, inbox, {"downtime": mem}, [], ws.spec.agent("integrator").context_policy)
    opts = [json.loads(line[2:]) for line in msgs[1]["content"].splitlines() if line.startswith("- {")]
    assert opts and len(opts) <= 4
    prop = h.call("proposal_contract", {"options": opts})
    vin = [inbox[0], {"sender": "integrator", "edge": "", "round": 0, "payload": prop}]
    vm = h.call("build_verifier", "p", {}, pub, vin, {}, [], {})
    assert "problems" in vm[1]["content"]
    last = opts[-1]
    out = {"option_id": last["option_id"], "assignments": last["assignments"], "makespan": last["makespan"],
           "proof_ids": [brief["record_id"]], "note": ""}
    assert h.call("check_schedule", out, pub, vin) is None
    assert W.score(out, w)["success"] == 1.0
    assert h.call("check_schedule", dict(out, makespan=last["makespan"] + 1), pub, vin)


@pytest.mark.parametrize("name", M.VARIANTS)
def test_oracle_run_matches_activation_flags(tmp_path, name):
    """End-to-end (scheduler + harness + tools) with a faithful scripted worker: a variant fails exactly on the
    worlds where its activation flag is on."""
    d = tmp_path / name
    shutil.copytree(REF_WS, d, ignore=shutil.ignore_patterns("__pycache__"))
    M.apply(d, name)
    ws = Workspace(d)
    act = M.MUTATIONS[name]["activation"]
    for i in range(5):
        w = W.gen_world(100000 + i, f"dev_w{i:03d}", 2)
        s, _ = _run(ws, w)
        expect = 0.0 if act and W.activation_flags(w)[act] else 1.0
        assert s["success"] == expect, (name, i)


needs_build = pytest.mark.skipif(not MANIFEST.exists(), reason="arb2 scheduling not built on this machine")


@needs_build
def test_built_structure_and_no_leakage():
    m = json.loads(MANIFEST.read_text())
    assert len(m["variants"]) == 14 and all(re.fullmatch(r"v[0-9a-f]{6}", v) for v in m["variants"])
    assert m["prediction_keys"] == list(W.PREDICTION_KEYS) and m["metric_keys"] == list(W.METRIC_KEYS)
    for vid in m["variants"]:
        for f in (ROOT / m["variants"][vid]["workspace"]).rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                low = f.read_text().lower()
                assert not [t for t in REVEALING if t in low], f
    for s in m["splits"].values():
        text = (ROOT / s["public_worlds"]).read_text()
        assert "makespan_without_due" not in text and '"flags"' not in text and '"schedule"' not in text
        assert "booked_hours" in text
