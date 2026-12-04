"""AgentRepairBench v2, records domain: reference solver(s), scorer, generator, mutations, tools, harness.

Includes an *oracle-worker* simulation: a scripted worker that copies/selects perfectly from its context, so the
end-to-end network output must equal the independent reference on the healthy network, and each planted fault
must change the outcome exactly on worlds where its activation flag is true (synthetic fixture, not a result).
"""

import asyncio
import copy
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from agentkarma.programming.guard import check_harness_source
from agentkarma.providers.mock import MockProvider
from agentkarma.runtime.registry import InProcessHarness, Workspace
from agentkarma.runtime.schemas import TaskContext
from agentkarma.runtime.session import run_task
from agentkarma.runtime.tools import ToolError

ROOT = Path(__file__).resolve().parents[2]
DDIR = ROOT / "benchmark_private/repairbench/domains/records"
REF_WS = DDIR / "reference_network"
REVEALING = ("fault", "bug", "mutat", "inject", "wrong", "drop", "broken", "healthy", "sham", "truncat", "stale", "heldout")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


W = _load("arb2_records_world", DDIR / "world.py")
M = _load("arb2_records_mut", DDIR / "mutations.py")
from agentkarma.benchmarks.repairbench import tools_records as T  # noqa: E402


# ------------------------------------------------------------------------------------------------ tiny world
def tiny_world():
    """Hand-made world. Requested: C1, C2, C3, C4. D1 is a decoy sharing C1's billing name."""
    def ver(rid, n, name, acct, st="approved", seg="retail"):
        return {"record_id": rid, "version": n, "name": name, "account_no": acct, "review_status": st, "segment": seg,
                "updated_on": "2026-01-10"}
    return {
        "world_id": "t", "seed": 0, "level": 1,
        "customers": [
            # C1: v3 approved but missing account -> current is v2 (ACC-2); v1 on ACC-1 is older
            {"canonical_id": "C1", "versions": [ver("R11", 1, "Acme", "ACC-1"), ver("R12", 2, "Acme", "ACC-2"),
                                                ver("R13", 3, "Acme", None)]},
            # C2: v2 pending -> current is v1
            {"canonical_id": "C2", "versions": [ver("R21", 1, "Beta", "ACC-3", seg="wholesale"),
                                                ver("R22", 2, "Beta", "ACC-4", st="pending", seg="wholesale")]},
            # C3: internal segment -> excluded
            {"canonical_id": "C3", "versions": [ver("R31", 1, "Gamma", "ACC-5", seg="internal")]},
            # C4: no usable version
            {"canonical_id": "C4", "versions": [ver("R41", 1, "Delta", "ACC-6", st="rejected")]},
            {"canonical_id": "D1", "versions": [ver("R91", 1, "Acme", "ACC-9")]},
        ],
        "orders": [
            {"order_id": "O1", "account_no": "acc 2", "customer_name": "Acme", "amount": 100.00, "status": "shipped"},
            {"order_id": "O2", "account_no": "ACC-2", "customer_name": "Acme", "amount": 50.50, "status": "open"},
            {"order_id": "O3", "account_no": "ACC-2", "customer_name": "Acme", "amount": 70.00, "status": "cancelled"},
            {"order_id": "O4", "account_no": "ACC-1", "customer_name": "Acme", "amount": 999.00, "status": "shipped"},
            {"order_id": "O5", "account_no": "ACC-9", "customer_name": "Acme", "amount": 400.00, "status": "shipped"},
            {"order_id": "O6", "account_no": "ACC-3", "customer_name": "Beta", "amount": 300.00, "status": "shipped"},
            {"order_id": "O7", "account_no": "ACC-4", "customer_name": "Beta", "amount": 800.00, "status": "shipped"},
            {"order_id": "O8", "account_no": "ACC-5", "customer_name": "Gamma", "amount": 500.00, "status": "shipped"},
            {"order_id": "O9", "account_no": "ACC-6", "customer_name": "Delta", "amount": 900.00, "status": "shipped"},
        ],
        "invoices": [
            {"invoice_id": "I1", "order_id": "O1", "amount_billed": 100.00, "amount_paid": 40.00, "status": "posted"},
            {"invoice_id": "I2", "order_id": "O2", "amount_billed": 50.50, "amount_paid": 50.50, "status": "void"},
            {"invoice_id": "I6", "order_id": "O6", "amount_billed": 300.00, "amount_paid": 0.00, "status": "posted"},
        ],
        "disputes": [],
        "rules": {"rule_id": "RUL-1", "counted_statuses": ["open", "shipped"], "min_balance": 110.50,
                  "excluded_segments": ["internal"], "max_accounts": 5},
        "customer_ids": ["C1", "C2", "C3", "C4"],
        "public_task": {"request": "Reconcile C1, C2, C3, C4.", "customer_ids": ["C1", "C2", "C3", "C4"]},
    }


