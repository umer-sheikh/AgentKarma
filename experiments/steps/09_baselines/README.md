# 09 — Baseline reproduction and alignment

**Experiment:** E1–E4
**Dependency:** 08_pilot_protocol (or document justified parallel execution)

## Work to perform

Implement static, single, random, trace-only, raw-history, BPD-score, lowest-karma, AgentGrad, TRUCE and GRSE/MASkills as feasible. Separate official/adapted and online recovery methods.

## Acceptance gate

Fidelity audit, budget checks and smoke tests; no baseline quietly weakened.

## Required paper-ready evidence

Baseline configuration matrix, access/compute table, reproduction notes.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
