# Step 08 — Pilot and preregistration

**Status:** IN PROGRESS. The pilot is complete; protocol changes D025/D028 were made. The gate ("approved caps and frozen protocol before main runs") is **waiting on user approval of the main-study caps** (§7).
**Date (UTC):** 2026-12-04
**Owner / run IDs:**
- `artifacts/optimization/opt__<method>__<network>__s11__pilot`: 19 runs;
- `…__pilotD025`: 2 post-fix checks;
- frozen evaluations `artifacts/runs/E0pilot__*`.

**Scientific experiment ID:** E0 (pilot)

## 1. Objective and hypothesis
- **Objectives:**
  - estimate headroom, variance and cost on the controlled pilot benchmark (inventory, benchmark v1.1, scoring v2) and HotpotQA;
  - compare AgentKarma against the selection baselines: B4 raw-history search (adapted Meta-Harness), B9 lowest-karma, B2 random target;
  - freeze the sample sizes and the acceptance and test protocol.
- **Pre-specified pilot question (approved design, 2026-12-04):** does the full loop produce credible repairs, and do the methods differ enough to justify the main study? This is **not** confirmatory. The n is tiny (4 faults, 1 seed).

## 2. Implementation and environment
- **Driver:** `scripts/experiments/pilot_matrix.py`. For each run: optimize, then freeze, then a Claude-free evaluation (`ANTHROPIC_API_KEY` removed). The driver also evaluates static baselines and runs two lanes in parallel.
- **Analysis:** `scripts/analysis/pilot_report.py`, which reads the fault manifest only to score localization.
- **Config:** `configs/experiments/pilot.yaml`, with `--episodes 3 --batch-size 4` (RepairBench) or `6` (HotpotQA).
  - Accept panel: 6 worlds or tasks. Rule: gain ≥ 0.02, paired 90% LB ≥ −0.02, regression ≤ 0.05.
  - Critic and programmer: `claude-opus-5-5`. Worker: Qwen3-8B (vLLM 0.13.0, T=0.2).
  - Seed 11. Per-run Claude cap $2.0; stage `s08_pilot` cap $15.
- **Evaluation splits:**
  - RepairBench pilot-v1.1 `locked`, 12 worlds per variant. The main study regenerates fresh worlds (benchmark v2), so this split is used up as a pilot evaluation set.
  - HotpotQA `pilot`, 50 tasks. The locked dev sample was not touched.
- **Commands:**
  ```bash
  PYTHONNOUSERSITE=1 .venv/bin/python scripts/experiments/pilot_matrix.py --episodes 3 --run-cap 2.0 --lanes 2
  PYTHONNOUSERSITE=1 .venv/bin/python scripts/analysis/pilot_report.py
  ```
- **Code changes in this step:**
  - `optimize --batch-size`;
  - **D025** (selection fixes, §4.3);
  - **D027** (freeze provenance);
  - the run identity now includes world content (v2);
  - worker timeout raised to 300 s.

## 3. Tests and validation
| Test / command | Expected | Observed | Status | Log path |
|---|---|---|---|---|
| 19 pilot runs complete within caps | all rc=0, stage ≤ $15 | 19/19 rc=0; stage $9.79 (pilot) + $1.54 (post-fix checks) = **$11.32** | PASS | `logs/pilot_matrix.log`, `logs/opt__*.log` |
| Frozen evaluation is Claude-free | key removed, no Anthropic import | all evaluations ran with the key removed (deploy-path assertion) | PASS | `logs/eval__*.log` |
| D025 regression tests (upstream cause beats terminal symptom; a failed attempt demotes its target) | pass; the first test fails under the old formula (hand-computed 0.83 vs 0.49) | pass | PASS | `tests/unit/test_ledger.py` |
| `freeze` keeps provenance of identical content (D027) | alias appended | pass | PASS | `tests/unit/test_deploy_freeze.py` |
| `pytest -q` | pass | 226 passed | PASS | — |

## 4. Results (measured only)
### 4.1 Per run (`tables/pilot_results.md`, raw rows in `data/pilot_runs.csv`)
- The frozen evaluation is on RepairBench pilot `locked` (n=12 worlds) or HotpotQA `pilot` (n=50, joint F1).
- When two runs ended with byte-identical networks, the checkpoint was evaluated once and that result is reused (same network, seed and tasks; column `eval_reused_from`).

