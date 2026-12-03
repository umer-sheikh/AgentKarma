"""Token usage accounting, dated pricing and the hard USD guard for live Claude calls.

Design:
- Every live call first *reserves* a worst-case cost (max input estimate + max_tokens output).
- The guard refuses if the reservation would exceed the stage cap, the global cap, or the
  per-run OPT_MAX_USD cap; or if ALLOW_REAL_CLAUDE != 1.
- After the call, the actual provider-reported usage is priced and appended to an
  append-only JSONL ledger (never rewritten). Cumulative spend is recomputed from the ledger,
  so the cap survives process restarts.
"""

from __future__ import annotations

import fcntl
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from agentkarma.utils import load_env, repo_root


class BudgetExceeded(RuntimeError):
    """Raised when a call would exceed a configured cap."""


class LiveCallsDisabled(RuntimeError):
    """Raised when live Claude calls are attempted without explicit enablement."""


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(*(a + b for a, b in zip(asdict(self).values(), asdict(other).values(), strict=True)))

    @property
    def total_input(self) -> int:
        return self.input_tokens + self.cache_creation_input_tokens + self.cache_read_input_tokens


@dataclass
class ModelPrice:
    input: float
    output: float
    cache_write: float
    cache_read: float

    def cost(self, u: Usage) -> float:
        return (u.input_tokens * self.input + u.output_tokens * self.output
                + u.cache_creation_input_tokens * self.cache_write
                + u.cache_read_input_tokens * self.cache_read) / 1e6


@dataclass
class BudgetConfig:
    global_cap_usd: float
    planned_total_usd: float
    stage_caps_usd: dict[str, float]
    ledger_path: str = "artifacts/cost_ledger.jsonl"


def load_pricing(path: Path | None = None) -> dict[str, ModelPrice]:
    p = path or repo_root() / "configs" / "pricing.yaml"
    data = yaml.safe_load(p.read_text())
    return {k: ModelPrice(**v) for k, v in data["models"].items()}


def load_budget_config(path: Path | None = None) -> BudgetConfig:
    p = path or repo_root() / "configs" / "budget.yaml"
    return BudgetConfig(**yaml.safe_load(p.read_text()))


@dataclass
class CostGuard:
    """Hard spend guard. One instance per process/run; state is the shared JSONL ledger."""

    stage: str
    run_id: str = "adhoc"
    run_cap_usd: float | None = None  # defaults to OPT_MAX_USD from env
    config: BudgetConfig = field(default_factory=load_budget_config)
    pricing: dict[str, ModelPrice] = field(default_factory=load_pricing)
    ledger_path: Path | None = None
    env: dict[str, str] = field(default_factory=load_env)

    def __post_init__(self) -> None:
        if self.stage not in self.config.stage_caps_usd:
            raise ValueError(f"unknown budget stage {self.stage!r}; known: {sorted(self.config.stage_caps_usd)}")
        if self.ledger_path is None:
            self.ledger_path = repo_root() / self.config.ledger_path
        if self.run_cap_usd is None:
            self.run_cap_usd = float(self.env.get("OPT_MAX_USD", "0") or 0)

    # ---- ledger -------------------------------------------------------------------------
    def _entries(self) -> list[dict]:
        p = Path(self.ledger_path)
        if not p.exists():
            return []
        return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]

    def spent(self, *, stage: str | None = None, run_id: str | None = None) -> float:
        tot = 0.0
        for e in self._entries():
            if stage is not None and e.get("stage") != stage:
                continue
            if run_id is not None and e.get("run_id") != run_id:
                continue
            tot += float(e.get("usd", 0.0))
        return tot

    # ---- checks ---------------------------------------------------------------------------
    def price(self, model: str) -> ModelPrice:
        if model not in self.pricing:
            raise BudgetExceeded(f"no dated price for model {model!r}; refusing live call")
        return self.pricing[model]

    def worst_case_usd(self, model: str, est_input_tokens: int, max_output_tokens: int) -> float:
        pr = self.price(model)
        return (est_input_tokens * max(pr.input, pr.cache_write) + max_output_tokens * pr.output) / 1e6

    def check(self, model: str, est_input_tokens: int, max_output_tokens: int) -> float:
        if self.env.get("ALLOW_REAL_CLAUDE", "0") != "1":
            raise LiveCallsDisabled("ALLOW_REAL_CLAUDE is not 1; live Claude calls are disabled")
        if not self.run_cap_usd or self.run_cap_usd <= 0:
            raise LiveCallsDisabled("OPT_MAX_USD (per-run cap) is 0; set an approved positive cap")
        need = self.worst_case_usd(model, est_input_tokens, max_output_tokens)
        stage_cap = self.config.stage_caps_usd[self.stage]
        checks = (
            ("global", self.spent(), self.config.global_cap_usd),
            (f"stage:{self.stage}", self.spent(stage=self.stage), stage_cap),
            (f"run:{self.run_id}", self.spent(run_id=self.run_id), self.run_cap_usd),
        )
        for name, used, cap in checks:
            if used + need > cap + 1e-12:
                raise BudgetExceeded(f"{name} cap ${cap:.2f} would be exceeded: spent ${used:.4f} + "
                                     f"worst-case ${need:.4f}")
        return need

    def record(self, *, model: str, usage: Usage, purpose: str, request_hash: str = "",
               status: str = "ok", extra: dict | None = None) -> dict:
        usd = self.price(model).cost(usage)
        entry = {
            "ts": time.time(), "stage": self.stage, "run_id": self.run_id, "model": model,
            "purpose": purpose, "status": status, "request_hash": request_hash,
            **asdict(usage), "usd": round(usd, 8), **(extra or {}),
        }
        p = Path(self.ledger_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.write(json.dumps(entry, sort_keys=True) + "\n")
            fcntl.flock(f, fcntl.LOCK_UN)
        return entry

    def summary(self) -> dict:
        return {
            "global_spent_usd": round(self.spent(), 6),
            "global_cap_usd": self.config.global_cap_usd,
            "stage": self.stage,
            "stage_spent_usd": round(self.spent(stage=self.stage), 6),
            "stage_cap_usd": self.config.stage_caps_usd[self.stage],
            "run_id": self.run_id,
            "run_spent_usd": round(self.spent(run_id=self.run_id), 6),
            "run_cap_usd": self.run_cap_usd,
        }
