# Step 03 — HotpotQA and MARBLE adapters

**Status:** PASS (HotpotQA). MARBLE: **DEFERRED**, explicit blocker recorded (§7)
**Date (UTC):** 2026-12-03
**Owner / run IDs:**
- `E0pilot__static__hotpotqa_five_agent__pilot__s11__1a64841b5e93` (B0)
- `E0pilot__single__hotpotqa_single_agent__pilot__s11__225a4b8d2f5d` (B1)
- `E0dbg__static__…__d552592e7e9b`: 3-task debug run, kept, not used
**Scientific experiment ID:** E0

## 1. Objective and hypothesis
- **Goal:** pinned data and official scorer, label isolation, disjoint hashed splits, and a first
  measurement of headroom for the static network (B0) vs a budget-matched single agent (B1).
- **Gate:** split hashes verified; scorer fixture correct; MARBLE either feasible or an explicit blocker.

## 2. Implementation and environment
- **Data:**
  - Source: HF mirror `hotpotqa/hotpot_qa`, config `distractor`, revision `1908d6afbbead072334abe2965f91bd2709910ab` (official CMU host unreachable from the cluster, D013).
  - Converted to the official JSON layout. Data license CC BY-SA 4.0.
- **Scorer:** official `hotpot_evaluate_v1.py` vendored **verbatim** from hotpotqa/hotpot@3635853 (sha256 `d35fc91a…c02c0`, Apache-2.0) into `benchmark_private/hotpotqa/`. `score.py` computes per-task scores with the official `update_answer`/`update_sp` using the same arithmetic as `eval()`. Aggregates come from the **unmodified** `eval()`, and the runner asserts that the mean of per-task scores equals the official aggregate for every metric.
- **Isolation:**
  - `benchmark_private/evaluator_server.py` runs as a separate `python -I` process with an empty environment (no credentials) and a split allow-list. `src/agentkarma/evaluation/client.py` talks to it over a pipe.
  - The optimizer-side client cannot include `locked` unless `allow_locked=True` (reserved for the final-evaluation CLI), and the server refuses split requests outside its allow-list.
  - Public task records contain only `{question, context[title, sentences]}` and are checked against label-like keys on load.
- **Splits** (`src/agentkarma/benchmarks/hotpotqa/prepare.py`, seed 20261204; manifest `data/manifests/hotpotqa_splits.json`):

  | split | n | source | bridge / comparison | ids sha256 (prefix) |
  |---|---:|---|---|---|
  | pilot | 50 | train, level=hard | 40 / 10 | `e6d5eaa14d8a5` |
  | opt | 200 | train, level=hard | 160 / 40 | `aa04909a3e0d0` |
  | accept | 100 | train, level=hard | 80 / 20 | `80635a1f2ae99` |
  | locked | 300 | official dev (distractor) = **sampled official dev, not test** | 240 / 60 | `cd15176b5799b` |

  - Train pools are restricted to `level=hard` because dev is 100% hard (validation: 5,918 bridge / 1,487 comparison, all hard), while train is mostly easy/medium (D015).
  - Stratified by type in the dev proportions (0.799 / 0.201).
  - Disjoint by ID and by question text (asserted).
- **Networks:**
  - B0 `configs/networks/hotpotqa/five_agent` (step 01).
  - B1 `configs/networks/hotpotqa/single_agent`: one agent with the union of access (question + all 10 paragraphs) and the same per-task worker caps.
- **Runner:** `src/agentkarma/evaluation/runner.py` / `agentkarma run`.
  - Concurrent tasks; resumable via config digest (refuses to mix digests).
  - Saves traces, payloads, `task_results.jsonl` (spec §10 fields), official `predictions.json`, `metrics.csv` with bootstrap CIs, and `run_manifest.json`.
- **Commands:**
  ```bash
  .venv/bin/agentkarma prepare --benchmark hotpotqa
  .venv/bin/agentkarma run --method static --benchmark hotpotqa --split pilot --seed 11 --experiment E0pilot
  .venv/bin/agentkarma run --method single --benchmark hotpotqa --split pilot --seed 11 --experiment E0pilot
  .venv/bin/python scripts/analysis/compare_runs.py <B0 run> <B1 run> --out experiments/steps/03_public_benchmarks/tables --label-a B0_five_agent --label-b B1_single
  ```
- **Worker:** Qwen3-8B @ b968826, T=0.2, top_p 0.8, top_k 20, max 768 output tokens, per-request seed 11, concurrency 8.

## 3. Tests and validation
| Test / command | Expected | Observed | Status | Log path |
|---|---|---|---|---|
| official scorer fixture, per task (hand-computed: normalization, yes/no rule, missing sp) | exact | exact | PASS | `tests/unit/test_hotpotqa_eval.py` |
| unmodified official `eval()` = mean of per-task scores (fixture) | equal | equal | PASS | same |
| official aggregate = mean per-task on both pilot runs (runtime assert) | equal | equal (6 metrics × 2 runs) | PASS | runner |
| locked split refused for optimizer client (client + server side) | PermissionError | raised | PASS | same |
| evaluator process environment has no credentials | none | none | PASS | same |
| no `src/agentkarma` module imports or references `benchmark_private` (except the client launcher, prepare) | none | none | PASS | same |
| splits disjoint (650 unique ids), public records `{question, context}` only, manifest hashes verified on load | yes | yes | PASS | same |
| split preparation deterministic (re-run into scratch) | identical hashes | identical ids/public/gold hashes, 4/4 splits | PASS | `logs/prepare_determinism.log` |
| all pilot traces valid | 100/100 | 100/100 | PASS | `task_results.jsonl` `trace_stats` |
| `pytest -q` / `ruff check .` | pass / clean | 41 passed / **1 lint error** (UP031 in `scripts/analysis/noop_variance_report.py`, an f-string style issue; fixed in the step-04 commit) | PASS / FAIL→fixed | `logs/pytest.log`, `logs/ruff.log` |

