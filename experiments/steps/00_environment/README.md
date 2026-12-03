# 00 — Environment and literature audit

**Experiment:** E0
**Dependency:** None

## Work to perform

Record hardware, dependency versions, accessible model identifiers, real API cost controls; read official closest papers/code and map overlap, edit scope, credit history, evaluation and reproduction.

## Acceptance gate

GPU/model compatibility and budget controls documented; closest-work audit exists.

## Required paper-ready evidence

GPU inventory, model smoke plan, reference comparison matrix, dependency lock.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
