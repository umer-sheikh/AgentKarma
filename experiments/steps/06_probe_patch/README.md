# 06 — Interventions and safe persistent programming

**Experiment:** E0/E5
**Dependency:** 05_critic_ledger (or document justified parallel execution)

## Work to perform

Implement feasible no-op/single/pair probes, cost checks, restricted patch grammar, isolated sandbox, unit/contract tests and rollback.

## Acceptance gate

Four matched conditions work; sandbox cannot see labels/secrets; invalid patches rejected.

## Required paper-ready evidence

Probe records, guard tests, accepted/rejected patch fixture, cost table.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
