# Step 05 — Claude critic and persistent karma ledger

**Status:** PASS
**Date (UTC):** 2026-12-03
**Owner / run IDs:**
- Critic tags: `measure2`, `s05check` (Opus, 20 traces), `s05second` (Sonnet audit, 8), `s05rawtool` (retest on identical traces, 3), `s05rawtool2` (new traces with raw tool logging, 3)
- Ledger `artifacts/ledgers/step05_check.sqlite`
**Scientific experiment ID:** E0 / E1 (first critic-only localization measurement)

## 1. Objective and hypothesis
- **Goal:** structured evidence-linked votes from an offline Claude critic, a role-aware rubric, separate
  provisional and validated channels, and a version-aware ledger with decay, aggregation, uncertainty and
  version reset.
- **Gate:** schema and ledger unit tests pass; unsupported votes rejected; no verbosity inflation.

## 2. Implementation and environment
- **Rubric and prompt:**
  - `src/agentkarma/credit/rubric.py`: 10 failure categories, 6 failure roles (originator, propagator, corrector, interface, faithful, unknown), anchors −1 … +1, strict JSON vote schema.
  - `credit/prompts/critic_system.md`: prompt version `critic-v1:<hash>`. Trace text is treated as data. Propagators are not penalized; unknown ≠ 0; probes must be feasible and must not use the answer.
- **`credit/critic.py`:**
  - The critic sees: component list (id, version, role, tools, validator, prompt excerpt; edges with contract, required fields, condition), public task, dev evaluator **scores only**, and the observable trace (consumed context per model call, responses, tool calls/results, outputs, deliveries, drops, validations).
  - Each vote is validated: known component at its current version, existing event IDs, credit in [−1, 1], confidence in [0, 1], non-empty evidence. Invalid votes are rejected individually; an unparsable response is retried once, then the critic abstains.
- **`credit/ledger.py` (SQLite WAL):**
  - Tables `events, votes, probes, patch_attempts, component_versions, observations, exposure, ledger_snapshots, cost_events, meta`.
  - Channels `local_credit_provisional | local_credit_validated | repair_uplift | patch_uplift` are kept separate; exposure is per independent task.
  - One observation per (key, channel, task); key = (component, version, epoch, family, category).
  - Lazy γ decay (γ² on W2), μ = S/(W+κ), ESS = W²/W2, uncertainty √((var + prior_var)/(ESS + κ)). Defaults γ=0.95, κ=2, prior_var=0.25.
  - Epoch reset for incident interfaces; deterministic rebuild from observations; oracle probes excluded.
- **`programming/selection.py`:** priority P(a) = F·max(0, μ+βσ)·(1+ηL)/max(ĉ, c_min) with a logged μ source (patch > probe > common prior μ0=0.05). Defaults β=1, η=0.5.
- **`credit/diagnose.py` + CLI:**
  - `agentkarma diagnose --run-id … [--dry-run]` prints token and worst-case USD estimates; real runs need `ALLOW_REAL_CLAUDE=1` and `OPT_MAX_USD`.
  - `agentkarma ledger --ledger … --workspace … --family …` shows the priority view.
  - Critic feedback is restricted to score keys (D020). For RepairBench, `cost_gap` is excluded because it would reveal the optimal cost.
- **Changes caused by this step's findings (affect future runs; logged in the index protocol table):**
  1. `tool_result` events now record **raw tool output and adapter output** (previously only the adapted output, which made tool-adapter faults unobservable to *any* trace-based method).
  2. The run identity digest includes a **code digest** of runtime/providers/benchmarks. An earlier "rerun" silently resumed a run with old traces; see §4.4.
  3. Benchmark v1.1: `inspect_constraints` states the billing rule (contract price). Without it, whether the list-price mapping is wrong could not be judged from available information.
  4. The in-process harness loader no longer writes `__pycache__` into workspaces.
- **Models:** critic `claude-opus-5-5` (effort medium, max 4096 output tokens); blinded second critic `claude-sonnet-5-5` (effort medium). Pricing: `configs/pricing.yaml` (2026-12-04).
- **Inputs:**
  - RepairBench: iteration-5 dev runs (step 04), worlds w000–w002 × 5 variants = 15 traces (paired worlds).
  - HotpotQA: 5 pilot traces from `E0pilot__static__…1a64841b5e93` (random sample, seed 5).
  - Plus 2 measurement traces and 3 + 3 traces for the raw-tool investigation.
- **Budget:** stage `s00_07_smoke` cap raised 3 → 5 USD (reserve 3 → 1; planned total unchanged at $50; D021).

