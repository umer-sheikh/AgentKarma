"""AgentRepairBench inventory pilot: reference solver, scorer, mutations, activation, leakage checks."""

import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from agentkarma.runtime.registry import InProcessHarness, Workspace
from agentkarma.runtime.tools import ToolError

ROOT = Path(__file__).resolve().parents[2]
PRIV = ROOT / "benchmark_private/repairbench"
REF_WS = PRIV / "reference_networks/inventory"
MANIFEST = ROOT / "data/manifests/repairbench_inventory.json"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


W = _load("rb_world", PRIV / "inventory_world.py")
M = _load("rb_mut", PRIV / "mutations.py")


def tiny_world():
    return {
        "world_id": "t", "products": ["P1", "P2", "P3"], "suppliers": ["S1", "S2"],
        "stock": [
            {"record_id": "STK-1", "supplier_id": "S1", "product_id": "P1", "available_packs": 10, "pack_size": 12},
            {"record_id": "STK-2", "supplier_id": "S2", "product_id": "P1", "available_packs": 3, "pack_size": 10},
            {"record_id": "STK-3", "supplier_id": "S2", "product_id": "P2", "available_packs": 9, "pack_size": 24},
            {"record_id": "STK-4", "supplier_id": "S1", "product_id": "P3", "available_packs": 9, "pack_size": 50},
        ],
        "vendors": [
            {"record_id": "VND-1", "supplier_id": "S1", "lead_time_days": 4, "price_list": [
                {"product_id": "P1", "list_price_per_pack": 10.0, "contract_price_per_pack": 9.0},
                {"product_id": "P3", "list_price_per_pack": 1.0, "contract_price_per_pack": 1.0}]},
            {"record_id": "VND-2", "supplier_id": "S2", "lead_time_days": 9, "price_list": [
                {"product_id": "P1", "list_price_per_pack": 5.0, "contract_price_per_pack": 5.0},
                {"product_id": "P2", "list_price_per_pack": 30.0, "contract_price_per_pack": 15.0}]},
        ],
        "constraints": {"record_id": "CON-1", "required_units": 50, "budget_usd": 60.0, "max_lead_time_days": 7,
                        "allowed_product_ids": ["P1", "P2"]},
    }


def test_reference_solver_hand_computed():
    w = tiny_world()
    opts = W.options(w)
    # STK-1: ceil(50/12)=5 packs x 9 = 45 (lead 4); STK-2: 5 packs > 3 available -> excluded;
    # STK-3: ceil(50/24)=3 x 15 = 45 (lead 9 > 7); STK-4: P3 not allowed
    assert [(o["stock_record_id"], o["packs"], o["total_cost"]) for o in opts] == [("STK-1", 5, 45.0), ("STK-3", 3, 45.0)]
    best, opt = W.solve(w)
    assert best == 45.0 and [o["stock_record_id"] for o in opt] == ["STK-1"]


def test_scorer_cases():
    w = tiny_world()
    ok = {"supplier_id": "S1", "product_id": "P1", "packs": 5, "total_cost": 45.0, "proof_ids": ["STK-1", "VND-1", "CON-1"]}
    assert W.score(ok, w)["success"] == 1.0 and W.score(ok, w)["proof_ok"] == 1.0
    misdeclared = dict(ok, total_cost=50.0)  # right order, wrong declared cost -> not a success
    assert W.score(misdeclared, w)["feasible"] == 1.0 and W.score(misdeclared, w)["success"] == 0.0
    late = {"supplier_id": "S2", "product_id": "P2", "packs": 3}
    s = W.score(late, w)
    assert s["valid_record"] == 1.0 and s["feasible"] == 0.0 and s["success"] == 0.0
    too_many = dict(ok, packs=6)  # feasible but not optimal
    s = W.score(too_many, w)
    assert s["feasible"] == 1.0 and s["success"] == 0.0 and s["cost_gap"] == 9.0
    assert W.score({"supplier_id": "S1", "product_id": "P3", "packs": 1}, w)["valid_record"] == 0.0
    assert W.score({"supplier_id": "S1", "product_id": "P1", "packs": 4}, w)["feasible"] == 0.0  # 48 < 50 units
    assert W.score(None, w)["success"] == 0.0 and W.score({"packs": "x"}, w)["success"] == 0.0


def test_generator_deterministic_and_feasible():
    a, b = W.gen_world(123, "x"), W.gen_world(123, "x")
    assert a == b
    for i in range(30):
        best, opt = W.solve(W.gen_world(500 + i, f"w{i}"))
        assert best is not None and opt