def test_reference_hand_computed():
    w = tiny_world()
    # C1: current R12/ACC-2; counted O1 (legacy "acc 2") + O2 = 150.50; paid 40 (I2 void) -> 110.50 (= min, kept)
    # C2: current R21/ACC-3; O6 300 - 0 = 300.00.  C3 internal -> excluded.  C4 no usable version.
    ref = W.solve(w)
    assert ref == [{"canonical_id": "C2", "record_id": "R21", "order_ids": ["O6"], "outstanding_balance": 300.0},
                   {"canonical_id": "C1", "record_id": "R12", "order_ids": ["O1", "O2"], "outstanding_balance": 110.5}]
    assert W.solve_py(w) == ref
    w2 = copy.deepcopy(w)
    w2["rules"]["max_accounts"] = 1
    assert [r["canonical_id"] for r in W.solve(w2)] == ["C2"] == [r["canonical_id"] for r in W.solve_py(w2)]
    w3 = copy.deepcopy(w)
    w3["disputes"] = [{"dispute_id": "X1", "order_id": "O6"}]
    assert [r["canonical_id"] for r in W.solve(w3)] == ["C1"] == [r["canonical_id"] for r in W.solve_py(w3)]


def test_activation_switches_on_tiny_world():
    w = tiny_world()
    f = W.activation_flags(w)
    assert f["account_format_matters"]        # O1 only matches after normalization
    assert f["void_payment_matters"]          # I2 void payment would lower C1 below the minimum
    assert f["order_status_matters"]          # O3 cancelled would count
    assert f["older_version_matters"]         # C1 v1 (ACC-1) instead of v2
    assert f["unusable_latest_matters"]       # C1 v3 (no account), C2 v2 pending
    assert f["segment_rule_matters"]          # C3 internal
    assert f["balance_at_min_matters"]        # C1 balance == min_balance
    assert not f["single_dispute_matters"] and not f["rank_direction_matters"]


@pytest.mark.parametrize("level", [1, 2, 3, 4])
def test_sql_and_python_paths_agree(level):
    for s in range(40):
        w = W.gen_world(5000 + s, f"x{s}", level)
        ref = W.solve(w)
        assert ref == W.solve_py(w)
        assert 1 <= len(ref) <= 8


# ------------------------------------------------------------------------------------------------ scorer
def test_scorer_order_insensitive_and_rejects_wrong_sets():
    w = tiny_world()
    ref = W.solve(w)
    pred = {"records": list(reversed(ref)), "proof_ids": ["RUL-1", "R12", "R21"]}
    s = W.score(pred, w)
    assert s == {"success": 1.0, "precision": 1.0, "recall": 1.0, "id_set_correct": 1.0, "proof_ok": 1.0}
    shuffled_ids = [dict(r, order_ids=list(reversed(r["order_ids"]))) for r in ref]
    assert W.score({"records": shuffled_ids, "proof_ids": []}, w)["success"] == 1.0
    assert W.score({"records": shuffled_ids, "proof_ids": []}, w)["proof_ok"] == 0.0
    # missing row
    s = W.score({"records": ref[:1], "proof_ids": []}, w)
    assert s["success"] == 0.0 and s["precision"] == 1.0 and s["recall"] == 0.5 and s["id_set_correct"] == 0.0
    # extra row
    extra = ref + [{"canonical_id": "C3", "record_id": "R31", "order_ids": ["O8"], "outstanding_balance": 500.0}]
    s = W.score({"records": extra, "proof_ids": []}, w)
    assert s["success"] == 0.0 and s["recall"] == 1.0 and abs(s["precision"] - 2 / 3) < 1e-9
    # wrong key values: stale record id, wrong balance, wrong order set
    for bad in (dict(ref[1], record_id="R11"), dict(ref[1], outstanding_balance=110.49), dict(ref[1], order_ids=["O2"])):
        s = W.score({"records": [ref[0], bad]}, w)
        assert s["success"] == 0.0 and s["id_set_correct"] == 1.0 and s["recall"] == 0.5
    # duplicates are not a set match
    assert W.score({"records": ref + ref[:1]}, w)["success"] == 0.0
    for junk in (None, {}, {"records": "x"}, {"records": [1, 2]}, {"records": [{"outstanding_balance": "abc"}]}):
        assert W.score(junk, w)["success"] == 0.0
    assert list(W.score(None, w)) == list(W.METRIC_KEYS) and W.METRIC_KEYS[0] == "success"


