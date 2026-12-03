# AgentKarma

**Reputation-guided programming of multi-agent LLM systems** (research code, ICML-track project).

A team of LLM agents (all served by one frozen **Qwen3-8B**) solves tasks. Offline, a frontier
model (**Claude**) watches the full message/tool flow, assigns signed credit to agents *and* the
edges between them, tests its diagnoses with matched counterfactual replays, accumulates a
versioned **reputation ledger**, and uses it to decide **which component to repair next** under a
fixed budget. Repairs are typed, sandboxed edits to prompts, skills, context/memory policies, tool
adapters or message contracts. **No model weights are changed**, and **Claude is absent when the
repaired network is deployed.**

> Status: under construction. See [`experiments/EXPERIMENT_INDEX.md`](experiments/EXPERIMENT_INDEX.md)
> for what has actually been run. Nothing in this README is a result unless it links a run.

## Specification

| Document | Purpose |
|---|---|
| [`docs/spec/01_Research_Manuscript.md`](docs/spec/01_Research_Manuscript.md) | Paper draft, algorithm, hypotheses, metrics |
| [`docs/spec/02_Implementation_and_Experiments.md`](docs/spec/02_Implementation_and_Experiments.md) | Architecture, contracts, budgets, step order |
| [`experiments/`](experiments/) | Per-step README (instructions) and REPORT (measured evidence) |
| [`docs/decisions.md`](docs/decisions.md) | Engineering/research decisions log |
| [`docs/related_work.md`](docs/related_work.md) | Closest-work audit and novelty risk |

## Install

Tested on Ubuntu 24.04, 1× RTX 5000 Ada (32 GB), CUDA driver 570, Python 3.10.

```bash
# base env with vLLM 0.13 / torch 2.9 already exists as ~/.conda/envs/vllm310
export PYTHONNOUSERSITE=1          # avoid leaking ~/.local site-packages into the venv
~/.conda/envs/vllm310/bin/python -m venv --system-site-packages .venv
.venv/bin/pip install -e '.[dev,data]'      # exact versions: requirements.lock
cp .env.example .env && chmod 600 .env      # add ANTHROPIC_API_KEY; never commit .env
```

## Safety and budget controls

* Live Claude calls are refused unless `ALLOW_REAL_CLAUDE=1` **and** a positive per-run
  `OPT_MAX_USD` is set. Every call reserves a worst-case cost first and is checked against the
  run cap, a stage cap and a global cap ([`configs/budget.yaml`](configs/budget.yaml), currently
  $100 hard maximum). Actual usage is priced from the dated
  [`configs/pricing.yaml`](configs/pricing.yaml) and appended to `artifacts/cost_ledger.jsonl`.
* `agentkarma budget --stage s00_07_smoke` prints spend vs caps.
* Keys are never logged; `doctor` records only `present/absent`.

## CLI

| Command | Status |
|---|---|
| `agentkarma doctor --out experiments/steps/00_environment/manifest.json` | implemented (step 00) |
| `agentkarma budget --stage <stage>` | implemented (step 00) |
| `agentkarma smoke --out experiments/steps/01_runtime/smoke` | implemented (step 01): live worker latency/throughput/JSON validity + 5-agent toy run |
| `prepare, run, diagnose, optimize, freeze, matrix, evaluate, report` | planned (steps 03–15) |

## Serve the frozen worker

```bash
scripts/serve_qwen.sh &   # Qwen/Qwen3-8B @ b968826, vLLM 0.13.0, bf16, 8192 ctx, thinking disabled per request
curl -s http://127.0.0.1:8000/v1/models   # ready check
```

All agents share this single server. Measured on 1× RTX 5000 Ada: 33 tok/s single stream,
239 tok/s at 8 concurrent requests, KV cache 73k tokens (step 01 report).

## Runtime in one paragraph

A *network workspace* (`configs/networks/<benchmark>/<name>/`) holds `network.yaml` (agents, typed
edges, entry/terminal, bounded feedback, worker budget), `prompts/*.md` and `harness.py` (pure
functions: context builders, edge contracts, routing conditions, tool adapters, validators). These
files are the **editable surface** AgentKarma may patch. Every agent invocation, model call, tool
call, delivered or dropped message, memory access and validation is a trace event with
content-hashed component versions.

## Tests

```bash
.venv/bin/pytest -q          # unit tests, no network/GPU/API
.venv/bin/ruff check .
```

## Steps

Progress is tracked in [`experiments/EXPERIMENT_INDEX.md`](experiments/EXPERIMENT_INDEX.md).
Each step has a git tag `stepNN-pass` once its acceptance gate is met.

| Step | Status | What it established |
|---|---|---|
| 00 environment + literature | PASS | 1× RTX 5000 Ada; budget guard; Claude models pinned; 15-item audit → revised hypothesis H1′ ([report](experiments/steps/00_environment/REPORT.md)) |
| 01 runtime | PASS | typed runtime + 26 tests; live Qwen smoke; 5-agent toy run ([report](experiments/steps/01_runtime/REPORT.md)) |
| 02–15 | NOT RUN | |