@pytest.mark.parametrize("name", M.PILOT_VARIANTS)
def test_mutation_changes_exactly_declared_components(tmp_path, name):
    base = Workspace(REF_WS).component_versions()
    d = tmp_path / name
    shutil.copytree(REF_WS, d)
    ref_patch = M.apply(d, name)
    changed = {k for k, v in Workspace(d).component_versions().items() if base[k] != v}
    assert changed == set(M.MUTATIONS[name]["components"])
    # applying the reference patch restores the healthy versions exactly
    for rel, content in ref_patch.items():
        (d / rel).write_text(content)
    assert Workspace(d).component_versions() == base


def _ws(tmp_path, name):
    d = tmp_path / name
    shutil.copytree(REF_WS, d)
    M.apply(d, name)
    return Workspace(d)


def test_activation_deterministic_components(tmp_path):
    w = W.gen_world(100000, "dev_w000")
    healthy = InProcessHarness(Workspace(REF_WS))
    # serialization drop: pack_size missing after the stock contract
    rec = {"records": [dict(w["stock"][0])]}
    assert "pack_size" in healthy.call("stock_contract", rec)["records"][0]
    sd = InProcessHarness(_ws(tmp_path, "serialization_drop"))
    assert "pack_size" not in sd.call("stock_contract", rec)["records"][0]
    # wrong field mapping: adapter reports list price instead of contract price
    from agentkarma.benchmarks.repairbench.inventory_tools import read_vendor_record
    v = read_vendor_record(w, w["suppliers"][0])
    fm = InProcessHarness(_ws(tmp_path, "wrong_field_mapping"))
    hp = [p["price_per_pack"] for p in healthy.call("adapt_vendor", v)["prices"]]
    fp = [p["price_per_pack"] for p in fm.call("adapt_vendor", v)["prices"]]
    assert hp == [p["contract_price_per_pack"] for p in v["price_list"]] and fp == [p["list_price_per_pack"] for p in v["price_list"]]
    # truncation: integrator context omits stock rows beyond 3
    inbox = [{"sender": "planner", "edge": "", "round": 0, "payload": {"required_units": 10}},
             {"sender": "retriever_a", "edge": "", "round": 0, "payload": {"records": [{"record_id": f"STK-{i}"} for i in range(6)]}}]
    ct_ws = _ws(tmp_path, "context_truncation")
    msgs = InProcessHarness(ct_ws).call("build_integrator", "p", {}, {}, inbox, {}, [], ct_ws.spec.agent("integrator").context_policy)
    assert "STK-2" in msgs[1]["content"] and "STK-3" not in msgs[1]["content"]
    hm = healthy.call("build_integrator", "p", {}, {}, inbox, {}, [], Workspace(REF_WS).spec.agent("integrator").context_policy)
    assert "STK-5" in hm[1]["content"]
    # verifier predicate omission: lead-time check absent from the verifier prompt
    mv = _ws(tmp_path, "missing_verification_predicate")
    assert "lead_time_days <=" in Workspace(REF_WS).prompt("prompts/verifier.md")
    assert "lead_time_days <=" not in mv.prompt("prompts/verifier.md")


needs_build = pytest.mark.skipif(not MANIFEST.exists(), reason="repairbench not built on this machine")


@needs_build
def test_built_benchmark_structure_and_no_leakage():
    m = json.loads(MANIFEST.read_text())
    variants = sorted(m["variants"])
    assert len(variants) == 5 and all(re.fullmatch(r"v[0-9a-f]{6}", v) for v in variants)
    worlds = [w for s in m["splits"].values() for w in s["world_ids"]]
    assert len(worlds) == len(set(worlds)) == 30
    assert sum(s["n_tasks"] for s in m["splits"].values()) == 150
    bad = re.compile(r"fault|bug|mutat|inject|wrong|drop|broken|healthy|sham|truncat", re.I)
    for vid in variants:
        for f in (ROOT / m["variants"][vid]["workspace"]).rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                assert not bad.search(f.read_text()), f"revealing token in {f}"
    for s in m["splits"].values():
        text = (ROOT / s["public_worlds"]).read_text()
        assert "optimal" not in text and "flags" not in text and "contract_price_per_pack" in text


@needs_build
def test_adapter_public_task_and_tools():
    from agentkarma.benchmarks.repairbench.adapter import RepairBenchInventory

    rb = RepairBenchInventory()
    tid = rb.list_tasks("dev")[0]
    t = rb.load_public_task("dev", tid)
    assert set(t.public) == {"request", "supplier_ids", "product_ids"}
    st = rb.tool_state_factory(t)()
    reg = rb.tool_registry()
    perm = reg.allowed("x", "stock_retriever", ["search_stock"])
    out = reg.call("search_stock", {"product_id": st["products"][0]}, st, perm)
    assert all(r["product_id"] == st["products"][0] for r in out["records"])
    with pytest.raises(ToolError):
        reg.call("search_stock", {"product_id": "NOPE"}, st, perm)
