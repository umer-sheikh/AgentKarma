"""Step/run manifest writer: git state, config/data hashes, model identity, artifacts."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agentkarma.doctor import git_info
from agentkarma.utils import repo_root, sha256_file


def file_hashes(paths: list[str | Path]) -> dict[str, str]:
    out = {}
    for p in paths:
        pp = repo_root() / p if not Path(p).is_absolute() else Path(p)
        if pp.is_file():
            out[str(p)] = sha256_file(pp)
        elif pp.is_dir():
            for f in sorted(pp.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts:
                    out[str(f.relative_to(repo_root()))] = sha256_file(f)
    return out


def write_step_manifest(step_dir: str | Path, *, step: str, status: str, run_ids: list[str],
                        configs: list[str] | None = None, artifacts: list[str] | None = None,
                        extra: dict[str, Any] | None = None) -> Path:
    step_dir = repo_root() / step_dir
    m = {
        "step": step,
        "status": status,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "run_ids": run_ids,
        "git": git_info(),
        "config_sha256": file_hashes(configs or []),
        "artifacts": artifacts or [],
        **(extra or {}),
    }
    p = step_dir / "manifest.json"
    p.write_text(json.dumps(m, indent=2, sort_keys=True))
    return p
