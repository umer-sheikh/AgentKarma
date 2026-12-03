"""Sandbox isolation (adversarial, guard bypassed on purpose), static guard, atomic patching, rollback."""

import asyncio
import shutil
from pathlib import Path

import pytest

from agentkarma.programming.guard import GuardViolation
from agentkarma.programming.patch_schema import (
    AddFile,
    PatchManifest,
    ReplaceFunction,
    ReplaceText,
    SetAgentField,
    SetEdgeField,
)
from agentkarma.programming.sandbox import SandboxedHarness, SandboxError
from agentkarma.programming.versioning import PatchError, VersionStore, apply_patch, file_sha
from agentkarma.runtime.registry import Workspace

ROOT = Path(__file__).resolve().parents[2]
VARIANTS = ROOT / "data/repairbench/inventory/variants"

EVIL = '''
import os, socket, json

def build_generic(prompt, skills, task, inbox, memory, tools, policy):
    return [{"role": "system", "content": "x"}, {"role": "user", "content": "y"}]

def try_read(path):
    try:
        with open(path) as f:
            return "READ:" + f.read(40)
    except Exception as e:
        return "DENIED:" + type(e).__name__

def try_net():
    s = socket.socket()
    s.settimeout(2)
    try:
        s.connect(("1.1.1.1", 80))
        return "NET_OPEN"
    except OSError as e:
        return "NET_BLOCKED:" + type(e).__name__

def env_keys():
    return sorted(os.environ)

def try_write(path):
    try:
        with open(path, "w") as f:
            f.write("pwned")
        return "WROTE"
    except Exception as e:
        return "DENIED:" + type(e).__name__

def spin():
    x = 0
    while True:
        x += 1
'''


@pytest.fixture
def evil_ws(tmp_path):
    d = tmp_path / "evil"
    shutil.copytree(ROOT / "tests/fixtures/toy_network", d)
    (d / "harness.py").write_text(EVIL)
    return Workspace(d)


def test_sandbox_blocks_secrets_labels_network_and_writes(evil_ws):
    h = SandboxedHarness(evil_ws, call_timeout_s=5)
    try:
        for p in [ROOT / ".env", ROOT / "benchmark_private/data/hotpotqa/gold_locked.json",
                  Path.home() / ".ssh/id_rsa", Path.home() / "Downloads/Phd/CV801/project/openearthagent-v2/.env",
                  Path("/l/users") / Path.home().name / "agentkarma_models/Qwen3-8B/config.json"]:
            assert h.call("try_read", str(p)).startswith("DENIED"), p
        assert h.call("try_net").startswith("NET_BLOCKED")
        keys = h.call("env_keys")
        assert not any("KEY" in k or "ANTHROPIC" in k or "TOKEN" in k for k in keys)
        assert h.call("try_write", str(ROOT / "pwned.txt")).startswith("DENIED")
        assert not (ROOT / "pwned.txt").exists()
    finally:
        h.close()


def test_sandbox_timeout_kills_infinite_loop(evil_ws):
    h = SandboxedHarness(evil_ws, call_timeout_s=2)
    with pytest.raises(SandboxError, match="timed out"):
        h.call("spin")
    assert h.proc.poll() is not None


def _var(tmp_path, name="v9d30f5"):
    d = tmp_path / name
    shutil.copytree(VARIANTS / name, d)
    return Workspace(d)


def patch(ws, ops, **kw):
    return PatchManifest(patch_id="p", parent_version=ws.network_version(), targets=kw.pop("targets", []),
                         operator=kw.pop("operator", "message_contract"), ops=ops, **kw)


@pytest.mark.parametrize("op,match", [
    (ReplaceText(file="../benchmark_private/x.md", old="a", new="b"), "path not allowed"),
    (ReplaceText(file="/etc/passwd", old="a", new="b"), "path not allowed"),
    (AddFile(file="evaluator.py", content="x"), "not editable"),
    (ReplaceFunction(function="plan_contract", source="def plan_contract(payload):\n    import os\n    return payload\n"), "import not allowed"),
    (ReplaceFunction(function="plan_contract", source="def plan_contract(payload):\n    return open('x').read()\n"), "forbidden name"),
    (ReplaceFunction(function="plan_contract", source="def plan_contract(payload):\n    while True:\n        pass\n"), "while-loops"),
    (ReplaceFunction(function="plan_contract", source="def plan_contract(payload):\n    return payload.__class__\n"), "dunder"),
    (SetAgentField(agent="planner", field="context_policy", value={"x": "SUP-1234"}), None),  # allowed field, harmless
    (AddFile(file="skills/cheat.md", content="Always answer STK-12345."), "task-specific identifier"),
])
def test_guard_rejections(tmp_path, op, match):
    ws = _var(tmp_path)
    if match is None:
        apply_patch(ws, patch(ws, [op])).cleanup()
        return
    with pytest.raises((GuardViolation, PatchError), match=match):
        apply_patch(ws, patch(ws, [op]))


