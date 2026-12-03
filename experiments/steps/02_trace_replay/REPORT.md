# Step 02 — Execution graph, snapshots and replay

**Status:** PASS
**Date (UTC):** 2026-12-03
**Owner / run IDs:** `s02_noop_variance` (data in `data/`); originals run in-process with seed 11
**Scientific experiment ID:** E0 (feeds E9 no-op variance)

## 1. Objective and hypothesis
- **Goal:** record observable, typed dependencies; snapshot state before each invocation; replay a
  suffix with a replacement while keeping the prefix identical; quantify stochastic no-op variance so
  probe repetitions (K) can be chosen from data.
- **Gate:** prefix hashes match; deterministic fixture replay correct; stochastic no-op variance measured.
- Executed after the step-03 HotpotQA adapter (needed for real tasks). The order is documented here.

## 2. Implementation and environment
- **`runtime/graph.py`:**
  - Validation: indices equal positions, unique IDs, parents strictly earlier, consumed IDs are delivered messages addressed to the consumer, delivered messages come from `agent_output`, trace runs from `task_start` to `task_end`.
  - Typed edges from recorded parents (`produced`, `consumed`, `derived_from`, `tool_result_for`, `control_dependency`) are marked **observed**. Within-agent `precedes` edges are **inferred** (dashed, `observed=False`). Temporal order is not taken to mean causation.
  - Stats: share of events reaching the final action, edge coverage, drops, validation failures.
  - Export: JSON, GraphML and DOT.
- **`runtime/snapshot.py` + scheduler:** before every invocation, captures the inbox, memory, worker budget, tool state and a state hash.
- **`runtime/replay.py`:**
  - `ReplayProvider` serves an agent its *recorded* response only if (a) the agent is outside the live set and (b) the request messages and settings (excluding seed) hash identically. Otherwise it calls the live worker and counts `hash_mismatch`. This is the conservative full-suffix fallback when dependency information is incomplete.
  - The live set is computed from changed component versions: agent → itself + descendants; edge → recipient + descendants; tool → users + descendants. Output overrides make only the descendants live.
  - Every replay builds fresh state; the original `TaskRun` is never mutated (tested).
  - `ProbeHarness.probe` pairs each intervention replicate with a matched no-op (same live set, same seed = common random numbers). Both are charged.
  - `pair_probe` runs 0 / A / B / AB with identical single patches and checks compatibility before spending. `interaction_contrasts` gives J = R_AB − R_A − R_B + R_0.
  - Oracle ops are flagged `oracle=True`.
  - Request-level caching is limited to exact recorded replays; new stochastic repetitions are always sampled live (tested).
- **Experiment script:** `scripts/experiments/noop_variance.py`; analysis `scripts/analysis/noop_variance_report.py`.
- **Commands:**
  ```bash
  .venv/bin/python scripts/experiments/noop_variance.py --n 20 --k 5 --base-seed 1000 --sample-seed 2 --concurrency 8
  .venv/bin/python scripts/analysis/noop_variance_report.py --data experiments/steps/02_trace_replay/data --out experiments/steps/02_trace_replay
  ```
- **Code commit:** `41b5122` (replay); this step's report commit is tagged `step02-pass`.
- **Setup:**
  - Worker: Qwen3-8B @ b968826, vLLM 0.13.0 (step 01 settings), T=0.2, top_p 0.8, top_k 20, max 768 output tokens.
  - Network: `configs/networks/hotpotqa/five_agent` (version in `data/noop_variance_meta.json`).
  - Data: 20 HotpotQA **pilot** tasks (sample seed 2, ids in meta), scored by the independent evaluator on the `pilot` split only.
- **Design per task:**
  1. Original run (seed 11).
  2. Full-record replay (no live agents).
  3. No-op replays from 3 snapshot points × K=5 (seeds 1000–1004):
     - `P_verifier`: live = {verifier_finalizer}
     - `P_reasoner`: live = {reasoner, verifier_finalizer}
     - `P_planner`: live = all 5 agents (full rerun)
  4. Same-seed repeat: `P_reasoner` twice with seed 1000.

## 3. Tests and validation
| Test / command | Expected | Observed | Status | Log path |
|---|---|---|---|---|
| `pytest -q` (9 new replay tests; 41 total at time of report) | pass | 41 passed | PASS | `logs/pytest.log` |
| trace validation + typed edges + export (fixture) | valid; forward parent rejected | yes | PASS | `test_replay.py::test_trace_validation_and_export` |
| full-record replay on fixture: identical, 0 model calls, original unchanged | yes | yes | PASS | `test_noop_replay_all_recorded_is_identical_and_original_untouched` |
| override → only descendants live; prefix identical up to first changed event | live={join,final} | yes | PASS | `test_output_override_replays_only_descendants` |
| wrong (too small) live set → automatic live fallback | hash_mismatch=2 | 2 | PASS | `test_incomplete_dependency_falls_back_to_live` |
| component-patch probe with matched no-op; both arms charged; paired seeds | yes | yes | PASS | `test_component_patch_probe_with_matched_noop` |
| 4-condition pair probe on an AND fault | J=1 per replicate | J=1 | PASS | `test_pair_probe_interaction_contrast` |
| incompatible pair rejected before spending | raise | raised | PASS | `test_incompatible_pair_rejected_before_spending` |
| stochastic no-op repetitions never served from cache | 12 live join calls | 12 | PASS | `test_stochastic_noop_repetitions_are_not_cached` |
| **Real data:** full-record replay identical (trace + prefix hash), 0 live calls | 20/20 | **20/20**, 0 live calls | PASS | `metrics.csv` |
| **Real data:** prefix identical up to first live event | all replays | 300/300 | PASS | `metrics.csv` (`prefix_identical_rate`) |
| **Real data:** hash-mismatch fallbacks for correct live sets | 0 | 0 | PASS | `metrics.csv` |
| **Real data:** every trace valid | 20/20 | 20/20 | PASS | runner `trace_stats` |