# ------------------------------------------------------------------------------------------------ generator
def test_generator_deterministic_unique_ids_and_disjoint_splits():
    a, b = W.gen_world(123, "x", 2), W.gen_world(123, "x", 2)
    assert a == b and W.world_hash(a) == W.world_hash(b)
    hashes = set()
    for base in (100000, 200000, 300000, 900000):
        for i in range(15):
            w = W.gen_world(base + i, f"w{i}", 2)
            h = W.world_hash(w)
            assert h not in hashes
            hashes.add(h)
            ids = ([v["record_id"] for c in w["customers"] for v in c["versions"]] + [o["order_id"] for o in w["orders"]]
                   + [i["invoice_id"] for i in w["invoices"]] + [c["canonical_id"] for c in w["customers"]])
            assert len(ids) == len(set(ids))
    assert set(W.LEVELS) == {1, 2, 3, 4}
    sizes = [sum(len(W.gen_world(7000 + i, "s", lv)["orders"]) for i in range(10)) for lv in (1, 2, 3, 4)]
    assert sizes == sorted(sizes)


def test_public_world_has_no_answers():
    w = W.gen_world(100000, "dev_w000", 2)
    pub = W.public_world(w)
    assert set(pub["public_task"]) == {"request", "customer_ids"}
    text = json.dumps(pub)
    for k in ("reference", "flags", "world_id", "seed", "level", "balance_cents"):
        assert f'"{k}"' not in text


# ------------------------------------------------------------------------------------------------ tools
def test_tools_return_only_public_environment_data():
    w = W.gen_world(100001, "dev_w001", 2)
    st = {k: v for k, v in W.public_world(w).items() if k != "public_task"}
    reg = T.registry()
    r = reg.call("get_reconciliation_rules", {}, st, reg.allowed("p", "planner", ["get_reconciliation_rules"]))
    assert r["rule_id"] == w["rules"]["rule_id"] and "rules" in r
    perm = reg.allowed("a", "directory_retriever", ["read_customer_history"])
    cid = w["customer_ids"][0]
    h = reg.call("read_customer_history", {"customer_id": cid}, st, perm)
    assert len(h["versions"]) == len(next(c for c in w["customers"] if c["canonical_id"] == cid)["versions"])
    perm_b = reg.allowed("b", "ledger_retriever", ["search_ledger"])
    led = reg.call("search_ledger", {"customer_id": cid}, st, perm_b)
    assert led["orders"] and all(set(o) == {"order_id", "account_no", "customer_name", "amount", "status"} for o in led["orders"])
    with pytest.raises(ToolError):
        reg.call("search_ledger", {"customer_id": "NOPE"}, st, perm_b)
    with pytest.raises(ToolError):
        reg.call("search_ledger", {"customer_id": cid}, st, perm)  # not permitted for the directory retriever
    blob = json.dumps([r, h, led])
    assert "balance_cents" not in blob and "flags" not in blob


# ------------------------------------------------------------------------------------------------ workspace
def _mutated(tmp_path, name):
    d = tmp_path / name
    shutil.copytree(REF_WS, d, ignore=shutil.ignore_patterns("__pycache__"))
    ref_patch = M.apply(d, name)
    return d, ref_patch


def test_variant_list_and_metadata():
    assert M.VARIANTS == ["healthy", "sham_refactor", "sham_prompt", "serialization_drop", "wrong_field_mapping",
                          "context_truncation", "stale_memory_selection", "missing_verification_predicate",
                          "wrong_routing_condition", "interacting_pair_a", "interacting_pair_b", "multi_repair",
                          "heldout_boundary", "heldout_ordering"]
    flags = W.activation_flags(W.gen_world(100000, "x", 2))
    for n in M.VARIANTS:
        m = M.MUTATIONS[n]
        assert m["kind"] in {"control", "sham", "node", "edge", "pair"} and m["role"] in {"main", "heldout"}
        assert m["activation"] is None if n == "healthy" else m["activation"] in flags
        assert (len(m["components"]) == 2) == (m["kind"] == "pair")


