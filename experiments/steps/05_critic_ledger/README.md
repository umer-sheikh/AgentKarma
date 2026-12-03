# 05 — Claude critic and persistent karma ledger

**Experiment:** E0/E1
**Dependency:** 04_controlled_benchmark (or document justified parallel execution)

## Work to perform

Implement structured evidence-linked votes, role-aware rubric, separate provisional/validated channels; test decay, aggregation, uncertainty and version reset.

## Acceptance gate

Schema and ledger unit tests pass; unsupported votes rejected; no verbosity inflation.

## Required paper-ready evidence

Judge audit subset, score coverage, sample ledger history, calibration plan.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