## 3. Tests and validation
| Test / command | Expected | Observed | Status | Log path |
|---|---|---|---|---|
| ledger: signed credit + κ shrinkage | S/(W+κ) | exact | PASS | `tests/unit/test_ledger.py` |
| unknown vote ≠ 0 (coverage only); explicit 0 is an observation | yes | yes | PASS | same |
| count invariance (10 identical votes + replay of the same task → 1 observation) | n_obs=1 | 1 | PASS | same |
| decay: W, S, Q by γ; W2 by γ²; ESS invariant to uniform decay | exact | exact | PASS | same |
| version reset: new version empty, old kept for audit, incident edge → new epoch, unaffected component retained | yes | yes | PASS | same |
| deterministic rebuild after reopen | identical | identical | PASS | same |
| probe channel: matched delta → repair_uplift; confirms provisional harm → validated; oracle excluded | yes | yes | PASS | same |
| patch channel includes rejected attempts | yes | yes | PASS | same |
| priority ranks a recurrently criticised edge first under cold-start μ | yes | yes | PASS | same |
| critic: unknown component / unknown event / wrong version / out-of-range credit rejected; valid vote kept | yes | yes | PASS | `tests/unit/test_critic.py` |
| critic: invalid JSON → one retry; two invalid → abstain | yes | yes | PASS | same |
| raw + adapted tool payload logged | yes | yes | PASS | `test_runtime.py::test_tool_call_adapter_and_failed_tool` |
| `pytest -q` / `ruff check .` | pass / clean | 65 passed / clean (after one autofix of an unused import in a private analysis script) | PASS | `logs/pytest.log` |
| **Real critic:** schema-valid responses | high | **36/36 responses** valid on first attempt (Opus 28, Sonnet 8) | PASS | `data/*.jsonl` |
| **Real critic:** votes rejected by validation | low | **0/218** | PASS | same |

## 4. Results (measured only)
### 4.1 Critic validity and cost (`data/`)
| batch | model | traces | valid responses | votes (unknown) | rejected | input / output tokens | cache read | USD | USD / trace |
|---|---|---:|---:|---:|---:|---|---:|---:|---:|
| measure | Opus 5.5 | 2 | 2 | 12 (0) | 0 | 15,104 / 3,906 | 0 | 0.155 | 0.077 |
| check (15 RepairBench + 5 HotpotQA) | Opus 5.5 | 20 | 20 | 124 (2) | 0 | 204,607 / 41,159 | 32,140 | 1.648 | 0.082 |
| retest on identical traces | Opus 5.5 | 3 | 3 | 20 (0) | 0 | 33,915 / 7,466 | 4,821 | 0.286 | 0.095 |
| new traces with raw tool logging | Opus 5.5 | 3 | 3 | 19 (0) | 0 | 35,867 / 7,672 | 4,821 | 0.298 | 0.099 |
| blinded audit | Sonnet 5.5 | 8 | 8 | 43 (0) | 0 | 86,197 / 10,563 | 9,642 | 0.287 | 0.036 |

Output tokens include adaptive thinking (Opus 5.5 cannot disable it).

### 4.2 Critic-only localization on RepairBench (evaluator-side scoring against hidden fault manifests; `tables/critic_localization.md`)
Ranking = components by signed credit ascending (most harmful first). 3 paired worlds × variant, Opus 5.5, traces from step-04 iteration 5 (adapted tool output only).

| fault family | traces | Hit@1 | Hit@3 | MRR | mean credit on true component | traces with a strong negative vote (≤ −0.5) | task success |
|---|---:|---:|---:|---:|---:|---:|---:|
| serialization_loss (edge) | 3 | 3/3 | 3/3 | 1.000 | −0.80 | 3/3 | 0/3 |
| wrong_field_mapping (tool adapter) | 3 | 0/3 | 0/3 | 0.181 | +0.27 | 3/3 | 0/3 |
| context_truncation | 3 | 1/3 | 2/3 | 0.511 | +0.00 | 1/3 | 2/3 |
| missing_verification_predicate | 3 | 0/3 | 0/3 | 0.159 | +0.53 | 0/3 | 3/3 |
| healthy | 3 | — | — | — | — | **0/3** (no false blame) | 3/3 |
| all faulty | 12 | 4/12 | 5/12 | 0.463 | −0.00 | 7/12 | 5/12 |

- Strong negative votes occurred on exactly the 7 failing traces; the critic did not blame components on successful runs.
- For the fault families whose 3 sampled worlds happened not to trigger the fault (missing predicate: 3/3 succeeded; truncation: 2/3 succeeded), single-trace critique *cannot* see a latent fault. The critic even credited the verifier positively (+0.53).

### 4.3 Critic agreement
- **Opus 5.5 vs blinded Sonnet 5.5** (8 shared RepairBench traces):
  - top-1 component agreement 3/8;
  - sign agreement on commonly voted components 38/42;
  - Spearman ρ of signed credit 0.774 (n=42 component votes).
- **Opus test-retest** on 3 identical traces: top-1 3/3, Spearman ρ 0.964 (n=20), mean |Δcredit| 0.03 (`logs/critic_retest.log`).

