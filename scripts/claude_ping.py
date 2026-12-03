"""Step 00 task 0.6: minimal live check that pinned Claude model IDs are accessible, that
structured JSON output works and that usage fields are returned. Tiny cost, logged to the
cost ledger. Usage:
  ALLOW_REAL_CLAUDE=1 OPT_MAX_USD=0.05 .venv/bin/python scripts/claude_ping.py --out <jsonl>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from agentkarma.providers.anthropic import AnthropicProvider
from agentkarma.providers.base import GenerationSettings
from agentkarma.providers.usage import CostGuard
from agentkarma.utils import repo_root

SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}, "sum": {"type": "integer"}},
    "required": ["ok", "sum"],
    "additionalProperties": False,
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    cfg = yaml.safe_load((repo_root() / "configs/models/critic.yaml").read_text())
    models = sorted({cfg["critic"]["model_id"], cfg["second_critic"]["model_id"]})
    guard = CostGuard(stage="s00_07_smoke", run_id="s00_claude_ping")
    rows = []
    for m in models:
        prov = AnthropicProvider(m, guard, purpose="ping")
        r = prov.generate(
            [{"role": "system", "content": "You are a JSON-only test endpoint."},
             {"role": "user", "content": "Return ok=true and the sum of 17 and 25."}],
            GenerationSettings(max_output_tokens=512, json_schema=SCHEMA, effort="low", timeout_s=120),
        )
        row = {"requested_model": m, "returned_model": r.model_id, "finish_reason": r.finish_reason,
               "parsed": r.parsed, "parse_error": r.parse_error, "correct": r.parsed == {"ok": True, "sum": 42},
               "usage": r.usage, "usd": r.meta["usd"], "latency_ms": round(r.latency_ms, 1),
               "request_id": r.meta["request_id"]}
        rows.append(row)
        print(json.dumps(row))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    print(json.dumps(guard.summary()))


if __name__ == "__main__":
    main()
