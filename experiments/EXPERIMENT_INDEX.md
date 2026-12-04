# Experiment index — AgentKarma

All steps start as NOT RUN. Claude spend to date is in `artifacts/cost_ledger.jsonl` (`agentkarma budget`). Update only with actual run evidence. The folders contain instructions and blank report templates; no implementation or results are present.

| Step | Experiment | Status | Report | Run IDs / notes |
|---|---|---|---|---|
| 00_environment | E0 | PASS (2026-12-04) | [Report](steps/00_environment/REPORT.md) | doctor manifest; `s00_claude_ping` ($0.002) |
| 01_runtime | E0 | PASS (2026-12-04) | [Report](steps/01_runtime/REPORT.md) | `s01_smoke_20261203T202150`, `s01_network_smoke` (synthetic toy) |
| 02_trace_replay | E0 | PASS (2026-12-04) | [Report](steps/02_trace_replay/REPORT.md) | `s02_noop_variance` (20 pilot tasks × 3 points × K=5) |
| 03_public_benchmarks | E0 | PASS (HotpotQA); MARBLE DEFERRED | [Report](steps/03_public_benchmarks/REPORT.md) | `E0pilot__static__…1a64841b5e93` (B0), `E0pilot__single__…225a4b8d2f5d` (B1) |
| 04_controlled_benchmark | E0 | PASS (inventory pilot; other domains NOT RUN) | [Report](steps/04_controlled_benchmark/REPORT.md) | `E0pilot__static__inventory_*__dev__s11__*` (iter 5), B1 `…37ab037c7fab` |
| 05_critic_ledger | E0/E1 | PASS (2026-12-04) | [Report](steps/05_critic_ledger/REPORT.md) | critic tags `s05check` (Opus, 20), `s05second` (Sonnet, 8), `s05rawtool*`; ledger `step05_check.sqlite`; $2.67 |
| 06_probe_patch | E0/E5 | PASS (2026-12-04) | [Report](steps/06_probe_patch/REPORT.md) | `s06_probe` valid (`data/`); first run INVALID (replay without tools) preserved |
| 07_optimizer | E0 | PASS (2026-12-04) | [Report](steps/07_optimizer/REPORT.md) | `opt__agentkarma__inventory_v9d30f5__s11__s07trial3` (accepted reference-equal repair); trials 1–2 INVALID; ckpt `02ce6f08984a046d` |
| 04b_benchmark_complete | E0 | PASS (2026-12-04) | [Report](steps/04b_benchmark_complete/REPORT.md) | ARB v2: 3 domains × 14 variants; calibration `E0cal` (Qwen3-8B vs Sonnet 5.5 reference worker); final dev `E0arb2final`; accept tiers |
| 08_pilot_protocol | E0 | IN PROGRESS (pilot done; main caps await approval) | [Report](steps/08_pilot_protocol/REPORT.md) | pilot matrix on v1.1 + post-D025 reruns; $11.32 |
| 09_baselines | E1–E4 | NOT RUN | [Report](steps/09_baselines/REPORT.md) | TBD |
| 10_controlled_main | E1/E2 | NOT RUN | [Report](steps/10_controlled_main/REPORT.md) | TBD |
| 11_natural_main | E3 | NOT RUN | [Report](steps/11_natural_main/REPORT.md) | TBD |
| 12_ablations_interaction | E4/E5/E6 | NOT RUN | [Report](steps/12_ablations_interaction/REPORT.md) | TBD |
| 13_transfer_scaling | E7/E8 | NOT RUN | [Report](steps/13_transfer_scaling/REPORT.md) | TBD |
| 14_reliability_cases | E9 | NOT RUN | [Report](steps/14_reliability_cases/REPORT.md) | TBD |
| 15_paper_assets | E1–E9 | NOT RUN | [Report](steps/15_paper_assets/REPORT.md) | TBD |

## Protocol changes

| Date | Change | Reason | Version | Affected runs |
|---|---|---|---|---|
| 2026-12-04 | Step 02 variance experiment executed after the step-03 HotpotQA adapter | real tasks needed for no-op variance | — | `s02_noop_variance` |
| 2026-12-04 | HotpotQA train pools restricted to level=hard (D015); HF mirror instead of CMU host (D013) | match dev difficulty; host unreachable | splits seed 20261204 | all HotpotQA runs |
| 2026-12-04 | RepairBench pilot iterations 1–5 changed the healthy reference (D016) and scoring (v2, D017) before any optimizer run | benchmark validity (faults masked by worker arithmetic; misdeclared cost scored as success) | scoring v2 | all `E0pilot__*inventory*` runs (earlier iterations preserved) |
| 2026-12-04 | Raw+adapted tool logging and code digest in run identity (D022); RepairBench v1.1 billing rule (D023) | observability of adapter faults; stale-resume bug; judgeability | benchmark v1.1 | all runs after 2026-12-03 21:58 UTC; step-04 numbers are v1.0 |
| 2026-12-04 | Replay carries the tool registry (bug fix); optimizer parent-version snapshot (bug fix); priority tie-break D024 | step 06/07 findings | — | s06 first run, s07trial, s07trial2 INVALID |
| 2026-12-04 | Proposed H1′ + B4+L ablation (pending user review) | related-work audit (Meta-Harness ablation) | — | none yet |


Record any change before locked evaluation, with reason, version and affected runs.
