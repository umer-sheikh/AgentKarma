# 12 — Ledger ablations and joint repair

**Experiment:** E4/E5/E6
**Dependency:** 11_natural_main (or document justified parallel execution)

## Work to perform

Compare no history, raw history, provisional only, stale versions, no influence, lowest karma, no pair probes, prompt/skill-only; factorial 0/A/B/AB on predefined cases.

## Acceptance gate

Matched scope/budgets; actual interactions computed; null/negative results included.

## Required paper-ready evidence

Ablation table, interaction CSV and plot, AUC comparison.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
