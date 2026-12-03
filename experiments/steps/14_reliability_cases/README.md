# 14 — Reliability, calibration and failure analysis

**Experiment:** E9
**Dependency:** 13_transfer_scaling (or document justified parallel execution)

## Work to perform

Audit critic agreement, false blame, incomplete traces, healthy controls, no-op variance, non-repairable cases; include success and failure trace/patch case studies.

## Acceptance gate

Evidence-linked claims only; selection bias and limitations disclosed.

## Required paper-ready evidence

Calibration/attribution plots, case study diagrams, rejected patch taxonomy.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
