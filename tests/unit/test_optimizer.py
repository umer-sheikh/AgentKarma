"""End-to-end optimization loop with mock worker/critic/programmer (synthetic toy; not a result)."""

import asyncio
import json
import shutil
import sys

import pytest
from tests_support import TOY, ComputingMock, FakeEvaluator, ToyBench

from agentkarma.credit.critic import Critic
from agentkarma.credit.ledger import Ledger
from agentkarma.programming.optimizer import Optimizer, OptimizerConfig, prepare_live_dir
from agentkarma.programming.programmer import Programmer
from agentkarma.providers.base import GenerationSettings
from agentkarma.providers.mock import MockProvider
from agentkarma.runtime.registry import Workspace

FAULT_OLD = 'return {"value": payload.get("value"), "unit": payload.get("unit", "?")}'
FAULT_NEW = 'return {"unit": payload.get("unit", "?")}'


def faulty_toy(tmp_path):
    d = tmp_path / "toy_faulty"
    shutil.copytree(TOY, d)
    h = d / "harness.py"
    h.write_text(h.read_text().replace(FAULT_OLD, FAULT_NEW))
    return d


def critic_responder(ws):
    vers = ws.component_versions()

    def resp(agent, messages, i):
        text = messages[-1]["content"]
        tid = text.split("\n", 1)[0].split(": ", 1)[1]
        ev = next(line.split()[0] for line in text.splitlines() if "message_delivered" in line and "edge:a->join" in line)
        return {"task_id": tid, "summary": "value lost on edge a->join", "votes": [
            {"component_id": "edge:a->join", "version": vers["edge:a->join"][:19], "event_ids": [ev], "category": "serialization",
             "role": "interface", "signed_credit": -0.9, "local_correctness": False, "confidence": 0.9, "unknown": False,
             "evidence": "delivered payload lacks value", "role_violation": "", "proposed_probe": "restore value",
             "alternatives": []},
            {"component_id": "agent:b", "version": vers["agent:b"][:19], "event_ids": [ev], "category": "none",
             "role": "faithful", "signed_credit": 0.5, "local_correctness": True, "confidence": 0.8, "unknown": False,
             "evidence": "ok", "role_violation": "", "proposed_probe": "", "alternatives": []}]}
    return resp


def programmer_responder(agent, messages, i):
    assert "edge:a->join" in messages[-1]["content"]  # the selected target is in the packet
    return {"diagnosis": "contract drops value", "targets": ["edge:a->join"], "operator": "message_contract",
            "ops": [{"op": "replace_text", "file": "harness.py", "old": FAULT_NEW, "new": FAULT_OLD}],
            "expected_benefit": "value reaches join", "risk": "none"}


def make_opt(tmp_path, method="agentkarma"):
    src = faulty_toy(tmp_path)
    out = tmp_path / f"opt_{method}"
    live = prepare_live_dir(src, out)
    ws = Workspace(live)
    bench = ToyBench()
    stream = [("dev", t) for t in bench.list_tasks("dev")]
    panel = [("accept", t) for t in bench.list_tasks("accept")]
    cfg = OptimizerConfig(method=method, episodes=2, batch_size=4, max_critic_tasks=2, probe_tasks=2, accept_panel_size=4,
                          family="toybench", concurrency=2)
    critic = Critic(MockProvider(responder=critic_responder(ws)), GenerationSettings(max_output_tokens=512))
    prog = Programmer(MockProvider(responder=programmer_responder), GenerationSettings(max_output_tokens=512))
    led = Ledger(out / "ledger.sqlite")
    return Optimizer(cfg, bench, live, ComputingMock(), GenerationSettings(), stream, panel, led, out, critic, prog,
                     evaluator=FakeEvaluator()), out, live, led


def test_end_to_end_accepts_targeted_repair(tmp_path):
    opt, out, live, led = make_opt(tmp_path)
    parent = Workspace(live).network_version()
    summary = asyncio.run(opt.run())
    eps = [json.loads(x) for x in (out / "episodes.jsonl").read_text().splitlines()]
    assert eps[0]["targets"] == ["edge:a->join"] and eps[0]["outcome"] == "accepted"
    assert eps[0]["probe_mean_delta"] == pytest.approx(1.0) and eps[0]["gain"] == pytest.approx(1.0)
    assert eps[0]["changed_components"] == ["edge:a->join"]
    assert eps[1]["batch_mean"] == 1.0 and eps[1]["outcome"] == "no_failures_in_batch"
    assert summary["final_version"] != parent and summary["status"] == "completed"
    att = [json.loads(x) for x in (out / "patch_attempts.jsonl").read_text().splitlines()]
    assert att[0]["outcome"] == "accepted" and att[0]["parent"] == parent  # parent is the pre-commit version
    st = led.stats()
    assert any(k[5] == "patch_uplift" for k in st) and any(k[5] == "repair_uplift" for k in st)
    # incident interface reset is not needed here (edge patch); the patched edge got a new version key
    assert (out / "versions").exists() and summary["costs"]["probe_replays"] == 4