| fault family | static | AgentKarma (pre-D025) | B4 raw history | B9 lowest-karma | B2 random |
|---|---:|---:|---:|---:|---:|
| serialization_loss (edge) | 0.000 | **0.917** | 0.833 | 0.833 | 0.000 |
| wrong_field_mapping (tool adapter) | 0.000 | 0.000 | **0.917** | 0.833 | 0.000 |
| context_truncation (context policy) | 0.333 | 0.333 | 0.333 | 0.333 | 0.333 |
| missing_verification_predicate | 0.583 | **0.917** | 0.833 | **0.917** | 0.583 |
| **mean over 4 faults** | 0.229 | 0.542 | **0.729** | **0.729** | 0.229 |
| faults with locked success ≥ 0.75 | 0/4 | 2/4 | 3/4 | 3/4 | 0/4 |
| first change touched the true component | — | 2/4 | 4/4 | 3/4 | 1/4 |
| Claude USD per run (mean) | — | 0.866 | 0.357 | 0.644 | 0.158 |
| worker task runs per run (mean) | — | 21.0 | 33.0 | 28.5 | 36.0 |

- **Healthy control (AgentKarma):**
  - Episodes: no failures → accepted 1 patch → no failures.
  - The accepted patch adds deterministic pre-checks to the verifier context. Locked success: 0.917 vs 0.833 static. This is an improvement beyond the reference rather than a false repair, but it is a change to a healthy network. Change-rate metrics in the main study must count it.
- **HotpotQA** (joint F1, pilot n=50):
  - static 0.427;
  - AgentKarma: 3/3 probe-rejected, final network unchanged (0.427);
  - B4: 3/3 panel-rejected, unchanged (0.427).
  - No accepted change either way. Under these settings neither method found headroom on the natural benchmark.

### 4.2 Costs and resources
- **Claude:**
  - critic: 76 calls, $7.08, mean 12.6k input / 2.4k output tokens, **$0.093 per call**;
  - programmer: 54 calls, $4.25, 12.3k / 1.8k tokens, **$0.079 per call**.
- **Worker:** 630 task runs (including probes and panels) across 21 runs; ≈ 3.1 GPU-hours of optimizer wall time with two lanes.
- **Spend:** project cumulative Claude spend at the end of this step is **$16.21 of the $100 hard cap**. This includes $0.07 smoke plus $2.65 of step-04b calibration, reported in its own step.

