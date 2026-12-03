# 07 — End-to-end repair loop

**Experiment:** E0
**Dependency:** 06_probe_patch (or document justified parallel execution)

## Work to perform

Implement rank/selection, ledger updates, patch validation on fresh dev, checkpoint versions and budget stops; run tiny mock and approved real trial.

## Acceptance gate

Complete trace-to-patch loop; final runner has no Claude; budget exhausted safely.

## Required paper-ready evidence

Run manifest, patch diffs, before/after dev metrics, ledger trajectory.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
