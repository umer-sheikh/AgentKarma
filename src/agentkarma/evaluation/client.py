"""Client for the independent evaluator process (benchmark_private/evaluator_server.py)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from typing import Any

from agentkarma.utils import repo_root

OPTIMIZER_SPLITS = ("pilot", "opt", "accept", "dev", "checkpoint")


class EvaluatorClient:
    def __init__(self, allowed_splits: tuple[str, ...] = OPTIMIZER_SPLITS, *, allow_locked: bool = False,
                 data_dir: str | None = None):
        allowed = list(allowed_splits)
        if allow_locked:
            allowed.append("locked")
        elif "locked" in allowed:
            raise PermissionError("locked split requires allow_locked=True (final evaluation CLI only)")
        server = repo_root() / "benchmark_private" / "evaluator_server.py"
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONNOUSERSITE": "1"}  # no credentials passed
        cmd = [sys.executable, "-I", str(server), "--allowed", ",".join(allowed)]
        if data_dir:
            cmd += ["--data-dir", data_dir]
        self.proc = subprocess.Popen(cmd,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, env=env, bufsize=1)
        self._lock = threading.Lock()
        self.allowed = tuple(allowed)
        self.n_requests = 0

    def _call(self, req: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            assert self.proc.stdin and self.proc.stdout
            self.proc.stdin.write(json.dumps(req) + "\n")
            self.proc.stdin.flush()
            line = self.proc.stdout.readline()
            self.n_requests += 1
        if not line:
            err = self.proc.stderr.read() if self.proc.stderr else ""
            raise RuntimeError(f"evaluator process died: {err[-500:]}")
        resp = json.loads(line)
        if not resp.get("ok"):
            raise PermissionError(resp["error"]) if resp["error"].startswith("PermissionError") else RuntimeError(resp["error"])
        return resp

    def score(self, benchmark: str, split: str, task_id: str, prediction: dict) -> dict[str, float]:
        return self._call({"op": "score", "benchmark": benchmark, "split": split, "task_id": task_id,
                           "prediction": prediction})["scores"]

    def official_eval(self, benchmark: str, split: str, predictions: dict, task_ids: list[str] | None = None) -> dict:
        return self._call({"op": "official_eval", "benchmark": benchmark, "split": split, "predictions": predictions,
                           "task_ids": task_ids})["official"]

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.stdin.close()  # type: ignore[union-attr]
            self.proc.wait(timeout=10)

    def __enter__(self) -> EvaluatorClient:
        return self

    def __exit__(self, *a: Any) -> None:
        self.close()