def test_rejected_patch_is_rolled_back_and_recorded(tmp_path):
    opt, out, live, led = make_opt(tmp_path)

    def bad_prog(agent, messages, i):
        return {"diagnosis": "x", "targets": ["agent:b"], "operator": "prompt",
                "ops": [{"op": "replace_text", "file": "prompts/generic.md", "old": "Reply with JSON.",
                         "new": "Reply with JSON please."}], "expected_benefit": "", "risk": ""}
    opt.programmer = Programmer(MockProvider(responder=bad_prog), GenerationSettings(max_output_tokens=512))
    parent = Workspace(live).network_version()
    summary = asyncio.run(opt.run())
    eps = [json.loads(x) for x in (out / "episodes.jsonl").read_text().splitlines()]
    assert all(e["outcome"] in ("probe_rejected", "rejected") for e in eps)
    assert summary["final_version"] == parent  # nothing committed
    assert len((out / "patch_attempts.jsonl").read_text().splitlines()) == 2  # failures preserved


def test_guard_rejection_is_an_attempt(tmp_path):
    opt, out, live, led = make_opt(tmp_path)

    def evil(agent, messages, i):
        return {"diagnosis": "x", "targets": ["edge:a->join"], "operator": "message_contract",
                "ops": [{"op": "replace_function", "function": "keep_value_unit",
                         "source": "def keep_value_unit(payload):\n    import os\n    return payload\n"}],
                "expected_benefit": "", "risk": ""}
    opt.programmer = Programmer(MockProvider(responder=evil), GenerationSettings(max_output_tokens=512))
    asyncio.run(opt.run())
    att = [json.loads(x) for x in (out / "patch_attempts.jsonl").read_text().splitlines()]
    assert att[0]["outcome"] == "guard_rejected" and "import" in att[0]["reason"]


def test_optimizer_cannot_use_locked_split(tmp_path):
    opt, *_ = make_opt(tmp_path)
    with pytest.raises(AssertionError, match="locked"):
        Optimizer(opt.cfg, opt.bench, opt.live_dir, opt.worker, GenerationSettings(), [("locked", "x")], opt.panel,
                  opt.ledger, opt.out, opt.critic, opt.programmer, evaluator=FakeEvaluator())


def test_deployment_path_does_not_import_anthropic():
    import subprocess
    code = ("import sys, agentkarma.evaluation.deploy as d; "
            "print('agentkarma.providers.anthropic' in sys.modules, 'anthropic' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split()
    assert out == ["False", "False"]


def test_raw_history_ledger_runs_critic_and_shows_ledger_full_scope(tmp_path):
    """B4+L (H1' ablation): raw history plus the ranked ledger; the programmer chooses the target."""
    opt, out, live, led = make_opt(tmp_path, method="raw_history_ledger")
    packets = []
    inner = opt.programmer.propose

    def spy(ws, packet, pid, allowed_targets=None):
        packets.append(packet)
        return inner(ws, packet, pid, allowed_targets=allowed_targets)
    opt.programmer.propose = spy
    asyncio.run(opt.run())
    eps = [json.loads(x) for x in (out / "episodes.jsonl").read_text().splitlines()]
    assert eps[0]["critic_reviews"] == 2 and eps[0]["targets"] is None  # critic ran; no pre-selected target
    assert "RAW HISTORY" in packets[0] and "REPUTATION LEDGER" in packets[0] and "ALL EDITABLE COMPONENTS" in packets[0]
    assert "probe_mean_delta" not in eps[0] and eps[0]["outcome"] == "accepted"


def test_agentkarma_noprobe_selects_by_ledger_without_probe(tmp_path):
    opt, out, live, led = make_opt(tmp_path, method="agentkarma_noprobe")
    summary = asyncio.run(opt.run())
    eps = [json.loads(x) for x in (out / "episodes.jsonl").read_text().splitlines()]
    assert eps[0]["targets"] == ["edge:a->join"] and eps[0]["outcome"] == "accepted"
    assert "probe_mean_delta" not in eps[0] and summary["costs"]["probe_replays"] == 0
