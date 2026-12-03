# 02 — Execution graph, snapshots and replay

**Experiment:** E0
**Dependency:** 01_runtime (or document justified parallel execution)

## Work to perform

Log actual produced/consumed events, dependency provenance and hashes; implement snapshots, suffix replay, paired no-op controls, cache isolation.

## Acceptance gate

Prefix hashes match; deterministic fixture replay correct; stochastic no-op variance measured.

## Required paper-ready evidence

Trace example graph, replay test cases, no-op variance table.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
