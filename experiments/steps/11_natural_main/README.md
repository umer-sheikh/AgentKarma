# 11 — Public benchmark improvement

**Experiment:** E3
**Dependency:** 10_controlled_main (or document justified parallel execution)

## Work to perform

Optimize on allowed HotpotQA train panels; freeze; score locked official dev subset; run MARBLE where feasible with official metric and blind evaluator.

## Acceptance gate

No Claude in frozen network; exact split/metrics and comparator budgets reported.

## Required paper-ready evidence

Official metric tables, evidence-grounded score, per-task results, cost.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
