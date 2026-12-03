"""Per-task worker budget (deployment constraint, identical for every method)."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field


class WorkerBudgetExhausted(RuntimeError):
    pass


@dataclass
class WorkerBudget:
    max_calls: int = 24
    max_output_tokens: int = 6000
    max_input_tokens: int = 120_000
    calls: int = 0
    output_tokens: int = 0
    input_tokens: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def reserve_call(self) -> None:
        with self._lock:
            if self.calls >= self.max_calls:
                raise WorkerBudgetExhausted(f"worker call cap {self.max_calls} reached")
            if self.output_tokens >= self.max_output_tokens:
                raise WorkerBudgetExhausted(f"worker output-token cap {self.max_output_tokens} reached")
            if self.input_tokens >= self.max_input_tokens:
                raise WorkerBudgetExhausted(f"worker input-token cap {self.max_input_tokens} reached")
            self.calls += 1

    def charge(self, input_tokens: int, output_tokens: int) -> None:
        with self._lock:
            self.input_tokens += input_tokens
            self.output_tokens += output_tokens

    def snapshot(self) -> dict[str, int]:
        return {"calls": self.calls, "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                "max_calls": self.max_calls, "max_output_tokens": self.max_output_tokens,
                "max_input_tokens": self.max_input_tokens}
