"""AgentRepairBench v2, inventory domain: solver, scorer, generator, mutations, leakage, guard, and an
end-to-end InProcessHarness smoke test with a scripted instruction-following worker (synthetic; not results)."""

import asyncio
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from agentkarma.programming.guard import check_harness_source, check_network, check_text
from agentkarma.providers.mock import MockProvider
from agentkarma.runtime.registry import InProcessHarness, Workspace
from agentkarma.runtime.schemas import TaskContext
from agentkarma.runtime.session import run_task
from agentkarma.runtime.tools import ToolError

ROOT = Path(__file__).resolve().parents[2]
DOM = ROOT / "benchmark_private/repairbench/domains/inventory"
REF_WS = DOM / "reference_network"
MANIFEST = ROOT / "data/manifests/repairbench_v2_inventory.json"
REVEALING = re.compile(r"fault|bug|mutat|inject|wrong|drop|broken|healthy|sham|truncat|stale|heldout", re.I)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


W = _load("arb2_inv_world", DOM / "world.py")
M = _load("arb2_inv_mut", DOM / "mutations.py")
B = _load("arb2_build", ROOT / "benchmark_private/repairbench/build_v2.py")


def _sheet(sid, day, rows):
    return {"sheet_id": sid, "effective_date": day,
            "price_list": [{"product_id": p, "list_price_per_pack": lp, "contract_price_per_pack": cp} for p, lp, cp in rows]}


def tiny_world():
    return {
        "world_id": "t", "level": 2, "products": ["P1", "P2", "P3"], "suppliers": ["S1", "S2"],
        "stock": [
            {"record_id": "STK-1", "supplier_id": "S1", "product_id": "P1", "available_packs": 10, "pack_size": 12},
            {"record_id": "STK-2", "supplier_id": "S2", "product_id": "P1", "available_packs": 3, "pack_size": 10},
            {"record_id": "STK-3", "supplier_id": "S2", "product_id": "P2", "available_packs": 9, "pack_size": 24},
            {"record_id": "STK-4", "supplier_id": "S1", "product_id": "P3", "available_packs": 9, "pack_size": 50},
        ],
        "vendors": [
            {"record_id": "VND-1", "supplier_id": "S1", "lead_time_days": 4, "price_sheets": [
                _sheet("PS-1", "2026-01-10", [("P1", 10.0, 9.0), ("P3", 1.0, 1.0)])]},
            {"record_id": "VND-2", "supplier_id": "S2", "lead_time_days": 9, "price_sheets": [
                _sheet("PS-2", "2026-01-10", [("P1", 5.0, 5.0), ("P2", 30.0, 15.0)])]},
        ],
        "constraints": {"record_id": "CON-1", "required_units": 50, "budget_usd": 60.0, "max_lead_time_days": 7,
                        "allowed_product_ids": ["P1", "P2"]},
        "request": "Purchase at least 50 units.",
    }


# ---------------------------------------------------------------------------------------------- solver/scorer
def test_reference_solver_hand_computed():
    w = tiny_world()
    opts = W.options(w)
    # STK-1: ceil(50/12)=5 packs x 9 = 45 (lead 4); STK-2: 5 packs > 3 available -> excluded;
    # STK-3: ceil(50/24)=3 x 15 = 45 (lead 9 > 7); STK-4: P3 not allowed
    assert [(o["stock_record_id"], o["packs"], o["total_cost"]) for o in opts] == [("STK-1", 5, 45.0), ("STK-3", 3, 45.0)]
    best, opt = W.solve(w)
    assert best == 45.0 and [o["stock_record_id"] for o in opt] == ["STK-1"]
    # stock check off: STK-2 (5 x 5 = 25) becomes the cheapest option
    assert W.options(w, check_stock=False)[0]["stock_record_id"] == "STK-2"


