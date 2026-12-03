"""Provider interface shared by the Qwen worker, the Claude critic/programmer and mocks."""

from __future__ import annotations

import abc
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from agentkarma.providers.usage import Usage
from agentkarma.utils import sha256_obj


class GenerationSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    max_output_tokens: int = 768
    temperature: float | None = 0.2  # ignored by providers whose API rejects it (Claude)
    top_p: float | None = None
    seed: int | None = None
    json_schema: dict[str, Any] | None = None  # request structured JSON output when supported
    stop: tuple[str, ...] | None = None
    effort: str | None = None  # Claude only: low|medium|high|xhigh|max
    timeout_s: float = 120.0
    extra: dict[str, Any] = Field(default_factory=dict)


class ModelResponse(BaseModel):
    text: str
    parsed: Any | None = None
    parse_error: str | None = None
    usage: dict[str, int] = Field(default_factory=dict)
    model_id: str
    latency_ms: float
    finish_reason: str | None = None
    request_hash: str
    provider: str
    meta: dict[str, Any] = Field(default_factory=dict)

    def usage_obj(self) -> Usage:
        return Usage(**{k: int(v) for k, v in self.usage.items() if k in Usage.__dataclass_fields__})


def request_hash(model: str, messages: list[dict], settings: GenerationSettings, extra: Any = None) -> str:
    """Content hash of everything that determines the request (used for exact-match caching)."""
    return sha256_obj({"model": model, "messages": messages, "settings": settings.model_dump(), "extra": extra})


def settings_hash(settings: GenerationSettings) -> str:
    """Hash of generation settings excluding the seed (used to match recorded calls in replay)."""
    d = settings.model_dump()
    d.pop("seed", None)
    return sha256_obj(d)


class ModelProvider(abc.ABC):
    name: str = "base"
    model_id: str

    @abc.abstractmethod
    def generate(self, messages: list[dict], settings: GenerationSettings) -> ModelResponse:
        """Synchronous generation. `messages` are OpenAI-style role/content dicts."""

    async def agenerate(self, messages: list[dict], settings: GenerationSettings) -> ModelResponse:
        import asyncio

        return await asyncio.to_thread(self.generate, messages, settings)
