"""Official HotpotQA scorer fixture (hand-computed) and label-isolation tests."""

import ast
import json
from pathlib import Path

import pytest

from agentkarma.evaluation.client import EvaluatorClient

ROOT = Path(__file__).resolve().parents[2]
FIX = str(ROOT / "tests/fixtures/eval_data")
PRED = {"answer": {"g1": "the Barack Obama!", "g2": "no", "g3": "Paris"},
        "sp": {"g1": [["A", 0], ["C", 2]], "g2": [["X", 0]]}}  # g3 sp missing on purpose
EXPECTED_PER_TASK = {
    "g1": {"em": 1.0, "f1": 1.0, "sp_em": 0.0, "sp_f1": 0.5, "joint_em": 0.0, "joint_f1": 0.5},
    "g2": {"em": 0.0, "f1": 0.0, "sp_em": 1.0, "sp_f1": 1.0, "joint_em": 0.0, "joint_f1": 0.0},
    "g3": {"em": 0.0, "f1": 2 / 3, "sp_em": 0.0, "sp_f1": 0.0, "joint_em": 0.0, "joint_f1": 0.0},
}


@pytest.fixture
def client():
    c = EvaluatorClient(("fixture",), data_dir=FIX)
    yield c
    c.close()


def test_per_task_scores_hand_computed(client):
    for tid, exp in EXPECTED_PER_TASK.items():
        sp = PRED["sp"].get(tid)
        s = client.score("hotpotqa", "fixture", tid, {"answer": PRED["answer"][tid], "sp": sp})
        for k, v in exp.items():
            assert s[k] == pytest.approx(v), (tid, k)


def test_official_eval_matches_mean_of_per_task(client):
    off = client.official_eval("hotpotqa", "fixture", PRED)
    assert off["em"] == pytest.approx(1 / 3) and off["f1"] == pytest.approx((1 + 0 + 2 / 3) / 3)
    assert off["sp_em"] == pytest.approx(1 / 3) and off["sp_f1"] == pytest.approx(0.5)
    assert off["joint_f1"] == pytest.approx(0.5 / 3) and off["joint_em"] == 0
    for k in ("em", "f1", "sp_em", "sp_f1", "joint_em", "joint_f1"):
        mean = sum(e[k] for e in EXPECTED_PER_TASK.values()) / 3
        assert off[k] == pytest.approx(mean)


def test_locked_split_refused_without_flag():
    with pytest.raises(PermissionError):
        EvaluatorClient(("opt", "locked"))
    c = EvaluatorClient(("fixture",), data_dir=FIX)
    try:
        with pytest.raises(PermissionError):
            c.score("hotpotqa", "locked", "x", {"answer": "", "sp": []})
    finally:
        c.close()


def test_evaluator_process_has_no_credentials(client):
    env = Path(f"/proc/{client.proc.pid}/environ").read_bytes().decode(errors="ignore")
    assert "ANTHROPIC" not in env and "API_KEY" not in env


def test_src_never_imports_benchmark_private():
    offenders = []
    # Path strings are allowed only where a private script is *launched out of process*:
    # evaluation/client.py (evaluator server), cli.py (repairbench build), hotpotqa/prepare.py (writes gold).
    launchers = {("evaluation", "client.py"), ("agentkarma", "cli.py"), ("hotpotqa", "prepare.py")}
    for p in (ROOT / "src/agentkarma").rglob("*.py"):
        tree = ast.parse(p.read_text())
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
                if any("benchmark_private" in n for n in names):
                    offenders.append(str(p))
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and "benchmark_private" in node.value:
                if (p.parent.name, p.name) not in launchers:
                    offenders.append(f"{p}: string reference")
    assert not offenders, offenders


MANIFEST = ROOT / "data/manifests/hotpotqa_splits.json"


@pytest.mark.skipif(not MANIFEST.exists() or not (ROOT / "data/public/hotpotqa/public/pilot.jsonl").exists(),
                    reason="HotpotQA data not prepared on this machine")
def test_hotpot_splits_disjoint_public_and_hash_verified():
    from agentkarma.benchmarks.hotpotqa.adapter import HotpotQA

    m = json.loads(MANIFEST.read_text())
    ids = [i for v in m["splits"].values() for i in v["ids"]]
    assert len(ids) == len(set(ids)) == 650
    hp = HotpotQA()
    for split in ("pilot", "opt", "accept", "locked"):
        t = hp.load_public_task(split, hp.list_tasks(split)[0])
        assert set(t.public) == {"question", "context"}
        assert all(set(p) == {"title", "sentences"} for p in t.public["context"])
    assert m["locked_name"].startswith("sampled official dev")