def test_price_revision_sheet_takes_effect():
    w = tiny_world()
    # a later sheet re-prices S1/P1 to 9.5: optimum is now 47.5; an EARLIER-dated sheet must not apply
    w["vendors"][0]["price_sheets"].append(_sheet("PS-3", "2026-03-01", [("P1", 11.0, 9.5)]))
    w["vendors"][0]["price_sheets"].insert(0, _sheet("PS-0", "2025-11-01", [("P1", 8.0, 7.0)]))
    assert W.price_table(w)["S1"] == {"P1": 9.5, "P3": 1.0}
    assert W.price_table(w, pick="earliest")["S1"]["P1"] == 7.0
    assert W.solve(w)[0] == 47.5
    ok = {"supplier_id": "S1", "product_id": "P1", "packs": 5, "total_cost": 47.5, "proof_ids": ["STK-1", "VND-1"]}
    assert W.score(ok, w)["success"] == 1.0
    assert W.score(dict(ok, total_cost=45.0), w)["success"] == 0.0  # superseded price declared


def test_scorer_cases():
    w = tiny_world()
    ok = {"supplier_id": "S1", "product_id": "P1", "packs": 5, "total_cost": 45.0, "proof_ids": ["STK-1", "VND-1", "CON-1"]}
    s = W.score(ok, w)
    assert s["success"] == 1.0 and s["proof_ok"] == 1.0 and set(W.METRIC_KEYS) <= set(s)
    misdeclared = dict(ok, total_cost=50.0)
    assert W.score(misdeclared, w)["feasible"] == 1.0 and W.score(misdeclared, w)["success"] == 0.0
    late = {"supplier_id": "S2", "product_id": "P2", "packs": 3}
    s = W.score(late, w)
    assert s["valid_record"] == 1.0 and s["feasible"] == 0.0 and s["success"] == 0.0
    too_many = dict(ok, packs=6)
    s = W.score(too_many, w)
    assert s["feasible"] == 1.0 and s["success"] == 0.0 and s["cost_gap"] == 9.0
    assert W.score({"supplier_id": "S1", "product_id": "P3", "packs": 1}, w)["valid_record"] == 0.0
    assert W.score({"supplier_id": "S1", "product_id": "P1", "packs": 4}, w)["feasible"] == 0.0  # 48 < 50 units
    assert W.score({"supplier_id": "S2", "product_id": "P1", "packs": 5, "total_cost": 25.0}, w)["feasible"] == 0.0
    assert W.score(None, w)["success"] == 0.0 and W.score({"packs": "x"}, w)["success"] == 0.0


def test_simulated_glue_matches_solver_and_flags():
    w = tiny_world()
    assert W.score(W.simulate(w), w)["success"] == 1.0
    f = W.activation_flags(w)
    # STK-2 (short stock, 25.0) is late, so neither the lead nor the stock check changes the outcome here
    assert f["healthy_glue_ok"] and f["cheapest_violates_lead"] is False and f["short_stock_option_cheaper"] is False
    w["vendors"][1]["lead_time_days"] = 5  # now STK-2 is on time: only the stock check excludes it
    f = W.activation_flags(w)
    assert f["healthy_glue_ok"] and f["short_stock_option_cheaper"] is True and f["optimal_lead_at_limit"] is False
    w["constraints"]["max_lead_time_days"] = 4  # optimum STK-1 now sits exactly at the lead limit
    assert W.activation_flags(w)["optimal_lead_at_limit"] is True


# ---------------------------------------------------------------------------------------------- generator
def test_contract_surface():
    assert W.DOMAIN == "inventory" and W.METRIC_KEYS[0] == "success"
    assert sorted(W.LEVELS) == [1, 2, 3, 4]
    assert set(W.PREDICTION_KEYS) == {"supplier_id", "product_id", "packs", "total_cost", "proof_ids"}


@pytest.mark.parametrize("level", [1, 2, 3, 4])
def test_generator_deterministic_feasible_and_glue_ok(level):
    a, b = W.gen_world(123, "x", level), W.gen_world(123, "x", level)
    assert a == b and W.world_hash(a) == W.world_hash(b)
    assert W.gen_world(124, "x", level) != a
    for i in range(25):
        w = W.gen_world(700 + i, f"w{i}", level)
        best, opt = W.solve(w)
        assert best is not None and opt
        assert W.activation_flags(w)["healthy_glue_ok"], (level, i)
        assert len(w["suppliers"]) == W.LEVELS[level]["n_suppliers"]
        assert any(len(v["price_sheets"]) > 1 for v in w["vendors"]) or level == 1