@pytest.mark.parametrize("name", M.VARIANTS)
def test_mutation_changes_exactly_declared_components(tmp_path, name):
    base = Workspace(REF_WS).component_versions()
    d, ref_patch = _mutated(tmp_path, name)
    changed = {k for k, v in Workspace(d).component_versions().items() if base[k] != v}
    assert changed == set(M.MUTATIONS[name]["components"])
    for p in d.rglob("*"):
        if p.is_file():
            low = p.read_text().lower()
            assert not [t for t in REVEALING if t in low], (name, p)
    check_harness_source((d / "harness.py").read_text())
    for rel, content in ref_patch.items():
        (d / rel).write_text(content)
    for rel in ("harness.py", "network.yaml", *[f"prompts/{p.name}" for p in (REF_WS / "prompts").glob("*.md")]):
        assert (d / rel).read_bytes() == (REF_WS / rel).read_bytes()


def test_healthy_harness_passes_guard():
    check_harness_source((REF_WS / "harness.py").read_text())
    Workspace(REF_WS).spec.validate_structure()


# ------------------------------------------------------------------------------------------------ harness smoke
def test_harness_functions_smoke():
    w = W.gen_world(100002, "dev_w002", 2)
    st = {k: v for k, v in W.public_world(w).items() if k != "public_task"}
    task = w["public_task"]
    ws = Workspace(REF_WS)
    h = InProcessHarness(ws)
    tools = [t.spec_for_prompt() for t in T.registry().tools.values()]
    plan = {**{k: w["rules"][k] for k in ("rule_id", "counted_statuses", "min_balance", "excluded_segments",
                                           "max_accounts")}, "customer_ids": task["customer_ids"]}
    msgs = h.call("build_planner", "P", {}, task, [], {}, tools[:1], {})
    assert msgs[0]["role"] == "system" and task["customer_ids"][0] in msgs[1]["content"]
    pin = [{"sender": "planner", "edge": "e", "round": 0, "payload": plan}]
    assert task["customer_ids"][0] in h.call("build_directory", "P", {}, task, pin, {}, tools[1:2], {})[1]["content"]
    assert task["customer_ids"][0] in h.call("build_ledger", "P", {}, task, pin, {}, tools[2:], {})[1]["content"]
    versions = [dict(v, canonical_id=cid) for cid in task["customer_ids"]
                for v in T.read_customer_history(st, cid)["versions"]]
    index = h.call("index_versions", {"versions": versions})
    assert all(all(e["review_status"] == "approved" and e["account_no"] for e in es) for es in index.values())
    led = [h.call("adapt_ledger", T.search_ledger(st, cid)) for cid in task["customer_ids"]]
    assert all(i["status"] != "void" for x in led for i in x["invoices"])
    assert all(o["account_no"] == o["account_no"].strip().upper().replace(" ", "-") for x in led for o in x["orders"])
    rb = {"orders": [o for x in led for o in x["orders"]], "invoices": [i for x in led for i in x["invoices"]],
          "disputes": [d for x in led for d in x["disputes"]]}
    lc = h.call("ledger_contract", rb)
    assert set(lc) == {"orders", "invoices"} and all(set(o) == {"order_id", "account_no", "status", "amount"} for o in lc["orders"])
    dc = h.call("dispute_contract", rb)
    assert h.call("has_open_disputes", rb, task) == bool(dc["disputes"])
    assert h.call("plan_contract", plan) == plan
    inbox = pin + [{"sender": "retriever_b", "edge": "e", "round": 0, "payload": lc}]
    pol = ws.spec.agent("integrator").context_policy
    im = h.call("build_integrator", "P", {}, task, inbox, {"customer_index": index}, [], pol)
    rows = [json.loads(line[2:]) for line in im[1]["content"].splitlines() if line.startswith("- {")]
    exp = {r["canonical_id"]: r for r in W.candidates(w)}
    assert {r["canonical_id"] for r in rows} == set(exp)
    for r in rows:
        assert r["record_id"] == exp[r["canonical_id"]]["record_id"] and r["order_ids"] == exp[r["canonical_id"]]["order_ids"]
        assert round(r["outstanding_balance"] * 100) == exp[r["canonical_id"]]["balance_cents"]
    prop = h.call("proposal_contract", {"rows": rows})
    vin = pin + [{"sender": "integrator", "edge": "e", "round": 0, "payload": prop}]
    if dc["disputes"]:
        vin.append({"sender": "retriever_b", "edge": "e", "round": 0, "payload": dc})
    vm = h.call("build_verifier", "P", {}, task, vin, {}, [], {})
    assert "max_accounts" in vm[1]["content"]
    ref = W.solve(w)
    good = {"records": ref, "proof_ids": [w["rules"]["rule_id"]] + [r["record_id"] for r in ref], "note": ""}
    assert h.call("check_records", good, task, vin) is None
    assert h.call("check_records", dict(good, records=ref[:-1] if len(ref) > 1 else []), task, vin)
    assert h.call("check_records", dict(good, proof_ids=[]), task, vin)


