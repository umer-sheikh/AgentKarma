# Step 01 — Frozen worker and multi-agent runtime

**Status:** PASS
**Date (UTC):** 2026-12-03 (smoke run 20:21 UTC)
**Owner / run IDs:** `s01_smoke_20261203T202150`; `s01_network_smoke` (before and after the verifier-format fix)
**Scientific experiment ID:** E0

## 1. Objective and hypothesis
- **Goal:** a typed multi-agent runtime (5-node branch/join graph, bounded retries/rounds) whose agents
  all share one frozen Qwen3-8B server, plus a deterministic mock worker for tests.
- **Gate:** all runtime tests pass; an actual Qwen response is parsed; one server is shared by all workers.
- Depends on step 00. No preregistered protocol yet.

## 2. Implementation and environment
- **Runtime (`src/agentkarma/runtime/`):**
  - `schemas.py`: Pydantic `MessageEnvelope`, `AgentSpec`, `EdgeSpec`, `AgentOutput`, `TaskContext`, `TraceEvent`.
  - `registry.py`: *network workspace* = `network.yaml` + `prompts/*.md` + `harness.py`. Includes DAG validation (back-edges must be `feedback: true`, ≤3 rounds) and content-hashed **component versions** per agent (spec + prompt + context builder + adapters + validator + skills) and per edge (spec + contract + condition).
    - Harness code is reached only through `HarnessExecutor.call(name, *json_args)`. `InProcessHarness` is for trusted reference code. Patched code will use the sandboxed executor (step 06, D006).
  - `agent.py`, per agent invocation:
    1. context is built by the editable harness;
    2. guided JSON output;
    3. tool steps through a typed, role-scoped `ToolRegistry`, with optional tool-result adapters;
    4. **one charged retry** on schema or semantic-validator failure;
    5. memory read/write events;
    6. explicit statuses `ok | abstain | error | schema_error | budget_exhausted`.
  - `scheduler.py`:
    - Level-parallel execution with **deterministic commit order** (D010).
    - Each edge applies its contract adapter, logs (does not repair) missing required fields (D011), evaluates its routing condition (dropped messages logged), and suppresses duplicate deliveries.
    - Non-ok outputs travel downstream as explicit error envelopes.
    - Bounded feedback rounds re-run the recipient and its descendants.
  - `trace.py`: JSONL `TraceEvent`s plus a content-addressed, redacted payload store.
  - Also `tools.py`, `budget.py` (per-task worker caps), `memory.py`, `session.py`.
- **Providers:**
  - `providers/vllm.py`: OpenAI-compatible client; `chat_template_kwargs.enable_thinking=false`, `response_format` json_schema, top_k via `extra_body`.
  - `providers/mock.py`: scripted, deterministic; used only by tests.
- **HotpotQA network** (`configs/networks/hotpotqa/five_agent/`): planner → {retriever_a (paragraphs 0–4), retriever_b (paragraphs 5–9)} → reasoner → verifier_finalizer. An optional verifier→reasoner feedback edge is disabled (`max_feedback_rounds: 0`) per spec. Access per role is documented in `network.yaml`. No agent sees labels.
- **Smoke harness:** `src/agentkarma/smoke.py`, CLI `agentkarma smoke`; server script `scripts/serve_qwen.sh`.
- **Commands:**
  ```bash
  scripts/serve_qwen.sh &        # vLLM 0.13.0, models/Qwen3-8B @ b968826, bf16, 8192 ctx, util 0.85, --generation-config vllm
  .venv/bin/agentkarma smoke --out experiments/steps/01_runtime/smoke
  .venv/bin/python -c "from agentkarma.smoke import run_network_smoke; ..."   # re-run after fix -> smoke_after_fix/
  .venv/bin/pytest -q && .venv/bin/ruff check .
  ```