def test_levels_increase_in_size():
    mean = {lv: sum(len(W.gen_world(800 + i, "w", lv)["stock"]) for i in range(20)) / 20 for lv in (1, 2, 3, 4)}
    assert mean[1] <= mean[2] < mean[3] < mean[4]


def test_split_disjointness_and_public_world():
    cfg = B._yaml_scalar_config()
    seen = {}
    for split, (base, n) in cfg["splits"].items():
        for s in range(base, base + n):
            h = W.world_hash(W.gen_world(s, f"{split}_{s}", 2))
            assert h not in seen, (split, seen.get(h))
            seen[h] = split
    c = cfg["calibration"]
    for lv in c["levels"]:
        base = c["seed_base"] + 1000 * lv
        for s in range(base, base + c["worlds_per_level"]):
            h = W.world_hash(W.gen_world(s, "cal", lv))
            assert h not in seen
            seen[h] = f"cal{lv}"
    w = W.gen_world(100000, "dev_w000", 2)
    pw = W.public_world(w)
    text = json.dumps(pw)
    assert "optimal" not in text and "flags" not in text and "reference" not in text
    assert set(pw["public_task"]) == {"request", "supplier_ids", "product_ids"}
    assert W.public_world(w)["vendors"][0]["price_sheets"]


# ---------------------------------------------------------------------------------------------- mutations
def test_variant_list():
    assert M.VARIANTS == ["healthy", "sham_refactor", "sham_prompt", "serialization_drop", "wrong_field_mapping",
                          "context_truncation", "stale_memory_selection", "missing_verification_predicate",
                          "wrong_routing_condition", "interacting_pair_a", "interacting_pair_b", "multi_repair",
                          "heldout_boundary", "heldout_ordering"]
    flags = W.activation_flags(W.gen_world(100000, "x", 2))
    for n in M.VARIANTS:
        m = M.MUTATIONS[n]
        assert m["kind"] in {"control", "sham", "node", "edge", "pair"} and m["role"] in {"main", "heldout"}
        assert m["activation"] is None or m["activation"] in flags
        if m["kind"] == "pair":
            assert len(m["components"]) == 2
    assert [n for n in M.VARIANTS if M.MUTATIONS[n]["role"] == "heldout"] == ["heldout_boundary", "heldout_ordering"]


def _copy(tmp_path, tag):
    d = tmp_path / tag
    shutil.copytree(REF_WS, d, ignore=shutil.ignore_patterns("__pycache__"))
    return d


