# 13 — Generalization, drift and scaling

**Experiment:** E7/E8
**Dependency:** 12_ablations_interaction (or document justified parallel execution)

## Work to perform

Freeze source edits; apply compatible patches to unseen worlds/templates/topology/domain; compare stale/reset ledger in dev drift; scale 3/5/10 agents under budgets.

## Acceptance gate

No target test tuning; separate incompatible patch cases; measured scaling cost.

## Required paper-ready evidence

Transfer table, drift/reputation plots, token/latency vs agent count.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
