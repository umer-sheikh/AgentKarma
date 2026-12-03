"""Frozen local worker served by vLLM through its OpenAI-compatible API.

All agents share this one provider and server. Qwen3 thinking is disabled via the chat template
(`chat_template_kwargs.enable_thinking=false`). Structured output uses `response_format`
json_schema (vLLM guided decoding).
"""

from __future__ import annotations

import time

from agentkarma.providers.base import GenerationSettings, ModelProvider, ModelResponse, request_hash


class VLLMProvider(ModelProvider):
    name = "vllm"

    def __init__(self, base_url: str, model_id: str, api_key: str = "local-only", enable_thinking: bool = False,
                 top_k: int | None = 20, timeout_s: float = 300.0):
        from openai import OpenAI

        self.client = OpenAI(base_url=base_url, api_key=api_key, timeout=timeout_s, max_retries=0)
        self.model_id = model_id
        self.enable_thinking = enable_thinking
        self.top_k = top_k

    def generate(self, messages: list[dict], settings: GenerationSettings) -> ModelResponse:
        rh = request_hash(self.model_id, messages, settings, {"thinking": self.enable_thinking})
        extra_body: dict = {"chat_template_kwargs": {"enable_thinking": self.enable_thinking}}
        if self.top_k is not None:
            extra_body["top_k"] = self.top_k
        kwargs: dict = {"model": self.model_id, "messages": messages, "max_tokens": settings.max_output_tokens,
                        "extra_body": extra_body, "timeout": settings.timeout_s}
        if settings.temperature is not None:
            kwargs["temperature"] = settings.temperature
        if settings.top_p is not None:
            kwargs["top_p"] = settings.top_p
        if settings.seed is not None:
            kwargs["seed"] = settings.seed
        if settings.stop:
            kwargs["stop"] = list(settings.stop)
        if settings.json_schema is not None:
            kwargs["response_format"] = {"type": "json_schema",
                                         "json_schema": {"name": "output", "schema": settings.json_schema}}
        t0 = time.perf_counter()
        resp = self.client.chat.completions.create(**kwargs)
        latency = (time.perf_counter() - t0) * 1000
        choice = resp.choices[0]
        u = resp.usage
        return ModelResponse(
            text=choice.message.content or "",
            usage={"input_tokens": u.prompt_tokens if u else 0, "output_tokens": u.completion_tokens if u else 0},
            model_id=resp.model, latency_ms=latency, finish_reason=choice.finish_reason, request_hash=rh,
            provider=self.name,
        )