### 4.3 Pilot findings that changed the protocol
1. **Symptom bias in repair selection (D025a).**
   - On wrong_field_mapping and context_truncation, AgentKarma selected `agent:verifier_finalizer` in 3/3 episodes, so all its patches were probe-rejected and nothing was fixed.
   - The critic did **not** cause this. On wrong_field_mapping the critic blamed `agent:retriever_b` most strongly in every episode (mean credit −0.43, −0.30, −0.15 against the verifier's −0.38, +0.05, +0.13).
   - The cause was the selector's cost term, `live_fraction`: the terminal agent cost 0.2 while upstream agents cost 0.6, a ~3× head start.
   - **Fix:** cost = predicted *attempt* cost `(1 − probe_share) + probe_share·live_fraction`.
2. **A failed target stayed optimistic (D025b).**
   - A zero-uplift probe replaced the prior mean, but its uncertainty was as wide as the prior's, so μ+βσ did not fall.
   - **Fix:** a normal–normal posterior that shrinks toward the prior. Tested: a failed target now ranks below untried ones.
3. **Post-fix checks** (same variants and seed; protocol debugging only, not comparative evidence):
   - **wrong_field_mapping:** the selector now picks `agent:retriever_b`. Claude's adapter fix scored probe Δ +1.0 and panel 0.00 → 0.83, and was accepted. Locked success **0.000 → 0.917**.
   - **context_truncation:** Claude proposed the **exact reference repair** (`max_stock_rows` back to 40) three times. Each probe was positive (Δ +1.0, +0.67, +1.0) and each was **rejected by the panel**.
     - The 6 accept worlds never trigger the fault (panel before = 1.00), so no gain is measurable.
     - One stochastic flip (1/6 = 0.167) exceeded the regression limit of 0.05.
     - The healthy network itself fails about 1 world in 12 at T=0.2 (static healthy on locked: 0.833).
4. **Panel power (D028, proposed):**
   - A 6-world panel can lack activated worlds, and the regression limit of 0.05 is below the worker's own flip rate.
   - **Proposal for every method alike:** the panel = the full v2 `accept` split for the variant (10 worlds), with max_regression 0.15 (one flip among ~7–9 passing worlds).
5. **The B4 raw-history baseline is strong** on single, observable faults: 3/4 fixed at the lowest Claude cost of the non-random methods. This is the Meta-Harness risk flagged at step 00 (`docs/related_work.md`). The pilot gives **no evidence yet for H1/H1′**. The pre-D025 AgentKarma result was worse than B4 at 2.4× the cost.

## 5. Resources
| Resource | Planned cap | Actual | Notes |
|---|---:|---:|---|
| Claude USD (stage `s08_pilot`) | 15.00 | 11.32 | pilot 9.79 + post-fix checks 1.54 |
| Cumulative Claude USD | 100 hard | 16.21 | |
| Worker task runs | — | 630 + 19 × 12–50 evaluation tasks | |
| GPU | 1 × RTX 5000 Ada 32 GB | ≈ 3.1 h optimizer wall + evaluations | GPU shared with benchmark construction (step 04b) |

## 6. Analysis, power and go/no-go
- **Headroom:** credible on the controlled benchmark. Static fault variants average 0.23, and repaired networks reach 0.83–0.92, at or above healthy (0.833). On HotpotQA, prompt- and harness-level repair found no headroom in 3 episodes.
- **Variance:** one seed. A healthy flip rate of about 1 in 12 per world at T=0.2 is the main noise source for panels and evaluations.
- **Power (main study):** simulated paired exact sign test on "fixed vs not", α=0.05, 4,000 simulations, independent Bernoulli outcomes (inline script, logged in `logs/power_sim.txt`):

  | paired fault variants | 0.75 vs 0.40 | 0.75 vs 0.50 | 0.75 vs 0.65 |
  |---:|---:|---:|---:|
  | 24 | 0.57 | 0.30 | 0.07 |
  | 27 | 0.65 | 0.36 | 0.06 |

  - Even large differences are only moderately powered with one seed.
  - Main claims must therefore be framed as paired effect sizes with CIs over variants, plus secondary continuous metrics (time-to-fix, Claude USD per fix). Do not rely on significance for small gaps.
  - A second seed would raise the effective n.
- **Verdict:** **GO, conditional**, with D025 (implemented) and D028 (needs approval).
  - The main hypothesis is at real risk from B4.
  - So the preregistered primary comparison should be H1′ (ledger-guided allocation vs raw-history search at equal Claude spend), plus the B4+L ablation.
  - The v2 benchmark adds what may differentiate the methods: interacting pairs, multi-repair faults, sham controls and a larger component space.

## 7. Decisions, blockers and next step
- **Decisions:** D025 (implemented, tested), D027 (implemented), D028 (proposed).
- **Main-study forecast** (from measured per-call costs; Sonnet 5.5 critic priced at the same token counts, $2/$10 per MTok ≈ $0.049 per call; 3 episodes; panel = 10 accept worlds; per-run Claude: AgentKarma ≈ 0.43, B4 0.36, B4+L ≈ 0.58, lowest-karma ≈ 0.43, random 0.16):

| option | methods × variants | Claude USD (fault runs + controls + HotpotQA + transfer + ablations) | worker GPU (2 lanes) |
|---|---|---:|---:|
| **B (full)** | 5 methods × 27 faults (3 domains × 9) + AK/B4 on 9 controls; held-out transfer 6 × 2; ablations | ≈ 60 + 1.5 + 4.7 + 8 ≈ **$75** | ≈ 13 h |
| **C (lean)** | 4 methods (AK, B4, B4+L, random) × 24 faults (3 domains × 6 singles + 2 pairs) + AK/B4 on 6 controls; transfer; one ablation | ≈ 37 + 4.7 + 1.5 + 4.7 + 4 ≈ **$52** | ≈ 9 h |

- Option B would bring the project total to about $92 of the $100 hard cap. Option C would bring it to about $70.
  - **Update after step 04b** (cumulative spend $21.28): B → about **$96**, which leaves almost no reserve for reruns; C → about **$73**.
  - Variant counts per domain are unchanged by the inventory held-out replacement.
- **USER APPROVAL REQUIRED:** the main-study option and caps, the Sonnet 5.5 critic for the main study, D028, and H1′ as the primary preregistered hypothesis.
- **Next (after approval):** freeze `configs/experiments/main.yaml`, then steps 09/10.

## 8. Artifact index
- `data/pilot_plan.json`, `data/pilot_runs.csv`, `data/pilot_eval_static.csv`, `data/eval_done.jsonl`
- `tables/pilot_results.md`
- `logs/` (one log per optimization and evaluation, plus the driver log)
- `../../../artifacts/optimization/*__pilot*` (episodes, patch attempts, ledgers, versions), `../../../artifacts/checkpoints/`, `../../../artifacts/runs/E0pilot__*`
