"""Agent execution: build context via the harness, call the shared worker, handle tool steps,
validate output (one charged retry), and buffer observable trace events."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

import jsonschema

from agentkarma.providers.base import GenerationSettings, ModelProvider, settings_hash
from agentkarma.runtime.budget import WorkerBudget, WorkerBudgetExhausted
from agentkarma.runtime.memory import TaskMemory
from agentkarma.runtime.registry import HarnessExecutor, Workspace
from agentkarma.runtime.schemas import AgentOutput, AgentSpec, MessageEnvelope, TaskContext
from agentkarma.runtime.tools import ToolError, ToolRegistry
from agentkarma.runtime.trace import PayloadStore, PendingEvent
from agentkarma.utils import sha256_obj

MAX_SCHEMA_RETRIES = 1


@dataclass
class RunContext:
    """Everything an agent needs at run time. Shared across agents within one task."""

    run_id: str
    workspace: Workspace
    harness: HarnessExecutor
    provider: ModelProvider
    tools: ToolRegistry
    budget: WorkerBudget
    memory: TaskMemory
    store: PayloadStore
    component_versions: dict[str, str]
    network_version: str
    base_settings: GenerationSettings = field(default_factory=GenerationSettings)
    tool_state: dict[str, Any] = field(default_factory=dict)  # benchmark world state for tools
    overrides: dict[str, Any] = field(default_factory=dict)  # replay/probe output overrides (step 02)


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str) -> Any:
    """Parse a JSON object from model text: whole text, fenced block, or first balanced {...}."""
    t = text.strip()
    t = re.sub(r"<think>.*?</think>", "", t, flags=re.S).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    m = _FENCE.search(t)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    start = t.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(t)):
            c = t[i]
            if in_str:
                esc = (c == "\\") and not esc
                if c == '"' and not esc:
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(t[start:i + 1])
                    except json.JSONDecodeError:
                        break
        start = t.find("{", start + 1)
    raise ValueError("no JSON object found in model output")


def action_schema(output_schema: dict, tools: list) -> dict:
    """Schema for agents with tools: one tool-call branch per tool (with that tool's own argument
    schema), or a final output."""
    branches = [
        {"type": "object", "properties": {"action": {"const": "tool"}, "tool": {"const": t.name},
                                          "args": t.args_schema},
         "required": ["action", "tool", "args"], "additionalProperties": False}
        for t in tools
    ]
    branches.append({"type": "object", "properties": {"action": {"const": "final"}, "output": output_schema},
                     "required": ["action", "output"], "additionalProperties": False})
    return {"anyOf": branches}


class Agent:
    def __init__(self, spec: AgentSpec):
        self.spec = spec
        self.component_id = f"agent:{spec.id}"

    async def execute(self, inbox: list[MessageEnvelope], task: TaskContext, rt: RunContext,
                      round_: int = 0) -> tuple[AgentOutput, list[PendingEvent]]:
        s = self.spec
        cver = rt.component_versions.get(self.component_id)
        pend: list[PendingEvent] = []
        n = 0

        def add(kind: str, parents: list[str], **kw: Any) -> PendingEvent:
            nonlocal n
            pe = PendingEvent(f"{s.id}#r{round_}#{n}", kind=kind, parents=parents, agent_id=s.id,
                              component_id=kw.pop("component_id", self.component_id),
                              component_version=kw.pop("component_version", cver), round=round_, **kw)
            n += 1
            pend.append(pe)
            return pe

        inbox_ids = [m.message_id for m in inbox]
        inbox_payloads = [{"sender": m.sender, "edge": m.edge_id, "round": m.round, "payload": m.payload}
                          for m in inbox]
        inv = add("agent_invocation", inbox_ids, input_hash=sha256_obj(inbox_payloads),
                  info={"n_inputs": len(inbox), "consumed_message_ids": inbox_ids})

        # ---- memory reads ------------------------------------------------------------
        mem_view: dict[str, Any] = {}
        last = inv
        for key in s.memory.get("read", []):
            val = rt.memory.read(key)
            mem_view[key] = val
            last = add("memory_read", [inv.local_id], payload={"key": key, "value": val},
                       status="ok" if val is not None else "missing", info={"key": key})

        # ---- context construction (editable harness) ---------------------------------
        permitted = rt.tools.allowed(s.id, s.role, s.allowed_tools)
        tool_specs = [t.spec_for_prompt() for t in permitted]
        prompt_text = rt.workspace.prompt(s.prompt_file)
        skills = {sk: rt.workspace.prompt(sk) for sk in s.skills}
        try:
            messages = rt.harness.call(s.context_builder, prompt_text, skills, task.public, inbox_payloads,
                                       mem_view, tool_specs, s.context_policy)
            if not (isinstance(messages, list) and all(isinstance(m, dict) and "role" in m and "content" in m
                                                       for m in messages)):
                raise TypeError("context builder must return a list of {role, content} messages")
        except Exception as e:  # noqa: BLE001 - harness errors are observable agent errors
            out_ev = add("agent_output", [last.local_id], status="error",
                         info={"error": f"context_builder: {type(e).__name__}: {e}"})
            return AgentOutput(agent_id=s.id, status="error", error=f"context_builder: {e}",
                               output_event_id=out_ev.local_id), pend

        schema = action_schema(s.output_schema, permitted) if permitted else s.output_schema
        settings = rt.base_settings.model_copy(update={
            "max_output_tokens": s.max_output_tokens or rt.base_settings.max_output_tokens,
            "json_schema": schema if s.guided_json else None,
            "extra": {**rt.base_settings.extra, "agent_id": s.id, "round": round_},
        })

        calls = tool_calls = retries = 0
        usage = {"input_tokens": 0, "output_tokens": 0}
        conv = list(messages)
        parent = last.local_id
        status, payload, err = "error", None, None

        override = rt.overrides.get((s.id, round_))
        s_hash = settings_hash(settings)
        while True:
            if calls >= s.call_cap:
                status, err = "budget_exhausted", f"agent call cap {s.call_cap} reached"
                break
            t0 = time.perf_counter()
            if override is not None:
                # replay/probe replacement output: no model call, flagged in the trace
                text = json.dumps({"action": "final", "output": override} if permitted else override)
                resp_usage, finish, model_id, rh = {}, "override", "override", "override"
                replayed = False
            else:
                try:
                    rt.budget.reserve_call()
                except WorkerBudgetExhausted as e:
                    status, err = "budget_exhausted", str(e)
                    break
                resp = await rt.provider.agenerate(conv, settings)
                text, resp_usage, finish, model_id, rh = (resp.text, resp.usage, resp.finish_reason,
                                                          resp.model_id, resp.request_hash)
                replayed = bool(resp.meta.get("replayed"))
                rt.budget.charge(resp_usage.get("input_tokens", 0), resp_usage.get("output_tokens", 0))
                for k in usage:
                    usage[k] += resp_usage.get(k, 0)
            calls += 1
            mc = add("model_call", [parent], payload={"messages": conv, "response": text},
                     input_hash=sha256_obj(conv), usage=resp_usage,
                     elapsed_ms=(time.perf_counter() - t0) * 1000,
                     status="override" if override is not None else "ok",
                     info={"finish_reason": finish, "model_id": model_id, "request_hash": rh,
                           "settings_hash": s_hash, **({"replayed": True} if replayed else {})})
            parent = mc.local_id
            try:
                obj = extract_json(text)
                jsonschema.validate(obj, schema)
            except (ValueError, jsonschema.ValidationError) as e:
                msg = e.message if isinstance(e, jsonschema.ValidationError) else str(e)
                v = add("validation", [parent], status="fail", info={"stage": "schema", "error": msg[:300]})
                parent = v.local_id
                if retries < MAX_SCHEMA_RETRIES and override is None:
                    retries += 1
                    conv = conv + [{"role": "assistant", "content": text},
                                   {"role": "user", "content": "Your reply was not valid JSON for the required "
                                    f"schema ({msg[:200]}). Reply again with only the corrected JSON object."}]
                    continue
                status, err = "schema_error", msg[:300]
                break
            if permitted and obj.get("action") == "tool":
                tool_calls += 1
                tc = add("tool_call", [parent], payload={"tool": obj["tool"], "args": obj["args"]},
                         component_id=f"tool:{obj['tool']}", component_version=None, info={"tool": obj["tool"]})
                adapter = s.context_policy.get("tool_adapters", {}).get(obj["tool"])
                raw = None
                try:
                    raw = rt.tools.call(obj["tool"], obj["args"], rt.tool_state, permitted)
                    result = rt.harness.call(adapter, raw) if adapter else raw
                    tstatus, terr = "ok", None
                except ToolError as e:
                    result, tstatus, terr = {"error": str(e)}, "error", str(e)
                except Exception as e:  # noqa: BLE001 - adapter (harness) failure is observable, not fatal
                    result, tstatus, terr = {"error": f"adapter {adapter}: {type(e).__name__}: {e}"}, "error", str(e)
                # observability: when an adapter transforms the tool output, log both what the tool returned and
                # what the agent actually received (the adapter belongs to the agent's harness)
                payload = {"raw": raw, "adapted": result, "adapter": adapter} if adapter and raw is not None else result
                tr = add("tool_result", [tc.local_id], payload=payload, status=tstatus,
                         component_id=f"tool:{obj['tool']}", component_version=None,
                         info={"tool": obj["tool"], "error": terr, "adapter": adapter})
                parent = tr.local_id
                conv = conv + [{"role": "assistant", "content": text},
                               {"role": "user", "content": "TOOL_RESULT " + json.dumps(result)}]
                continue
            payload = obj["output"] if permitted else obj
            if s.output_validator:
                try:
                    problem = rt.harness.call(s.output_validator, payload, task.public, inbox_payloads)
                except Exception as e:  # noqa: BLE001
                    problem = f"validator error: {type(e).__name__}: {e}"
                if problem:
                    v = add("validation", [parent], status="fail", info={"stage": "semantic", "error": str(problem)[:300]})
                    parent = v.local_id
                    if retries < MAX_SCHEMA_RETRIES and override is None:
                        retries += 1
                        conv = conv + [{"role": "assistant", "content": text},
                                       {"role": "user", "content": f"Your output failed a check: {problem}. "
                                        "Reply again with only the corrected JSON object."}]
                        continue
                    status, err = "schema_error", str(problem)[:300]
                    break
            if payload.get("abstain") is True:
                status = "abstain"
            else:
                status = "ok"
            break

        out_ev = add("agent_output", [parent], payload=payload, status=status, usage=usage,
                     info={"error": err, "model_calls": calls, "tool_calls": tool_calls, "retries": retries})
        # ---- memory writes -------------------------------------------------------------
        if status == "ok":
            for key, fn in s.memory.get("write", {}).items():
                val = rt.harness.call(fn, payload)
                rt.memory.write(key, val)
                add("memory_write", [out_ev.local_id], payload={"key": key, "value": val}, info={"key": key})
        return AgentOutput(agent_id=s.id, status=status, payload=payload, error=err, model_calls=calls,
                           tool_calls=tool_calls, usage=usage, output_event_id=out_ev.local_id), pend