## 4. Results (measured only)
Pilot split, n=50, seed 11, official metrics; 95% paired bootstrap CI (10k resamples over tasks). Source: `tables/compare_B0_five_agent_vs_B1_single.{md,csv}`.

| metric | B0 five-agent | B1 single | B1 − B0 [95% paired CI] |
|---|---:|---:|---|
| answer EM | 0.520 | 0.560 | +0.040 [−0.060, +0.140] |
| answer F1 | 0.672 | 0.694 | +0.022 [−0.063, +0.113] |
| supporting-fact EM | 0.160 | 0.220 | +0.060 [−0.060, +0.200] |
| supporting-fact F1 | 0.584 | 0.633 | +0.049 [−0.025, +0.130] |
| joint EM | 0.060 | 0.100 | +0.040 [−0.040, +0.120] |
| **joint F1 (primary)** | **0.419** | **0.448** | +0.029 [−0.044, +0.108] |
| worker input tokens / task | 3,146 | 1,713 | −1,433 |
| worker output tokens / task | 621 | 91 | −530 |
| worker calls / task | 5 | 1 | −4 |
| latency / task (ms, concurrency 8) | 17,641 | 4,333 | −13,308 |

Headroom diagnostics (`tables/pilot_headroom.txt`):
- **B0:** supporting-fact precision 0.800, **recall 0.490**; mean 1.46 cited facts per task; 27/50 tasks cite < 2 facts.
- **B1:** precision 0.823, recall 0.554; mean 1.56 facts per task.
- 0 non-ok tasks and 0 validation failures in either run.

## 5. Resources
| Resource | Planned cap | Actual | Notes |
|---|---:|---:|---|
| Worker tokens | — | B0: 157k in / 31k out; B1: 86k in / 4.6k out | 50 tasks each |
| Critic tokens / USD | 0 | 0 | |
| Task runs | 100 (+3 debug) | 100 (+3 debug) | |
| GPU wall time | — | B0 118 s, B1 28 s | concurrency 8 |
| Data download | — | 359 MB parquet (3 files) on /l | |

## 6. Analysis and paper assets
- **Headroom exists.** B0 joint F1 is 0.419. The dominant loss is supporting-fact *recall*: the network usually cites only one hop. This is a recurring, natural behavior of the current harness, exactly the kind of persistent weakness AgentKarma is meant to find and repair. **It was deliberately left unfixed.** In contrast, the step-01 citation-format bug was a format defect and was fixed before any measurement.
- **Collaboration value is not yet established.** On 50 tasks, B1 is nominally better than B0 on every quality metric, but no difference is significant, and B1 is about 5× cheaper.
  - This must be reported as is. Spec §5.3 already anticipates it ("compare a budget-matched single agent … to show whether collaboration is useful").
  - It sharpens the HotpotQA claim to *repairing an existing multi-agent workflow*, not *multi-agent beats single-agent*. If AgentKarma-repaired B0 does not reach B1, that must be stated.
  - The locked 300-task comparison will settle the size of the gap.
- **Paper assets:** split table (§2), pilot B0/B1 table (`tables/compare_*.md`; pilot only, not a headline result).

## 7. Decisions, blockers and next step
- **Gate verdict:** PASS for HotpotQA (split hashes verified, scorer fixture correct, isolation tests pass).
- **MARBLE: DEFERRED (explicit blocker).**
  - The database scenario (100 tasks × 5 agents, rule-based recall after LLM label extraction, chance ≈ 0.5; audit part B) requires **Docker Compose** with PostgreSQL 17 + Prometheus + exporters. On this node `docker` is a podman shim, and podman fails (`/run/user/2729` missing, no OCI runtime `crun`).
  - Native `postgres`/`psql` are not installed. `singularity-ce 4.1.1` **is** available, so a Singularity port (Postgres + Prometheus as instances) is the only path. The audit estimates 1–2 days of engineering, and the vLLM tool-calling route (`hosted_vllm/`, `tool_choice=required`) is untested.
  - Per spec §4 this is *exploratory* until a reproducible setup exists. HotpotQA + AgentRepairBench remain the minimum. **Decision needed from the user:** invest in the Singularity port, or drop MARBLE to "not run".
- **Decisions:** D013 (HF mirror), D015 (train pools from level=hard). The fact that B1 ≥ B0 on the pilot is recorded as an observation, not acted on.
- **Next:** step 04, AgentRepairBench (inventory domain pilot); no Claude needed.

## 8. Artifact index
- `manifest.json`
- `tables/compare_B0_five_agent_vs_B1_single.{md,csv}`, `tables/pilot_headroom.txt`
- `logs/pilot_baselines.log`, `logs/prepare_determinism.log`
- Raw runs: `../../../artifacts/runs/E0pilot__static__…1a64841b5e93/`, `../../../artifacts/runs/E0pilot__single__…225a4b8d2f5d/` (traces, payloads, task_results.jsonl, predictions.json, metrics.csv, run_manifest.json)
- Split manifest: `../../../data/manifests/hotpotqa_splits.json`
- Code: `src/agentkarma/benchmarks/{base.py,hotpotqa/}`, `src/agentkarma/evaluation/{client,runner,statistics}.py`, `benchmark_private/{evaluator_server.py,hotpotqa/}`