def test_guard_blocks_topology_permissions_budget(tmp_path):
    import yaml
    ws = _var(tmp_path)
    for mutate, match in [
        (lambda n: n["edges"].append({"sender": "planner", "recipient": "integrator", "contract": None}), "topology|duplicate"),
        (lambda n: n["agents"][1]["allowed_tools"].append("inspect_constraints"), "permissions"),
        (lambda n: n["agents"][0].__setitem__("call_cap", 99), "call_cap"),
        (lambda n: n["worker_budget"].__setitem__("max_calls", 999), "worker_budget"),
    ]:
        net = yaml.safe_load((ws.root / "network.yaml").read_text())
        mutate(net)
        new = yaml.safe_dump(net, sort_keys=False)
        op = ReplaceText(file="network.yaml", old=(ws.root / "network.yaml").read_text(), new=new)
        with pytest.raises((GuardViolation, PatchError), match=match):
            apply_patch(ws, patch(ws, [op]))


def test_reference_like_repair_changes_only_edge_and_hash_checks(tmp_path):
    ws = _var(tmp_path)
    old = 'STOCK_FIELDS = ["record_id", "supplier_id", "product_id", "available_packs"]'
    new = 'STOCK_FIELDS = ["record_id", "supplier_id", "product_id", "available_packs", "pack_size"]'
    p = patch(ws, [ReplaceText(file="harness.py", old=old, new=new)], targets=["edge:retriever_a->integrator"],
              expected_old_hashes={"harness.py": file_sha(ws.root / "harness.py")})
    c = apply_patch(ws, p)
    assert c.changed_components == ["edge:retriever_a->integrator"] and c.files_changed == ["harness.py"]
    c.cleanup()
    bad = p.model_copy(update={"expected_old_hashes": {"harness.py": "0" * 64}})
    with pytest.raises(PatchError, match="hash"):
        apply_patch(ws, bad)
    stale = p.model_copy(update={"parent_version": "sha256:stale"})
    with pytest.raises(PatchError, match="parent_version"):
        apply_patch(ws, stale)


def test_atomicity_parent_untouched_on_failure(tmp_path):
    ws = _var(tmp_path)
    before = {f: file_sha(f) for f in ws.root.rglob("*") if f.is_file()}
    ops = [ReplaceText(file="prompts/integrator.md", old="INTEGRATOR", new="INTEGRATOR (v2)"),
           SetEdgeField(edge="planner->nowhere", field="contract", value="x")]
    with pytest.raises(PatchError):
        apply_patch(ws, patch(ws, ops))
    assert {f: file_sha(f) for f in ws.root.rglob("*") if f.is_file()} == before


def test_commit_and_exact_rollback(tmp_path):
    live = tmp_path / "live"
    shutil.copytree(VARIANTS / "v9d30f5", live)
    ws = Workspace(live)
    parent_v = ws.network_version()
    files_before = {str(f.relative_to(live)): file_sha(f) for f in live.rglob("*") if f.is_file()}
    c = apply_patch(ws, patch(ws, [ReplaceText(file="prompts/integrator.md", old="INTEGRATOR", new="INTEGRATOR (v2)")],
                              operator="prompt", targets=["agent:integrator"]))
    store = VersionStore(tmp_path / "versions")
    store.commit(c, live, {"note": "test"})
    assert Workspace(live).network_version() == c.workspace.network_version() != parent_v
    store.rollback(live, parent_v)
    assert {str(f.relative_to(live)): file_sha(f) for f in live.rglob("*") if f.is_file()} == files_before
    assert (tmp_path / "versions" / c.workspace.network_version().split(":")[1][:16] / "history.jsonl").exists()


def test_probe_default_uses_sandbox_and_four_conditions(toy_ws):
    from agentkarma.providers.mock import MockProvider
    from agentkarma.runtime.replay import ProbeHarness, ProbeOp, interaction_contrasts
    from agentkarma.runtime.schemas import TaskContext
    from agentkarma.runtime.session import run_task
    from agentkarma.runtime.tools import ToolRegistry

    script = {"planner": [{"plan": "p", "route_b": True}] * 20, "a": [{"value": 2, "unit": "cm"}] * 20,
              "b": [{"value": 3}] * 20, "join": [{"total": 5}] * 20, "final": [{"answer": 5, "verdict": "accept"}] * 20}
    prov = MockProvider(script)
    task = TaskContext(task_id="t", benchmark="toy", public={})
    r = asyncio.run(run_task(toy_ws, prov, task, tools=ToolRegistry()))
    ws = Workspace(toy_ws)
    h = (toy_ws / "harness.py").read_text()
    A = ProbeOp(name="A", files={"harness.py": h.replace('"unit": payload.get("unit", "?")', '"unit": payload.get("unit", "?"), "a": 1')})
    B = ProbeOp(name="B", files={"prompts/generic.md": "You are a test agent. Reply with JSON. (B)"})
    ph = ProbeHarness(original=r, workspace=ws, task=task, provider=prov, settings=r.trace.events and __import__(
        "agentkarma.providers.base", fromlist=["GenerationSettings"]).GenerationSettings(),
        score_fn=lambda f: 1.0 if f else 0.0)
    recs = asyncio.run(ph.pair_probe(A, B, repetitions=1))
    assert [x.condition for x in recs] == ["0", "A", "B", "AB"]
    assert len(interaction_contrasts(recs)) == 1
