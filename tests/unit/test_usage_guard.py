"""Budget guard: refuses live calls unless explicitly enabled and within every cap."""

import json

import pytest

from agentkarma.providers.usage import (
    BudgetConfig,
    BudgetExceeded,
    CostGuard,
    LiveCallsDisabled,
    ModelPrice,
    Usage,
)

PRICES = {"m": ModelPrice(input=4.0, output=20.0, cache_write=5.0, cache_read=0.2)}
CFG = BudgetConfig(global_cap_usd=1.0, planned_total_usd=1.0, stage_caps_usd={"a": 0.5, "b": 0.8})


def guard(tmp_path, stage="a", run_cap=0.3, allow="1", run_id="r1"):
    return CostGuard(stage=stage, run_id=run_id, run_cap_usd=run_cap, config=CFG, pricing=PRICES,
                     ledger_path=tmp_path / "ledger.jsonl", env={"ALLOW_REAL_CLAUDE": allow})


def test_disabled_by_default(tmp_path):
    g = guard(tmp_path, allow="0")
    with pytest.raises(LiveCallsDisabled):
        g.check("m", 1000, 100)


def test_zero_run_cap_refuses(tmp_path):
    g = CostGuard(stage="a", config=CFG, pricing=PRICES, ledger_path=tmp_path / "l.jsonl",
                  env={"ALLOW_REAL_CLAUDE": "1", "OPT_MAX_USD": "0"})
    with pytest.raises(LiveCallsDisabled):
        g.check("m", 10, 10)


def test_unknown_model_refused(tmp_path):
    with pytest.raises(BudgetExceeded):
        guard(tmp_path).check("unknown-model", 10, 10)


def test_cost_formula():
    u = Usage(input_tokens=1_000_000, output_tokens=100_000, cache_creation_input_tokens=200_000,
              cache_read_input_tokens=1_000_000)
    assert PRICES["m"].cost(u) == pytest.approx(4.0 + 2.0 + 1.0 + 0.2)


def test_run_stage_global_caps_and_persistence(tmp_path):
    g = guard(tmp_path, run_cap=0.3)
    # worst case for 10k in / 1k out = 10k*5 + 1k*20 = 0.07 USD
    assert g.check("m", 10_000, 1_000) == pytest.approx(0.07)
    g.record(model="m", usage=Usage(input_tokens=50_000, output_tokens=2_500), purpose="t")  # 0.25
    with pytest.raises(BudgetExceeded, match="run:r1"):
        g.check("m", 10_000, 1_000)  # 0.25 + 0.07 > 0.3
    # a fresh guard (new process) re-reads the ledger: stage a has 0.25, cap 0.5
    g2 = guard(tmp_path, run_cap=10.0, run_id="r2")
    g2.record(model="m", usage=Usage(input_tokens=50_000, output_tokens=2_500), purpose="t")  # stage a = 0.5
    with pytest.raises(BudgetExceeded, match="stage:a"):
        g2.check("m", 100, 10)
    # stage b still has room, but global (1.0) applies across stages
    g3 = guard(tmp_path, stage="b", run_cap=10.0, run_id="r3")
    g3.record(model="m", usage=Usage(input_tokens=100_000, output_tokens=0), purpose="t")  # 0.4 -> global 0.9
    g3.check("m", 10_000, 1_000)  # 0.9 + 0.07 <= 1.0 is still allowed
    with pytest.raises(BudgetExceeded, match="global"):
        g3.check("m", 20_000, 1_000)  # 0.9 + 0.12 > 1.0
    lines = (tmp_path / "ledger.jsonl").read_text().splitlines()
    assert len(lines) == 3 and all("usd" in json.loads(x) for x in lines)


def test_ledger_never_contains_key(tmp_path):
    g = guard(tmp_path)
    g.record(model="m", usage=Usage(input_tokens=1), purpose="x")
    assert "sk-ant" not in (tmp_path / "ledger.jsonl").read_text()
