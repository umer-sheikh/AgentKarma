# 08 — Pilot and preregistration

**Experiment:** E0
**Dependency:** 07_optimizer (or document justified parallel execution)

## Work to perform

Run controlled 150 system-task pairs and HotpotQA 50-task pilot as affordable; estimate headroom, variance, GPU/API costs; compare few selection baselines; freeze sample sizes, acceptance and test protocol.

## Acceptance gate

Document credible headroom and baseline feasibility; approved caps and frozen protocol before main runs.

## Required paper-ready evidence

Pilot result table, budget forecast, power/uncertainty notes, go/no-go verdict.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
