# 10 — Main controlled diagnosis and persistent repair

**Experiment:** E1/E2
**Dependency:** 09_baselines (or document justified parallel execution)

## Work to perform

Run all frozen core methods on controlled benchmark across seeds; score fault localization and paired recovery/regression only after freeze; retain healthy failures.

## Acceptance gate

Locked evaluation without optimizer access; all attempted runs logged.

## Required paper-ready evidence

Main success/recovery/regression table, localization table, confidence intervals, budget curves.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
