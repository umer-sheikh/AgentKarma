# Claude Code — kickoff prompt for AgentKarma

Copy the prompt below into Claude Code after extracting this package into your project directory. The Markdown files are research specifications, not implemented software.

---

Act as my senior machine learning research engineer and experimental scientist. We are implementing **AgentKarma: Reputation-Guided Programming of Multi-Agent LLM Systems** for a potential ICML submission.

Read these files completely before coding:

1. `01_Research_Manuscript.md` — paper draft, scientific motivation, precise algorithm, hypotheses, related work, metrics and experimental protocol.
2. `02_Implementation_and_Experiments.md` — technical architecture, software contracts, model and benchmark setup, guardrails, budgets, experiment order.
3. `experiments/EXPERIMENT_INDEX.md`, `experiments/REPORT_TEMPLATE.md` and every relevant `experiments/steps/*/README.md` — the execution and documentation requirements.

My resources: a GPU that can run Qwen around 8B and an Anthropic Claude API key. Inspect the actual GPU and software environment instead of assuming specific VRAM. Use a shared frozen Qwen3-8B worker server, or document a hardware-compatible frozen alternative before running experiments. Claude is an offline meta-agent that observes the whole multi-agent communication flow, assigns signed credit to nodes and edges, tests diagnoses via replay, accumulates a persistent version-aware reputation ledger, selects repair opportunities and makes constrained persistent changes to agent prompts, skills, memory/context policies, tool adapters or message contracts. Claude must not be needed when the final network runs. Do not change neural model weights in any way.

Our central scientific question is whether a calibrated longitudinal reputation ledger helps decide **which component to repair next** under limited optimization resources, compared to strong raw-history harness search, AgentGrad, skill evolution and graph scoring. We are not simply building a multi-agent framework or a prompt optimizer. Distinguish contribution from repairability and judge opinion from evidence. Include negative cases and edge-level faults. If the closest prior work already establishes our proposed contribution, document the overlap and suggest a specific revised hypothesis before spending on large runs.

Begin with step 00: inspect the current repo, installed tools and hardware; review BPD, ALIGN, AgentGrad, TRUCE, MASkills, GRSE, TRACE-MAS, DoVer and Meta-Harness using official paper/code sources. Record citations, exact versions, closest overlap, reproduction feasibility and assumptions in `docs/related_work.md`. Record decisions in `docs/decisions.md`. Then implement steps 01–02: provider adapters, typed agent and graph runtime, temporal trace, snapshots/replay, deterministic mock tests, and optional real Qwen smoke test. Proceed to the benchmark adapters, ledger, repair loop and pilot only as the acceptance gates pass. Do not stop at architectural pseudocode: write the actual implementation, run tests, show test outcomes, and fix errors.

Use the supplied directory layout and implement the CLI. If the existing repo differs, map it explicitly and preserve unrelated code. Never overwrite real results with placeholders. Keep the `.env` file gitignored; never print or log API keys. Do not execute untrusted generated code on the host; isolate patch evaluation, keep the evaluator and hidden labels outside the editable environment, and disable outbound network in patch sandboxes. Do not run expensive Claude calls or large GPU sweeps until you have shown the dry-run matrix, measured pilot resource use, estimated costs and obtained my approval for the caps. Use mock APIs and local tests first. A minimal approved real smoke test is allowed within the configured limit.

For **every step and experiment**, create a separate `REPORT.md` in its folder using `experiments/REPORT_TEMPLATE.md`. Include purpose, hypothesis, exact commands, implementation details, file paths, model/data/config/commit hashes, seeds, baseline settings, tests, measured outcomes, metrics and denominators, cost, confidence intervals when applicable, deviations, blockers and next decisions. Save raw JSONL/CSV/Parquet and reproducible scripts for all tables and figures. Include a `manifest.json` and actual logs. Link all artifacts in the step report and update `experiments/EXPERIMENT_INDEX.md`. Use measured data only; mark unrun work as NOT RUN. No fabricated results or charts. Preserve unsuccessful runs and rejected patches.

Before final evaluation, preregister the metrics, seeds, budget ceilings, split manifests, acceptance thresholds and baseline configurations; freeze checkpoints without looking at test labels. Do not provide held-out feedback to the optimizer. Evaluate all methods under comparable worker, tool and optimization constraints. If a baseline is adapted, explicitly label it and record changes. Keep Claude completely disabled during frozen deployment. Produce a paper claim-to-evidence map after experiments.

Start now by implementing step 00 and the initial runtime foundations. First report the actual environment and the planned changes. Continue with runnable code and tests, not just a plan. At the end of the current work, tell me which steps passed, which are blocked, and which exact command should be run next.