- **Commits:** `3654f8b` (runtime), then this step's commit (smoke + fix + report), tag `step01-pass`.
- **Serving** (from `logs/vllm_server_startup.log`): weights 15.27 GiB, load 86 s; KV cache 10.04 GiB = **73,120 tokens** (8.93× concurrency at 8,192 tokens/request).
- **Sampling:** T=0.2, top_p=0.8, top_k=20 (D012). Server seed 0; per-request seed not set (stochastic).
- **Data:** synthetic fixtures only: `tests/fixtures/toy_network` (runtime tests) and `tests/fixtures/hotpot_toy.json` (3 hand-written HotpotQA-format questions, `_synthetic: true`). Neither is benchmark evidence.

## 3. Tests and validation
| Test / command | Expected | Observed | Status | Log path |
|---|---|---|---|---|
| `pytest -q` (runtime, guard, doctor) | pass | 26 passed | PASS | `logs/pytest.log` |
| fan-out / fan-in: join consumes exactly the 2 delivered messages | yes | yes | PASS | `test_runtime.py::test_fan_out_fan_in_and_final` |
| trace deterministic under concurrent siblings | equal prefix hash | equal | PASS | `test_trace_is_deterministic` |
| failed tool → error `tool_result`, agent continues | yes | yes | PASS | `test_tool_call_adapter_and_failed_tool` |
| unpermitted tool rejected | error | error | PASS | `test_tool_not_permitted` |
| invalid JSON → 1 charged retry | 2 calls charged | 6 calls total (5+1) | PASS | `test_invalid_json_retry_charged_once` |
| repeated schema failure → explicit error envelope downstream | yes | yes | PASS | `test_schema_failure_propagates_as_error_envelope` |
| absent context (routing false) → logged drop, join runs on 1 input, skipped agent abstains | yes | yes | PASS | `test_absent_context_condition_false` |
| contract violation logged, not fixed | missing `unit` logged | yes | PASS | `test_contract_violation_logged_not_fixed` |
| bounded cycle (2 rounds, always revise) terminates; only descendants re-run | yes | rounds=2; a,b ran once | PASS | `test_bounded_cycle_terminates` |
| duplicate delivery dropped | yes | yes | PASS | `test_duplicate_delivery_dropped` |
| worker call cap → `budget_exhausted`, clean stop | yes | yes | PASS | `test_worker_budget_exhaustion_stops_cleanly` |
| editing one adapter changes only that component's version | `{agent:a}` | `{agent:a}` | PASS | `test_component_versions_change_only_for_edited_component` |
| real Qwen JSON parsed, 0 failures across 84 smoke requests | yes | yes | PASS | `smoke/smoke_requests.jsonl` |
| one shared server for all 5 agents | yes | single endpoint `qwen3-8b` used by every agent | PASS | `smoke/traces/*.events.jsonl` |

## 4. Results (measured only)
Worker smoke (`smoke/metrics.csv`, run `s01_smoke_20261203T202150`). Request = city-facts JSON
prompt, ≤128 tokens (single/unguided) or ≤256 tokens (concurrency), 16 requests per concurrency level.

| Metric | Value | Unit | Numerator / denominator | CI | Raw data |
|---|---:|---|---|---|---|
| Single-request latency p50 (sequential, guided) | 911 | ms | 10 requests | N/A | `smoke/smoke_requests.jsonl` |
| Single-request latency max | 972 | ms | 10 | N/A | same |
| Time to first token (median, streaming) | 36.7 | ms | 5 | N/A | `smoke/metrics.csv` |
| Output throughput, concurrency 1 | 32.9 | tok/s | — | N/A | same |
| Output throughput, concurrency 2 | 58.9 | tok/s | — | N/A | same |
| Output throughput, concurrency 4 | 122.4 | tok/s | — | N/A | same |
| Output throughput, concurrency 8 | 239.1 | tok/s | — | N/A | same |
| Latency p50 at concurrency 8 | 967 | ms | 16 | N/A | same |
| Request failure rate (all levels) | 0 | fraction | 0/64 | N/A | same |
| Invalid JSON, guided decoding | 0 | fraction | 0/10 | N/A | same |
| Invalid JSON, prompt-only | 0 | fraction | 0/10 | N/A | same |
| `<think>` tags with thinking disabled | 0 | fraction | 0/20 | N/A | same |
| Peak GPU memory (server + load) | 28,651 | MiB | — | N/A | same |