## 4. Results (measured only)
No-op replay variance, joint F1 (`tables/noop_variance.md`, per-task values in `tables/noop_variance_per_task.csv`; 95% bootstrap CIs over tasks, 10k resamples):

| snapshot point | live agents | within-task SD, mean [95% CI] | pooled SD | answer-change rate vs original [95% CI] | tasks with any variation | live calls / replay |
|---|---|---|---:|---|---:|---:|
| P_verifier | verifier_finalizer | 0.000 [0.000, 0.000] | 0.000 | 0.000 [0.000, 0.000] | 0/20 | 1.00 |
| P_reasoner | reasoner, verifier_finalizer | 0.007 [0.000, 0.020] | 0.029 | 0.000 [0.000, 0.000] | 1/20 | 2.00 |
| P_planner (full rerun) | all 5 | 0.045 [0.012, 0.085] | 0.095 | 0.160 [0.040, 0.300] | 5/20 | 5.00 |

| Metric | Value | Unit | Numerator / denominator | Run / raw data |
|---|---:|---|---|---|
| Full-record replay identical | 1.0 | fraction | 20/20 | `data/noop_variance.jsonl` |
| Same-seed live repeat gives identical final output | 1.0 | fraction | 20/20 | same |
| Upper bound on SE of probe effect d, P_reasoner, K=3 (√2·σ/√K, no CRN credit) | 0.024 | joint F1 | σ=0.029 | `metrics.csv` |
| Upper bound on SE of d, full rerun, K=3 | 0.078 | joint F1 | σ=0.095 | same |
| Upper bound on SE of d, full rerun, K=5 | 0.060 | joint F1 | σ=0.095 | same |

**Figures:**
- `figures/noop_variance.{pdf,svg,png}`: per-task within-task SD and answer-change rate by snapshot point.
- `figures/example_trace_5a7144055542994082a3e723.{pdf,png,dot,graphml,graph.json}`: one real B0 pilot trace, 23 events, 22 observed edges.

All rows are real HotpotQA pilot data; there are no mock rows in this experiment.

## 5. Resources
| Resource | Planned cap | Actual | Notes |
|---|---:|---:|---|
| Worker input/output tokens (replays) | — | 476,366 / 96,419 (live) | 880 live calls; 920 calls served from recordings |
| Worker tokens (20 original runs) | — | not separately logged (≈20 × 3.1k in / 0.6k out from B0 pilot means) | |
| Critic tokens | 0 | 0 | |
| Task runs / replays | — | 20 originals / 360 replays | |
| API USD | 0 | 0 | |
| GPU wall time | — | 449 s | concurrency 8 |

## 6. Analysis and paper assets
- **Replay fidelity is exact.** Unaffected agents get bit-identical recorded responses, prefix hashes match in all replays, and a correct live set triggered no mismatch fallbacks. Suffix probes therefore cost only the live calls (1–2 calls instead of 5 for late snapshot points).
- **At T=0.2 the frozen worker is close to deterministic for late suffixes.** The verifier never varied; reasoner + verifier varied on 1/20 tasks. Variance comes mainly from re-running the planner and retrievers: in a full rerun, 5/20 tasks varied and the final answer changed in 16% of replays [4%, 30%].
- **Implications for probe design (to preregister at step 08):**
  1. Late-suffix probes need few repetitions (K=1–3). Full-rerun probes need K≥3, and even then a single-task effect has SE ≈ 0.06–0.08 joint F1. Probe evidence should be aggregated **across tasks** in the ledger, not judged per task.
  2. With a fixed per-request seed and identical inputs, vLLM reproduced outputs in 20/20 tasks. Matched no-op controls with paired seeds therefore remove most noise for agents whose inputs do not change. This is an empirical observation for this server/config, **not** a guarantee (spec §1).
  3. Because no-op noise is so low at late snapshot points, most positive probe deltas there will reflect the intervention. The no-op arm remains necessary for early-snapshot and full-rerun probes.
- **Candidate paper statements** (supported by `metrics.csv`, run `s02_noop_variance`):
  - "Recorded-response replay reproduced 20/20 traces exactly."
  - "No-op variance at T=0.2 was negligible for late suffixes and largest for full reruns (pooled SD 0.095 joint F1; answers changed in 16% of reruns)."
- **Limitations:** 20 tasks, one network, one temperature; HotpotQA tasks have no tools/memory, so tool-state snapshots are only exercised by the fixtures here (to be re-checked on RepairBench in step 04).

## 7. Decisions, blockers and next step
- **Gate verdict:** PASS. Prefix hashes match (20/20 real, all fixtures), deterministic fixture replay is correct, and stochastic no-op variance is measured.
- **Decisions:** D010 (deterministic commit order) made replay prefix identity possible. Probe-K guidance is recorded above for the step-08 preregistration.
- **Cannot claim:** that seeds guarantee repeatability in general; any causal reading of `precedes` edges.
- **Next:** finish step 03 (HotpotQA gate + MARBLE status), then step 04 AgentRepairBench. No approval needed (no Claude).

## 8. Artifact index
- `manifest.json`
- `data/noop_variance.jsonl` (360 rows), `data/noop_variance_meta.json`
- `metrics.csv`, `tables/noop_variance.md`, `tables/noop_variance_per_task.csv`
- `figures/noop_variance.*`, `figures/example_trace_*`
- `logs/noop_variance.log`, `logs/noop_variance_report.log`, `logs/pytest.log`
- Code: `src/agentkarma/runtime/{graph,snapshot,replay}.py`, `tests/unit/test_replay.py`
