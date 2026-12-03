"""Small shared helpers: repo paths, .env loading (no secret logging), stable hashing."""

from __future__ import annotations

import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any


@lru_cache(maxsize=1)
def repo_root() -> Path:
    env = os.environ.get("AGENTKARMA_ROOT")
    if env:
        return Path(env).resolve()
    here = Path(__file__).resolve()
    for p in here.parents:
        if (p / "pyproject.toml").exists() and (p / "src" / "agentkarma").exists():
            return p
    return Path.cwd()


def load_env(path: Path | None = None) -> dict[str, str]:
    """Return .env values overlaid by real environment variables. Values are never logged."""
    values: dict[str, str] = {}
    p = path or repo_root() / ".env"
    if p.exists():
        for raw in p.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip().strip('"').strip("'")
    for k, v in os.environ.items():
        if k in values or k.startswith(("ANTHROPIC_", "QWEN_", "WORKER_", "CLAUDE_", "OPT_", "ALLOW_")):
            values[k] = v
    return values


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_obj(obj: Any) -> str:
    return "sha256:" + sha256_text(canonical_json(obj))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def redact(text: str, secrets: list[str] | None = None) -> str:
    """Replace any known secret values and anything that looks like an Anthropic key."""
    import re

    out = re.sub(r"sk-ant-[A-Za-z0-9_\-]{8,}", "[REDACTED_KEY]", text)
    for s in secrets or []:
        if s and len(s) >= 8:
            out = out.replace(s, "[REDACTED]")
    return out
