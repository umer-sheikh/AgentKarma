# 01 — Frozen worker and multi-agent runtime

**Experiment:** E0
**Dependency:** 00_environment (or document justified parallel execution)

## Work to perform

Implement mock and vLLM providers; typed agents, 5-node branch/join graph, bounded retries and termination; run deterministic mock tests and approved local Qwen smoke.

## Acceptance gate

All runtime tests pass; actual Qwen response parsed; one server shared by workers.

## Required paper-ready evidence

Provider latency/throughput, token usage, JSON validity, DAG execution log.

## Claude reporting instructions

Read the manuscript and implementation specification. Execute the work, run tests and save raw data/logs. Replace placeholders in `REPORT.md` only with observed evidence. Create `manifest.json` with run IDs, configs, model/data versions, seeds, costs and artifact references. Add `metrics.csv`, `task_results.jsonl`, `figures/`, `tables/`, `patches/` as applicable (or link the raw run folder). Record negative results, skipped tasks and blockers. Update `../../EXPERIMENT_INDEX.md`. Do not mark PASS unless the gate is satisfied. Do not launch expensive runs without approved limits.