# ------------------------------------------------------------------------------------------------ oracle worker
_TOOL_RE = re.compile(r"^TOOL_RESULT (.*)$", re.S)


def _oracle(agent, messages, i):
    """A perfect copier/selector: reads its own context and answers exactly as the prompts instruct."""
    user = messages[1]["content"]
    results = [json.loads(_TOOL_RE.match(m["content"]).group(1)) for m in messages
               if m["role"] == "user" and _TOOL_RE.match(m["content"])]
    if agent == "planner":
        if not results:
            return {"action": "tool", "tool": "get_reconciliation_rules", "args": {}}
        r = results[0]
        ids = [x.strip() for x in user.split("Customer ids: ")[1].split(",")]
        return {"action": "final", "output": {"rule_id": r["rule_id"], "customer_ids": ids,
                                              "counted_statuses": r["counted_statuses"], "min_balance": r["min_balance"],
                                              "excluded_segments": r["excluded_segments"], "max_accounts": r["max_accounts"]}}
    if agent in ("retriever_a", "retriever_b"):
        ids = json.loads(user.split(": ", 1)[1])
        tool = "read_customer_history" if agent == "retriever_a" else "search_ledger"
        if len(results) < len(ids):
            return {"action": "tool", "tool": tool, "args": {"customer_id": ids[len(results)]}}
        if agent == "retriever_a":
            vs = [{"canonical_id": r["customer_id"], **{k: v[k] for k in ("record_id", "version", "account_no",
                                                                           "review_status", "segment")}}
                  for r in results for v in r["versions"]]
            return {"action": "final", "output": {"versions": vs}}
        out = {"orders": [], "invoices": [], "disputes": []}
        for key, idk in (("orders", "order_id"), ("invoices", "invoice_id"), ("disputes", "dispute_id")):
            seen = set()
            for r in results:
                for x in r[key]:
                    if x[idk] not in seen:
                        seen.add(x[idk])
                        out[key].append(x)
        return {"action": "final", "output": out}
    if agent == "integrator":
        rows = [json.loads(line[2:]) for line in user.splitlines() if line.startswith("- {")]
        return {"rows": [{k: r[k] for k in ("canonical_id", "record_id", "segment", "order_ids", "outstanding_balance")}
                         for r in rows]}
    if agent == "verifier_finalizer":
        cap = int(re.search(r"max_accounts: (\d+)", user).group(1))
        rule = re.search(r"rule_id: (\S+)", user).group(1)
        ranked = [json.loads(line.split(". ", 1)[1]) for line in user.splitlines() if re.match(r"^\d+\. \{", line)]
        pick = [r for r in ranked if r["eligible"]][:cap]
        return {"records": [{k: r[k] for k in ("canonical_id", "record_id", "order_ids", "outstanding_balance")} for r in pick],
                "proof_ids": [rule] + [r["record_id"] for r in pick], "note": "ok"}
    raise AssertionError(agent)


def _run_oracle(ws_dir, w):
    st = {k: v for k, v in W.public_world(w).items() if k != "public_task"}
    task = TaskContext(task_id="v__" + w["world_id"], benchmark="arb2_records", public=w["public_task"],
                       group_id=w["world_id"])
    r = asyncio.run(run_task(Workspace(ws_dir), MockProvider(responder=_oracle), task, tools=T.registry(),
                             tool_state=copy.deepcopy(st)))
    pred = {k: (r.final_output or {}).get(k) for k in W.PREDICTION_KEYS}
    return W.score(pred, w)


ORACLE_WORLDS = [(lv, 100000 + 37 * i) for lv in (1, 2, 3, 4) for i in range(7)]


def test_oracle_worker_healthy_matches_reference():
    for lv, seed in ORACLE_WORLDS:
        w = W.gen_world(seed, f"o{seed}", lv)
        s = _run_oracle(REF_WS, w)
        assert s["success"] == 1.0 and s["proof_ok"] == 1.0, (lv, seed, s)


