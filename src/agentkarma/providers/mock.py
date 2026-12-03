"""Deterministic scripted provider for unit tests and CI (never used for reported results)."""

from __future__ import annotations

import json
import threading
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from agentkarma.providers.base import GenerationSettings, ModelProvider, ModelResponse, request_hash

Responder = Callable[[str, list[dict], int], Any]  # (agent_id, messages, call_index) -> text|dict


class MockProvider(ModelProvider):
    """Returns scripted outputs per agent.

    `script` maps agent_id -> list of outputs (str or JSON-able) consumed in order, or a callable
    responder(agent_id, messages, call_index). Token usage is a fixed function of text length, so
    accounting tests are deterministic.
    """

    name = "mock"

    def __init__(self, script: dict[str, list[Any]] | None = None, responder: Responder | None = None,
                 model_id: str = "mock-worker"):
        self.script = {k: list(v) for k, v in (script or {}).items()}
        self.responder = responder
        self.model_id = model_id
        self.calls: dict[str, int] = defaultdict(int)
        self.log: list[dict] = []
        self._lock = threading.Lock()

    def generate(self, messages: list[dict], settings: GenerationSettings) -> ModelResponse:
        agent = settings.extra.get("agent_id", "?")
        with self._lock:
            i = self.calls[agent]
            self.calls[agent] += 1
        if self.responder is not None:
            out = self.responder(agent, messages, i)
        else:
            seq = self.script.get(agent)
            if not seq or i >= len(seq):
                raise RuntimeError(f"mock script exhausted for agent {agent!r} (call {i})")
            out = seq[i]
        text = out if isinstance(out, str) else json.dumps(out)
        n_in = sum(len(m["content"]) for m in messages) // 4
        n_out = max(1, len(text) // 4)
        with self._lock:
            self.log.append({"agent": agent, "call": i, "messages": messages, "text": text})
        return ModelResponse(text=text, usage={"input_tokens": n_in, "output_tokens": n_out},
                             model_id=self.model_id, latency_ms=0.0, finish_reason="stop",
                             request_hash=request_hash(self.model_id, messages, settings), provider=self.name)
