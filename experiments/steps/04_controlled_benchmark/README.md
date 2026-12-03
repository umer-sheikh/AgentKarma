# 04 — AgentRepairBench generator

**Experiment:** E0
**Dependency:** 03_public_benchmarks (or document justified parallel execution)

## Work to perform

Build healthy reference network, three deterministic domains, independent evaluator and persistent node/edge/pair mutations; start one-domain pilot, hide fault labels.

## Acceptance gate

Reference tests pass; mutation activation verified on dev; healthy controls present; no leakage.

## Required paper-ready evidence

Benchmark card, fault family table, healthy vs faulty pilot summaries, sample graph.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