@pytest.mark.parametrize("name", [n for n in M.VARIANTS if n != "healthy"])
def test_oracle_worker_fault_activates_exactly_on_flag(tmp_path, name):
    d, _ = _mutated(tmp_path, name)
    act = M.MUTATIONS[name]["activation"]
    n_on = 0
    for lv, seed in ORACLE_WORLDS:
        w = W.gen_world(seed, f"o{seed}", lv)
        flag = W.activation_flags(w)[act]
        ok = _run_oracle(d, w)["success"] == 1.0
        if M.MUTATIONS[name]["kind"] == "sham":
            assert ok, (name, lv, seed)
        else:
            assert ok == (not flag), (name, lv, seed, flag)
            n_on += flag
    if M.MUTATIONS[name]["kind"] != "sham":
        assert n_on >= 3, (name, n_on)


@pytest.mark.parametrize("pair", ["interacting_pair_a", "interacting_pair_b"])
def test_pair_single_repairs_are_each_valid(tmp_path, pair):
    """Each half of a pair alone is masked by the other safeguard (no effect); together they fail on flag worlds."""
    m = M.MUTATIONS[pair]
    worlds = [W.gen_world(s, f"o{s}", lv) for lv, s in ORACLE_WORLDS]
    on = [w for w in worlds if W.activation_flags(w)[m["activation"]]]
    assert on
    for k, edit in enumerate(m["edits"]):
        d = tmp_path / f"{pair}_{k}"
        shutil.copytree(REF_WS, d, ignore=shutil.ignore_patterns("__pycache__"))
        p = d / edit[0]
        p.write_text(p.read_text().replace(edit[1], edit[2]))
        for w in on:
            assert _run_oracle(d, w)["success"] == 1.0, (pair, k, w["world_id"])
    d, _ = _mutated(tmp_path, pair)
    assert all(_run_oracle(d, w)["success"] == 0.0 for w in on)


def test_multi_repair_alternative_locations_are_valid(tmp_path):
    d, _ = _mutated(tmp_path, "multi_repair")
    h = (d / "harness.py").read_text()
    alt_contract = h.replace('"orders": [{k: r.get(k) for k in ORDER_FIELDS} for r in payload.get("orders", [])]',
                             '"orders": [dict({k: r.get(k) for k in ORDER_FIELDS}, account_no=_acct(r.get("account_no"))) '
                             'for r in payload.get("orders", [])]')
    alt_join = h.replace('mine = [o for o in orders if o.get("account_no") == cur.get("account_no")',
                         'mine = [o for o in orders if _acct(o.get("account_no")) == _acct(cur.get("account_no"))')
    assert alt_contract != h and alt_join != h
    on = [W.gen_world(s, f"o{s}", lv) for lv, s in ORACLE_WORLDS]
    on = [w for w in on if W.activation_flags(w)["account_format_matters"]]
    for k, text in enumerate((alt_contract, alt_join)):
        (d / "harness.py").write_text(text)
        check_harness_source(text)
        assert all(_run_oracle(d, w)["success"] == 1.0 for w in on), k


MANIFEST = ROOT / "data/manifests/repairbench_v2_records.json"


@pytest.mark.skipif(not MANIFEST.exists(), reason="records arb2 not built on this machine")
def test_built_records_benchmark_structure_and_no_leakage():
    m = json.loads(MANIFEST.read_text())
    assert m["prediction_keys"] == list(W.PREDICTION_KEYS) and m["metric_keys"] == list(W.METRIC_KEYS)
    variants = sorted(m["variants"])
    assert len(variants) == 14 and all(re.fullmatch(r"v[0-9a-f]{6}", v) for v in variants)
    for vid in variants:
        for f in (ROOT / m["variants"][vid]["workspace"]).rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                low = f.read_text().lower()
                assert not [t for t in REVEALING if t in low], f
    worlds = [w for s in m["splits"].values() for w in s["world_ids"]]
    assert len(worlds) == len(set(worlds))
    for s in m["splits"].values():
        text = (ROOT / s["public_worlds"]).read_text()
        for k in ("reference", "flags", "balance_cents", "outstanding_balance"):
            assert f'"{k}"' not in text
        pub = json.loads(text)
        assert all(set(w["public_task"]) == {"request", "customer_ids"} for w in pub.values())
