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
| `agentkarma prepare --benchmark hotpotqa\|repairbench` | implemented (steps 03–04): hashed public/private splits; RepairBench built by a private out-of-process generator |
| `agentkarma run --method static\|single --benchmark hotpotqa\|repairbench --split <non-locked> --seed 11 [--variant v…]` | implemented (steps 03–04); refuses `locked` |
| `agentkarma diagnose --run-id RUN [--dry-run]` | implemented (step 05): offline critic over saved dev traces → ledger; cost estimate in dry run |
| `agentkarma ledger --ledger DB --workspace WS --family F` | implemented (step 05): components sorted by repair priority |
| `agentkarma optimize --method agentkarma\|lowest_karma\|random\|trace_only\|raw_history --benchmark repairbench --variant v… [--dry-run]` | implemented (step 07) |
| `agentkarma matrix --config configs/experiments/pilot.yaml --dry-run` | implemented (step 07): worst-case runs/calls/USD |
| `agentkarma freeze --opt-run RUN` / `agentkarma evaluate --checkpoint ID --split … --no-critic` | implemented (step 07): Claude-free frozen deployment in the sandbox |
| `report` | planned (step 15) |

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

## Benchmarks and label isolation

* **HotpotQA distractor**: HF mirror `hotpotqa/hotpot_qa@1908d6a` → official JSON; official
  `hotpot_evaluate_v1.py` vendored verbatim. Splits pilot 50 / opt 200 / accept 100 (train, hard) and
  locked 300 (sampled official dev): `data/manifests/hotpotqa_splits.json`.
* Labels live only in `benchmark_private/` (gitignored data) and are read by a separate evaluator
  process (`python -I`, no credentials, split allow-list). Optimization code can never score `locked`.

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
| 02 trace + replay | PASS | exact recorded replay (20/20), matched no-op + pair probes; no-op variance by snapshot point ([report](experiments/steps/02_trace_replay/REPORT.md)) |
| 03 public benchmarks | PASS (HotpotQA) / MARBLE deferred | official scorer, isolated evaluator, hashed splits; pilot B0 joint F1 0.419 vs B1 0.448 (n=50, n.s.) ([report](experiments/steps/03_public_benchmarks/REPORT.md)) |
| 04 AgentRepairBench (inventory pilot) | PASS | 5 opaque variants × 30 worlds; healthy 0.83 vs planted faults 0.00–0.42 on dev ([report](experiments/steps/04_controlled_benchmark/REPORT.md), [card](docs/benchmark_card.md)) |
| 05 critic + ledger | PASS | 36/36 valid critic responses, 0/218 votes rejected; edge fault Hit@1 3/3; no blame on healthy; latent faults invisible to single-trace critique ([report](experiments/steps/05_critic_ledger/REPORT.md)) |
| 06 probes + sandbox | PASS | namespace sandbox (adversarial test), typed patch guard, rollback; real matched probes: feasible edge/context repairs Δ=+0.5, a "neutral" edit Δ=−0.25 ([report](experiments/steps/06_probe_patch/REPORT.md)) |
| 07 optimizer | PASS | real loop recovered a planted edge fault with the reference-equal 1-line patch (panel 0.00→0.83), frozen Claude-free deployment ([report](experiments/steps/07_optimizer/REPORT.md)) |
| 04b AgentRepairBench v2 | PASS | 3 domains (inventory, scheduling, records) × 14 variants (healthy, 2 shams, 6 faults, 2 interacting pairs, multi-repair, 2 held-out); difficulty frozen by Qwen3-8B vs Claude Sonnet 5.5 calibration ([report](experiments/steps/04b_benchmark_complete/REPORT.md), [card](docs/benchmark_card.md)) |
| 08 pilot | IN PROGRESS | pilot on v1.1: AgentKarma 0.54 vs raw-history 0.73 (locked, n=12); selection bias fixed (D025); main-study caps await approval ([report](experiments/steps/08_pilot_protocol/REPORT.md)) |
| 09–15 | NOT RUN | require approval of main-study caps |
