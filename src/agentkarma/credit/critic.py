"""Frontier critic: observable-trace digest -> structured, evidence-linked votes (validated).

The critic sees only: component list (ids, versions, declared roles/contracts, prompt excerpts), the
public task, the dev evaluator's *scores* (never gold content), and the observable trace (consumed
contexts, tool calls/results, outputs, deliveries, drops, validations). Each vote must cite existing
event ids and a known component at its current version. Invalid votes are rejected individually; an
unparsable response is retried once, after which the critic abstains on that task.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jsonschema

from agentkarma.credit.rubric import VOTE_SCHEMA
from agentkarma.providers.base import GenerationSettings, ModelProvider
from agentkarma.runtime.agent import extract_json
from agentkarma.runtime.registry import Workspace
from agentkarma.runtime.schemas import TraceEvent
from agentkarma.utils import canonical_json, sha256_text

PROMPT_PATH = Path(__file__).parent / "prompts" / "critic_system.md"
PROMPT_VERSION = "critic-v1:" + sha256_text(PROMPT_PATH.read_text())[:12]


def _short(v: str | None) -> str:
    return (v or "")[:19]  # "sha256:" + 12 hex


def _clip(x: Any, n: int) -> str:
    s = x if isinstance(x, str) else canonical_json(x)
    return s if len(s) <= n else s[: n - 20] + f" …[+{len(s) - n + 20} chars]"


@dataclass
class CriticInput:
    task_id: str
    family: str
    text: str
    event_index: dict[str, str]  # short id ("e12") -> full event id
    components: dict[str, str]  # component id -> full version
    outcome: dict[str, Any]


def build_input(events: list[TraceEvent], store: Any, workspace: Workspace, task_public: dict, outcome: dict,
                family: str, *, payload_chars: int = 700, context_chars: int = 2400) -> CriticInput:
    spec = workspace.spec
    versions = workspace.component_versions()
    lines = ["COMPONENTS"]
    for a in spec.agents:
        prompt = workspace.prompt(a.prompt_file)
        lines.append(f"- agent:{a.id} version={_short(versions[f'agent:{a.id}'])} role={a.role} tools={a.allowed_tools} "
                     f"validator={a.output_validator or 'none'}\n  prompt: {_clip(prompt, 900)}")
    for e in spec.edges:
        lines.append(f"- {e.id} version={_short(versions[e.id])} contract={e.contract or 'identity'} "
                     f"required_fields={e.required_fields} condition={e.condition or 'always'}"
                     + (" feedback=true" if e.feedback else ""))
    lines += ["", "TASK (public input)", _clip(task_public, 3000), "",
              "OUTCOME (independent dev evaluator, scores only)", canonical_json(outcome), "", "TRACE"]
    idx: dict[str, str] = {}
    seen_context: set[str] = set()
    for ev in events:
        sid = f"e{ev.index}"
        idx[sid] = ev.event_id
        who = ev.component_id if ev.kind in ("message_delivered", "message_dropped") else (ev.agent_id or "-")
        head = f"{sid} [{who}] {ev.kind} status={ev.status}" + (f" round={ev.round}" if ev.round else "")
        p = store.get(ev.payload_ref) if ev.payload_ref else None
        if ev.kind == "task_start":
            lines.append(head)
        elif ev.kind == "model_call":
            msgs = (p or {}).get("messages", [])
            user = [m["content"] for m in msgs if m.get("role") == "user"]
            ctx = user[0] if user else ""
            key = sha256_text(ctx)
            if ctx and key not in seen_context:
                seen_context.add(key)
                lines.append(f"{head}\n  context received: {_clip(ctx, context_chars)}")
            else:
                lines.append(head + (f" (follow-up turn: {_clip(user[-1], 300)})" if len(user) > 1 else ""))
            lines.append(f"  response: {_clip((p or {}).get('response', ''), payload_chars)}")
        elif ev.kind in ("tool_call", "tool_result", "agent_output", "message_delivered", "memory_read", "memory_write",
                         "action"):
            lines.append(f"{head}: {_clip(p, payload_chars)}" if p is not None else head)
        elif ev.kind in ("validation", "message_dropped"):
            lines.append(f"{head}: {_clip(ev.info, 300)}")
        elif ev.kind == "agent_invocation":
            lines.append(f"{head} consumed={[f'e{events_index(events, m)}' for m in ev.info.get('consumed_message_ids', [])]}")
        elif ev.kind == "task_end":
            lines.append(head)
    return CriticInput(task_id=events[0].task_id, family=family, text="\n".join(lines), event_index=idx,
                       components=versions, outcome=outcome)


def events_index(events: list[TraceEvent], event_id: str) -> int | str:
    for e in events:
        if e.event_id == event_id:
            return e.index
    return "?"


@dataclass
class CriticResult:
    task_id: str
    status: str  # ok | abstain
    votes: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    summary: str = ""
    raw_responses: list[str] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)
    usd: float = 0.0
    attempts: int = 0
    prompt_version: str = PROMPT_VERSION
    model_id: str = ""


def validate_votes(obj: dict, ci: CriticInput) -> tuple[list[dict], list[dict]]:
    ok, bad = [], []
    for v in obj.get("votes", []):
        reasons = []
        comp = v.get("component_id")
        full_ver = ci.components.get(comp)
        if full_ver is None:
            reasons.append(f"unknown component {comp!r}")
        elif not (v.get("version") and (full_ver.startswith(v["version"]) or v["version"] == _short(full_ver))):
            reasons.append("version does not match current component version")
        evs = v.get("event_ids") or []
        resolved = [ci.event_index.get(e, e if e in ci.event_index.values() else None) for e in evs]
        if not evs:
            reasons.append("no event ids cited")
        elif any(r is None for r in resolved):
            reasons.append(f"unknown event ids {[e for e, r in zip(evs, resolved, strict=True) if r is None]}")
        sc = v.get("signed_credit")
        if not isinstance(sc, (int, float)) or not -1.0 <= sc <= 1.0:
            reasons.append("signed_credit out of [-1,1]")
        cf = v.get("confidence")
        if not isinstance(cf, (int, float)) or not 0.0 <= cf <= 1.0:
            reasons.append("confidence out of [0,1]")
        if not str(v.get("evidence", "")).strip():
            reasons.append("empty evidence")
        rec = {**v, "version": full_ver, "event_ids": [r for r in resolved if r]} if not reasons else {**v, "reasons": reasons}
        (bad if reasons else ok).append(rec)
    if obj.get("task_id") not in (ci.task_id, None, ""):
        for v in ok:
            v.setdefault("note", "task_id in response differed; votes kept because evidence ids validated")
    return ok, bad


class Critic:
    def __init__(self, provider: ModelProvider, settings: GenerationSettings | None = None):
        self.provider = provider
        self.settings = settings or GenerationSettings(max_output_tokens=4096, json_schema=VOTE_SCHEMA, effort="medium",
                                                       temperature=None, timeout_s=300)
        if self.settings.json_schema is None:
            self.settings = self.settings.model_copy(update={"json_schema": VOTE_SCHEMA})
        self.system = PROMPT_PATH.read_text()

    def review(self, ci: CriticInput) -> CriticResult:
        res = CriticResult(task_id=ci.task_id, status="abstain", model_id=self.provider.model_id)
        msgs = [{"role": "system", "content": self.system},
                {"role": "user", "content": f"task_id: {ci.task_id}\ntask_family: {ci.family}\n\n{ci.text}"}]
        usage: dict[str, int] = {}
        for attempt in range(2):
            res.attempts = attempt + 1
            r = self.provider.generate(msgs, self.settings.model_copy(update={"extra": {"agent_id": "critic"}}))
            for k, v in r.usage.items():
                usage[k] = usage.get(k, 0) + int(v)
            res.usd += float(r.meta.get("usd", 0.0))
            res.raw_responses.append(r.text)
            try:
                obj = r.parsed if r.parsed is not None else extract_json(r.text)
                jsonschema.validate(obj, VOTE_SCHEMA)
            except (ValueError, jsonschema.ValidationError) as e:
                msg = e.message if isinstance(e, jsonschema.ValidationError) else str(e)
                msgs = msgs + [{"role": "assistant", "content": r.text[:4000]},
                               {"role": "user", "content": f"Invalid response ({msg[:200]}). Reply with only valid JSON."}]
                continue
            res.votes, res.rejected = validate_votes(obj, ci)
            res.summary = obj.get("summary", "")
            res.status = "ok"
            break
        res.usage = usage
        return res


def load_trace(run_dir: Path, task_id: str) -> list[TraceEvent]:
    p = run_dir / "traces" / f"{task_id}.events.jsonl"
    return [TraceEvent(**json.loads(x)) for x in p.read_text().splitlines()]