@pytest.mark.parametrize("name", M.VARIANTS)
def test_mutation_changes_exactly_declared_components(tmp_path, name):
    base = Workspace(REF_WS).component_versions()
    healthy_files = {p.relative_to(REF_WS): p.read_bytes() for p in REF_WS.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    d = _copy(tmp_path, name)
    ref_patch = M.apply(d, name)
    changed = {k for k, v in Workspace(d).component_versions().items() if base[k] != v}
    assert changed == set(M.MUTATIONS[name]["components"])
    for p in d.rglob("*"):
        if p.is_file():
            assert not REVEALING.search(p.read_text()), f"revealing token in {name}:{p.name}"
    check_harness_source((d / "harness.py").read_text())
    check_network((d / "network.yaml").read_text(), (REF_WS / "network.yaml").read_text())  # reference patch is legal
    for rel, content in ref_patch.items():
        (d / rel).write_text(content)
    assert Workspace(d).component_versions() == base
    assert {p.relative_to(d): p.read_bytes() for p in d.rglob("*") if p.is_file()} == healthy_files


def test_healthy_workspace_passes_guard_and_has_memory_and_condition():
    check_harness_source((REF_WS / "harness.py").read_text())
    for p in (REF_WS / "prompts").glob("*.md"):
        check_text(f"prompts/{p.name}", p.read_text())
    for p in REF_WS.rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts:
            assert not REVEALING.search(p.read_text()), p
    spec = Workspace(REF_WS).spec
    assert spec.agent("retriever_b").memory["write"] == {"price_book": "file_prices"}
    assert spec.agent("integrator").memory["read"] == ["price_book"]
    assert any(e.condition for e in spec.edges)
    assert [a.id for a in spec.agents] == ["planner", "retriever_a", "retriever_b", "integrator", "verifier_finalizer"]


# ---------------------------------------------------------------------------------------------- tools
def test_tools_public_only():
    from agentkarma.benchmarks.repairbench.tools_inventory import registry

    w = W.gen_world(100003, "dev_w003", 2)
    pw = W.public_world(w)
    st = {k: v for k, v in pw.items() if k != "public_task"}
    reg = registry()
    perm = reg.allowed("retriever_b", "vendor_retriever", ["read_vendor_record"])
    out = reg.call("read_vendor_record", {"supplier_id": st["suppliers"][0]}, st, perm)
    days = [s["effective_date"] for s in out["price_sheets"]]
    assert days == sorted(days) and "supplier_name" not in out
    with pytest.raises(ToolError):
        reg.call("search_stock", {"product_id": st["products"][0]}, st, perm)  # not permitted for this agent
    p2 = reg.allowed("retriever_a", "stock_retriever", ["search_stock"])
    with pytest.raises(ToolError):
        reg.call("search_stock", {"product_id": "NOPE"}, st, p2)
    c = reg.call("inspect_constraints", {}, st, reg.allowed("planner", "planner", ["inspect_constraints"]))
    assert "latest effective_date" in c["billing_rule"]
    blob = json.dumps([out, c])
    assert "optimal" not in blob and "flags" not in blob


# ---------------------------------------------------------------------------------------------- deterministic activation
def test_deterministic_component_activation(tmp_path):
    w = W.gen_world(100000, "dev_w000", 2)
    from agentkarma.benchmarks.repairbench.tools_inventory import read_vendor_record

    healthy = InProcessHarness(Workspace(REF_WS))

    def ws(name):
        d = _copy(tmp_path, name)
        M.apply(d, name)
        return InProcessHarness(Workspace(d))

    raw = [read_vendor_record(W.public_world(w), s) for s in w["suppliers"]]
    vend = {"vendors": [healthy.call("adapt_vendor", r) for r in raw]}
    book = healthy.call("file_prices", vend)
    assert {s: {p: x["price_per_pack"] for p, x in v.items()} for s, v in book.items()} == W.price_table(w)
    stale = ws("stale_memory_selection").call("file_prices", vend)
    assert {s: {p: x["price_per_pack"] for p, x in v.items()} for s, v in stale.items()} == W.price_table(w, pick="earliest")
    lp = ws("wrong_field_mapping").call("adapt_vendor", raw[0])["prices"]
    assert [e["price_per_pack"] for e in lp] == [p["list_price_per_pack"] for s in raw[0]["price_sheets"] for p in s["price_list"]]
    rec = {"records": [dict(w["stock"][0])]}
    assert "pack_size" in healthy.call("stock_contract", rec)["records"][0]
    assert "pack_size" not in ws("serialization_drop").call("stock_contract", rec)["records"][0]
    opts = {"options": [{}] * 5}
    task = {"supplier_ids": ["a", "b", "c"], "product_ids": ["p", "q", "r", "s"]}
    assert healthy.call("has_options", opts, task) is True
    assert ws("wrong_routing_condition").call("has_options", opts, task) is False
    assert healthy.call("has_options", {"options": []}, task) is False


# ---------------------------------------------------------------------------------------------- end-to-end smoke
def _tool_results(messages):
    return [json.loads(m["content"][len("TOOL_RESULT "):]) for m in messages
            if m["role"] == "user" and m["content"].startswith("TOOL_RESULT ")]


def _json_lines(text):
    return [json.loads(x[2:]) for x in text.splitlines() if x.startswith("- {")]


def oracle(agent, messages, i):
    """Instruction-following scripted worker: does exactly what each prompt says (no reasoning errors)."""
    user = messages[1]["content"]
    res = _tool_results(messages)
    if agent == "planner":
        if not res:
            return {"action": "tool", "tool": "inspect_constraints", "args": {}}
        c = res[0]
        sids = [s.strip() for s in user.split("Supplier ids:")[1].split("\n")[0].split(",")]
        return {"action": "final", "output": {"constraints_record_id": c["record_id"], "required_units": c["required_units"],
                                              "budget_usd": c["budget_usd"], "max_lead_time_days": c["max_lead_time_days"],
                                              "product_ids": c["allowed_product_ids"], "supplier_ids": sids}}
    if agent in ("retriever_a", "retriever_b"):
        ids = json.loads(user.split(": ", 1)[1])
        tool, arg = ("search_stock", "product_id") if agent == "retriever_a" else ("read_vendor_record", "supplier_id")
        if len(res) < len(ids):
            return {"action": "tool", "tool": tool, "args": {arg: ids[len(res)]}}
        if agent == "retriever_a":
            return {"action": "final", "output": {"records": [r for x in res for r in x["records"]]}}
        return {"action": "final", "output": {"vendors": res}}
    if agent == "integrator":
        keys = ("supplier_id", "product_id", "total_cost", "lead_time_days", "available_packs", "stock_record_id", "vendor_record_id")
        out = []
        for q in _json_lines(user):
            if q["enough_stock"] is True and "unknown" not in [q[k] for k in keys + ("packs_needed",)]:
                out.append({**{k: q[k] for k in keys}, "packs": q["packs_needed"]})
        return {"options": out}
    if agent == "verifier_finalizer":
        sysp = messages[0]["content"]
        c = json.loads(user.split("Constraints: ", 1)[1].split("\n")[0])
        ok = []
        for o in _json_lines(user):
            if "total_cost <= budget_usd" in sysp and o["total_cost"] > c["budget_usd"]:
                continue
            if "lead_time_days <= max_lead_time_days" in sysp and o["lead_time_days"] > c["max_lead_time_days"]:
                continue
            if "packs <= available_packs" in sysp and o["packs"] > o["available_packs"]:
                continue
            ok.append(o)
        o = ok[min(i, len(ok) - 1)] if ok else {}
        return {"supplier_id": o.get("supplier_id", ""), "product_id": o.get("product_id", ""), "packs": o.get("packs", 0),
                "total_cost": o.get("total_cost", 0), "proof_ids": [o.get("stock_record_id", ""), o.get("vendor_record_id", ""),
                                                                    c["constraints_record_id"]], "note": "ok"}
    raise AssertionError(agent)


def _run(ws_dir, w):
    from agentkarma.benchmarks.repairbench.tools_inventory import registry

    pw = W.public_world(w)
    task = TaskContext(task_id=f"x__{w['world_id']}", benchmark="arb2_inventory", public=pw["public_task"], group_id=w["world_id"])
    st = {k: v for k, v in pw.items() if k != "public_task"}
    r = asyncio.run(run_task(Workspace(ws_dir), MockProvider(responder=oracle), task, tools=registry(), tool_state=st))
    pred = {k: (r.final_output or {}).get(k) for k in W.PREDICTION_KEYS}
    return W.score(pred, w)["success"], r


def test_inprocess_smoke_healthy_end_to_end():
    for i in range(4):
        w = W.gen_world(100000 + i, f"dev_w{i:03d}", 2)
        s, r = _run(REF_WS, w)
        assert s == 1.0 and r.status == "ok"
        kinds = [e.kind for e in r.trace.events]
        assert "memory_write" in kinds and "memory_read" in kinds


@pytest.mark.parametrize("name", [n for n in M.VARIANTS if n != "healthy"])
def test_oracle_activation_matches_flags(tmp_path, name):
    """With an instruction-following worker, each variant fails exactly where its activation flag is on
    (shams never fail) on dev-like worlds."""
    d = _copy(tmp_path, name)
    M.apply(d, name)
    flag = M.MUTATIONS[name]["activation"]
    n_on = 0
    for i in range(10):
        w = W.gen_world(100000 + i, f"dev_w{i:03d}", 2)
        s, _ = _run(d, w)
        on = bool(flag and W.activation_flags(w)[flag])
        n_on += on
        assert s == (0.0 if on else 1.0), (name, i, on)
    assert n_on > 0 or M.MUTATIONS[name]["kind"] == "sham"


@pytest.mark.parametrize("pair", ["interacting_pair_a", "interacting_pair_b"])
def test_pair_single_repairs_valid_and_non_additive(tmp_path, pair):
    m = M.MUTATIONS[pair]
    flag = m["activation"]
    w = next(W.gen_world(100000 + i, f"dev_w{i:03d}", 2) for i in range(20)
             if W.activation_flags(W.gen_world(100000 + i, f"dev_w{i:03d}", 2))[flag])
    # group edits by component: the pair's edits split into a producer part and a consumer part
    comp_of = {}
    for e in m["edits"]:
        d = _copy(tmp_path, f"probe{len(comp_of)}")
        rel, old, new = e
        (d / rel).write_text((d / rel).read_text().replace(old, new))
        base = Workspace(REF_WS).component_versions()
        comp = sorted(k for k, v in Workspace(d).component_versions().items() if base[k] != v)
        comp_of.setdefault(tuple(comp), []).append(e)
    assert len(comp_of) == 2
    single = []
    for j, edits in enumerate(comp_of.values()):
        d = _copy(tmp_path, f"single{j}")
        for rel, old, new in edits:
            (d / rel).write_text((d / rel).read_text().replace(old, new))
        single.append(_run(d, w)[0])  # one fault left = the other component repaired
    d = _copy(tmp_path, "both")
    M.apply(d, pair)
    both = _run(d, w)[0]
    healthy = _run(REF_WS, w)[0]
    assert healthy == 1.0 and single == [1.0, 1.0] and both == 0.0  # super-additive: 0 + 0 != 1 drop


def test_multi_repair_alternative_location(tmp_path):
    d = _copy(tmp_path, "mr")
    M.apply(d, "multi_repair")
    w = W.gen_world(100001, "dev_w001", 2)
    assert _run(d, w)[0] == 0.0
    h = d / "harness.py"
    old = '    q = plan.get("required_units")\n'
    assert h.read_text().count(old) == 1
    h.write_text(h.read_text().replace(old, '    q = plan.get("required_units", plan.get("quantity"))\n'))
    assert _run(d, w)[0] == 1.0  # consumer-side repair (agent:integrator) is also valid


# ---------------------------------------------------------------------------------------------- built benchmark
needs_build = pytest.mark.skipif(not MANIFEST.exists(), reason="arb2 inventory not built on this machine")


@needs_build
def test_built_benchmark_and_adapter():
    from agentkarma.benchmarks.repairbench.v2 import RepairBenchV2

    m = json.loads(MANIFEST.read_text())
    assert len(m["variants"]) == 14 and all(re.fullmatch(r"v[0-9a-f]{6}", v) for v in m["variants"])
    for vid in m["variants"]:
        for f in (ROOT / m["variants"][vid]["workspace"]).rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                assert not REVEALING.search(f.read_text()), f
    for s in m["splits"].values():
        text = (ROOT / s["public_worlds"]).read_text()
        assert "optimal" not in text and "flags" not in text and "price_sheets" in text
    rb = RepairBenchV2("inventory")
    split = "dev" if "dev" in m["splits"] else sorted(m["splits"])[0]
    t = rb.load_public_task(split, rb.list_tasks(split)[0])
    assert set(t.public) == {"request", "supplier_ids", "product_ids"}
    st = rb.tool_state_factory(t)()
    reg = rb.tool_registry()
    out = reg.call("search_stock", {"product_id": st["products"][0]}, st, reg.allowed("x", "stock_retriever", ["search_stock"]))
    assert all(r["product_id"] == st["products"][0] for r in out["records"])
