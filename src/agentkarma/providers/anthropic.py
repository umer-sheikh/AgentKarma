"""Claude provider for the *offline* critic/programmer.

- Never instantiated by the deployment/evaluation path (enforced by tests in step 07).
- Every call passes through CostGuard: refused unless enabled and within caps.
- Structured output via `output_config.format` (JSON schema) when a schema is given.
- Sampling parameters are not sent (rejected by current models); depth is set with `effort`.
"""

from __future__ import annotations

import json
import time

from agentkarma.providers.base import GenerationSettings, ModelProvider, ModelResponse, request_hash
from agentkarma.providers.usage import CostGuard, Usage
from agentkarma.utils import load_env, redact


def _split_system(messages: list[dict]) -> tuple[list[dict] | None, list[dict]]:
    system_parts = [m["content"] for m in messages if m["role"] == "system"]
    rest = [m for m in messages if m["role"] != "system"]
    if not system_parts:
        return None, rest
    # stable system prefix is marked cacheable (prompt caching) to reduce repeated critic cost
    return [{"type": "text", "text": "\n\n".join(system_parts), "cache_control": {"type": "ephemeral"}}], rest


class AnthropicProvider(ModelProvider):
    name = "anthropic"

    def __init__(self, model_id: str, guard: CostGuard, purpose: str = "critic", max_retries: int = 2):
        import anthropic

        env = load_env()
        key = env.get("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY absent")
        self._secret = key
        self.model_id = model_id
        self.guard = guard
        self.purpose = purpose
        self.client = anthropic.Anthropic(api_key=key, max_retries=max_retries)

    def estimate_input_tokens(self, messages: list[dict]) -> int:
        # conservative character heuristic (≈3 chars/token) used only for the pre-call reservation
        return int(sum(len(m["content"]) if isinstance(m["content"], str) else len(json.dumps(m["content"]))
                       for m in messages) / 3) + 200

    def generate(self, messages: list[dict], settings: GenerationSettings) -> ModelResponse:
        import anthropic

        rh = request_hash(self.model_id, messages, settings)
        self.guard.check(self.model_id, self.estimate_input_tokens(messages), settings.max_output_tokens)
        system, msgs = _split_system(messages)
        kwargs: dict = {"model": self.model_id, "max_tokens": settings.max_output_tokens, "messages": msgs,
                        "timeout": settings.timeout_s}
        if system:
            kwargs["system"] = system
        output_config: dict = {}
        if settings.effort:
            output_config["effort"] = settings.effort
        if settings.json_schema:
            output_config["format"] = {"type": "json_schema", "schema": settings.json_schema}
        if output_config:
            kwargs["output_config"] = output_config
        t0 = time.perf_counter()
        try:
            resp = self.client.messages.create(**kwargs)
        except anthropic.APIError as e:
            self.guard.record(model=self.model_id, usage=Usage(), purpose=self.purpose, request_hash=rh,
                              status=f"error:{type(e).__name__}")
            raise RuntimeError(redact(f"Claude call failed: {type(e).__name__}: {e}", [self._secret])) from None
        latency = (time.perf_counter() - t0) * 1000
        u = resp.usage
        usage = Usage(input_tokens=u.input_tokens or 0, output_tokens=u.output_tokens or 0,
                      cache_creation_input_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
                      cache_read_input_tokens=getattr(u, "cache_read_input_tokens", 0) or 0)
        entry = self.guard.record(model=self.model_id, usage=usage, purpose=self.purpose, request_hash=rh,
                                  status=resp.stop_reason or "unknown",
                                  extra={"request_id": getattr(resp, "_request_id", None),
                                         "latency_ms": round(latency, 1)})
        text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
        parsed, perr = None, None
        if settings.json_schema:
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as e:
                perr = f"JSONDecodeError: {e}"
        return ModelResponse(
            text=text, parsed=parsed, parse_error=perr,
            usage={k: getattr(usage, k) for k in Usage.__dataclass_fields__},
            model_id=resp.model, latency_ms=latency, finish_reason=resp.stop_reason, request_hash=rh,
            provider=self.name,
            meta={"usd": entry["usd"], "request_id": entry.get("request_id"),
                  "stop_details": getattr(resp, "stop_details", None) and str(resp.stop_details)},
        )