### 4.4 Observability finding: tool-adapter faults (field mapping)
- With adapted-only tool logging, the critic could not localize the list-price mapping (Hit@3 0/3).
- After logging raw + adapted tool output (new run `E0pilot__static__inventory_vcb93a0__dev__s11__7212eff71965`, same 3 worlds), the critic cited the swap explicitly. retriever_b ranked: w001 rank 1 (−0.6), w000 rank 2 (−0.5), w002 noticed in evidence but scored 0.0 (`data/critic_opus_rawtool.jsonl`).
- The w002 evidence shows the remaining ambiguity: nothing stated which price applies → benchmark v1.1 adds the billing rule. Its effect on the critic is not yet measured.
- **Process error, documented:** the first rerun attempt silently resumed the old run (same config digest; runtime code was not part of it). The $0.29 critic pass on those unchanged traces is kept and reported as the test-retest measurement (§4.3). Fixed by adding the code digest to run identity.

### 4.5 Ledger after the check (`tables/ledger_priority_views.md`, `karma_timeseries.csv`)
Critic-only evidence (no probes yet), so μ comes from the cold-start prior for every component and priorities differ only through recurrence F, reach L and probe cost.
- **RepairBench serialization variant:** its faulty edge `edge:retriever_a->integrator` ranks first (P=0.72; 3/3 tasks negative; provisional karma −48).
- **HotpotQA five-agent:** top priority goes to `agent:verifier_finalizer` and `agent:reasoner` (3/5 tasks with negative votes each). The vote mixes the natural failure modes seen in step 03 (incomplete supporting facts).
- Components with identical code share version keys across RepairBench variants, so exposure pools correctly by content hash (e.g. unchanged edges have n=15 tasks).
- Coverage: 124 Opus votes in the ledger, 2 unknown, 0 rejected.

## 5. Resources
| Resource | Planned cap | Actual | Notes |
|---|---:|---:|---|
| Critic input / output / cache-read tokens | — | 375,690 / 70,766 / 51,424 | all batches |
| Claude USD this step | ≤ ~2.0 planned (stage cap 5.0) | **2.674** | Opus 2.387 + Sonnet 0.287 |
| Cumulative Claude USD (project) | 100 hard / 50 planned | **2.675** | `artifacts/cost_ledger.jsonl` |
| Worker runs | — | 12 tasks (raw-tool rerun) | GPU ≈ 1 min |

## 6. Analysis and paper assets
- **The critic is a reliable instrument for evidence-linked attribution when a fault is *visible* in the trace.** 0 invalid votes, no blame on healthy successes, perfect localization of the edge-level serialization fault, high test-retest stability (ρ 0.96), moderate cross-model agreement (ρ 0.77, top-1 3/8).
- **Two limits matter for the paper's thesis:**
  1. **Latent faults:** single-trace critique is blind to faults not triggered on that task, and assigns *positive* credit to the latent faulty component. This directly motivates aggregating across tasks and separating contribution from repairability (manuscript §1). It must be tested at scale in E1.
  2. **Observability:** critic quality depends on what the runtime logs. Raw-vs-adapted tool logging turned an invisible adapter fault into a cited one. This is an instrumentation contribution and a fairness requirement: all trace-based baselines (B3/B4/B5/B8) must receive the same logs.
- Cost ≈ $0.08 per Opus critic call per trace, which dominates the budget. At this rate, the $33 main-study allocation buys about 400 critic reviews. The step-08 pilot must size batches accordingly and evaluate Sonnet 5.5 (≈2.3× cheaper) as the critic using the agreement numbers above.
- **Candidate paper material:** the critic localization table (pilot, n=3 per family, *not a headline*); the latent-fault observation; the observability anecdote (before/after logging).

## 7. Decisions, blockers and next step
- **Gate verdict:** PASS. Schema and ledger tests pass, unsupported votes are rejected (validator tested; 0/218 real votes needed rejection), and there is no verbosity inflation (count-invariance test).
- **Decisions:** D020 (critic feedback = score keys only), D021 (stage cap 5), D022 (raw + adapted tool logging; code digest in run identity), D023 (benchmark v1.1 billing rule).
- **Cannot claim yet:** that ledger aggregation improves localization over single-trace critique (needs E1 at scale); calibration of critic confidence.
- **Next:** step 06 (probes and patch sandbox: namespace sandbox executor, typed patch grammar + guard, rollback, pair compatibility; real-worker probe on one RepairBench fault). Worker only; no new Claude spend needed.

## 8. Artifact index
- `manifest.json`
- `data/critic_measure.jsonl`, `data/critic_opus_check.jsonl`, `data/critic_opus_retest_same_traces.jsonl`, `data/critic_opus_rawtool.jsonl`, `data/critic_sonnet_audit.jsonl` (raw critic responses, votes, rejections, usage, USD)
- `tables/critic_localization.{md,csv}` (family-level, public-safe), `tables/ledger_priority_views.md`
- `karma_timeseries.csv`
- `logs/` (critic runs, retest, raw-tool rerun, pytest)
- Ledger DB: `../../../artifacts/ledgers/step05_check.sqlite`
- Private: `benchmark_private/data/repairbench/inventory/analysis/critic_localization_per_trace.csv`