**Five-agent network on 3 synthetic toy questions** (`smoke*/network_smoke.jsonl`, traces in `smoke*/traces/`):

| Run | Tasks ok | Answers correct (by hand) | Worker calls/task | Input tok/task | Output tok/task | Wall s/task | Events/task |
|---|---|---|---|---|---|---|---|
| before fix | 3/3 | 3/3 | 5 | 1,423–1,508 | 375–469 | 9.4–11.6 | 23 |
| after fix | 3/3 | 3/3 | 5 | see jsonl | see jsonl | 8.7–11.4 | 23 |

**Observed natural interface failure (kept as evidence, `smoke/network_smoke.jsonl`):**
- The verifier's context showed citations as `(Lina Marsh, 1): …`, and Qwen copied `"Lina Marsh, 1"` back as the supporting-fact *title* in all 3 tasks. This would silently zero HotpotQA supporting-fact scores.
- This is an engineering bug in the reference harness, found before any baseline was measured. It was fixed by rendering `title="…" sent_id=N` (`harness.py::build_verifier`). After the fix the titles are exact (`smoke_after_fix/`).
- It is a concrete example of the context-construction/interface faults AgentKarma targets, and is noted as a candidate paper anecdote. The fix was made by the engineer, not by the method.
- Also observed: on 2 of 3 toy tasks the final answer cites only 1 of the 2 needed supporting sentences. This is left unchanged as natural headroom.

## 5. Resources
| Resource | Planned cap | Actual | Notes |
|---|---:|---:|---|
| Worker input/output tokens | — | smoke: see `smoke_requests.jsonl`; network ≈ 4.4k in / 1.2k out per 3-task run | |
| Critic tokens | 0 | 0 | no Claude in this step |
| Task runs / probes / patches | — | 6 synthetic network runs / 0 / 0 | |
| API estimated USD | 0 | 0 | |
| GPU hours / wall time | — | ≈0.1 GPU-h (server load 2.7 min + smoke ≈3 min) | single RTX 5000 Ada |

## 6. Analysis and paper assets
- One RTX 5000 Ada serves Qwen3-8B BF16 with a 73k-token KV cache. Throughput scales roughly
  linearly up to 8 concurrent requests (32.9 → 239.1 tok/s) with flat per-request latency.
- **Planning implication:** run independent tasks concurrently (≥8 in flight). A 5-call task costs about 10 s
  sequentially, so roughly 8 tasks per 10 s, about 2,900 tasks/hour as an upper bound before replays.
  This is not a prediction; to be re-measured on real HotpotQA contexts (≈10 paragraphs, longer prompts) in step 03.
- JSON validity was 100% even without guided decoding, on a simple schema. The more complex agent schemas
  are measured again in step 03.
- **Paper asset:** the verifier citation-format failure (before/after traces) is a real instance of an interface fault.

## 7. Decisions, blockers and next step
- **Gate verdict:** PASS. All runtime tests pass, a real Qwen response was parsed, and one server was shared by all 5 agents.
- **Decisions:** D002, D010, D011, D012 (`docs/decisions.md`). The verifier format fix is recorded here.
- **Known issues / cannot claim:**
  - Toy questions are synthetic and say nothing about benchmark accuracy.
  - Per-request seeds are not set, so outputs are stochastic. Repeatability is quantified in step 02.
  - Memory writes from concurrent agents to the *same* key are order-dependent. No current network does this.
- **Next:** step 02 (trace validators/export, snapshots, replay, no-op variance); no approval needed (GPU only).

## 8. Artifact index
- `manifest.json`: run IDs, git, config hashes, worker/serving settings
- `smoke/metrics.csv`, `smoke/smoke_requests.jsonl`: raw per-request records
- `smoke/network_smoke.jsonl`, `smoke/traces/`: 5-agent runs before fix (events + payloads)
- `smoke_after_fix/network_smoke.jsonl`, `smoke_after_fix/traces/`: after fix
- `logs/smoke.log`, `logs/network_smoke_after_fix.log`, `logs/vllm_server_startup.log`, `logs/pytest.log`
