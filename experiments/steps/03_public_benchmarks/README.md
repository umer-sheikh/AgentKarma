# 03 — HotpotQA and MARBLE adapters

**Experiment:** E0
**Dependency:** 02_trace_replay (or document justified parallel execution)

## Work to perform

Pin data/scorer, isolate labels, verify official scorer fixture; create disjoint train/accept/locked splits; smoke MARBLE database official runner and instrumented adapter.

## Acceptance gate

Split hashes verified, scorer fixture correct; MARBLE feasibility or explicit blocker.

## Required paper-ready evidence

Dataset counts, metric definitions, official vs adapted runner fidelity.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
