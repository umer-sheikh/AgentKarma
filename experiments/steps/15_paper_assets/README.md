# 15 — Frozen results, paper tables and figures

**Experiment:** E1–E9
**Dependency:** 14_reliability_cases (or document justified parallel execution)

## Work to perform

Aggregate verified runs, bootstrap paired metrics, generate publication plots/LaTeX and Markdown tables; audit data hashes, negative results, reproducibility and paper claims.

## Acceptance gate

Every number linked to actual run; no unsupported claims; all missing experiments marked.

## Required paper-ready evidence

figure_manifest.md, paper_claims.md, tables, figures, final protocol and release checklist.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
