# AgentKarma: project history and handoff (read this first in a new session)

**Purpose of this file:** a complete, self-contained record of what was asked, decided, built and measured, so that any new session (human or Claude) can continue without the chat history. Keep it updated at every milestone; the newest status is in §6.

Last updated: 2026-12-04 (main study about to launch).

---

## 1. The project in one paragraph
**AgentKarma: Reputation-Guided Programming of Multi-Agent LLM Systems** (ML8502 course project, ICML-style paper).
- **The system:**
  - A frozen **Qwen3-8B** worker runs a 5-agent network (planner, retriever_a, retriever_b, integrator, verifier_finalizer).
  - **Claude** acts *offline* as critic and programmer:
    - it reads failing traces and assigns signed credit to components (agents and edges) in a **version-aware reputation ledger**;
    - a priority rule picks the component to repair;
    - Claude writes a constrained patch to the harness (prompts, context builders, contracts, glue code);
    - the patch is screened by a matched-replay probe and accepted only if it improves a fresh acceptance panel.
- **Constraints:** no weight updates, and **Claude is absent at deployment**: frozen checkpoints are evaluated with no API key.
- **Spec:** `../spec_package/` and `docs/spec/`. Each step has a README in `experiments/steps/NN_*/README.md` and a result report `REPORT.md` there.
- **Revised primary hypothesis H1′:** at matched Claude budget, ledger-guided allocation beats raw-history search (the Meta-Harness-style baseline B4). B4+L isolates the ledger's value.

## 2. User instructions (standing rules; do not violate)
- **Workspace:**
  - Work **only** inside `~/Downloads/Phd/ml8502_project/`.
  - Repo: `git@github.com:umer-sheikh/AgentKarma.git` (clone `ml8502_project/AgentKarma`).
  - Commit **per step** with a detailed README and report.
  - Identity: `umer-sheikh <70168139+umer-sheikh@users.noreply.github.com>`.
  - **Never amend or force-push** (blocked anyway).
  - Tag `stepNN-pass` when a gate passes.
- **Never fabricate.** Preserve failures, invalid runs and rejected patches (mark them `INVALID.md` / superseded; never delete).
- **Reporting:** every step needs `REPORT.md` (measured numbers only), `manifest.json`, logs, raw data and reproducible tables/figures. Update `experiments/EXPERIMENT_INDEX.md` and the README status table.
- **Approval:** estimate cost and **get approval before expensive Claude calls or big GPU sweeps**.
- **Security:**
  - Keep `.env` gitignored; never print API keys.
  - Model-written code runs only in the namespace sandbox.
  - The evaluator, gold and fault manifests stay in `benchmark_private/` (data gitignored).
  - No held-out feedback to the optimizer.
  - The locked split is reachable only through `agentkarma evaluate --no-critic`.
- **Budget history (Claude USD):**
  - $50 planned / $100 max (start).
  - The user approved main-study option B and raised the **hard max to $120** (2026-12-04).
  - Enforced by `CostGuard` from `configs/budget.yaml` and the append-only `artifacts/cost_ledger.jsonl`.
- **Hardware:** 1 GPU, by the user's choice: "go with one gpu then" (RTX 5000 Ada 32 GB, node ws-l2-003).
- The user's chat messages, in order, are summarized in §7.

## 3. Environment and how to run things
- **Python:**
  - Always `PYTHONNOUSERSITE=1 .venv/bin/python ...` (overlay venv on conda env `vllm310`).
  - The shell has `noclobber`: use `>|` to overwrite.
- **Worker server:** `scripts/serve_qwen.sh` (vLLM 0.13.0, served name `qwen3-8b`, `http://127.0.0.1:8000/v1`; log `artifacts/runs/vllm_server/vllm.log`).
  - Weights: `/l/users/muhammad.sheikh/agentkarma_models` (symlink `models/`).
  - Check it is up: `curl -s 127.0.0.1:8000/v1/models`.
  - Throughput: about 300 tok/s generation at 8 concurrent requests, about 900 tok/s at 48. KV cache is 73k tokens.
- **Claude:**
  - The key is in `.env`.
  - Live calls need `ALLOW_REAL_CLAUDE=1` **and** `OPT_MAX_USD=<per-run cap>`.
  - Spend by stage: run `python - <<EOF` over `artifacts/cost_ledger.jsonl` (fields `stage`, `usd`).
- **Tests and lint:** `PYTHONNOUSERSITE=1 .venv/bin/pytest -q` (229 tests) and `.venv/bin/ruff check .`.
- **Key CLI** (`src/agentkarma/cli.py`):
  - `agentkarma optimize --method M --benchmark arb2 --domain D --variant VID --config configs/experiments/main.yaml --stage s09_13_main --tag T`
  - `agentkarma freeze --opt-run RUN`
  - `env -u ANTHROPIC_API_KEY agentkarma evaluate --checkpoint CK --benchmark arb2 --domain D --variant VID --split locked --no-critic`
- **Benchmark scripts:**
  - `scripts/experiments/arb2_run.py`: static runs of variants.
  - `scripts/experiments/arb2_calibrate.py`: capability calibration.
  - `benchmark_private/analysis/arb2_activation.py`: per-fault activation table.
- **Main-study driver:** `scripts/experiments/main_matrix.py` (resumable; see §6).
- **Gotchas:**
  - Replays must carry the benchmark tool registry (step 06 bug).
  - A partial optimization dir blocks a rerun; inspect it, then mark it INVALID.
  - v2 run payloads (≈800 MB) are gitignored; traces and results are committed.
  - Variant workspaces must be pyflakes-clean (an unused import is a fault hint).
  - Podman/Docker are unusable here (MARBLE deferred).

## 4. Step-by-step history (all measured; details in each REPORT.md)
| step | status | key facts |
|---|---|---|
| 00 environment + literature | PASS | budget guard, pinned models, 15-item related-work audit → H1′ + B4+L proposed (D014) |
| 01 runtime | PASS | typed multi-agent runtime; live Qwen smoke |
| 02 trace + replay | PASS | exact recorded replay 20/20; matched no-op and pair probes; no-op variance |
| 03 public benchmarks | PASS (HotpotQA) / MARBLE deferred | isolated evaluator, hashed splits; B0 joint F1 0.419 vs B1 0.448 (n=50, n.s.) |
| 04 RepairBench inventory pilot (v1/v1.1) | PASS | 5 variants; deterministic glue (D016); scoring v2 (D017) |
| 05 critic + ledger | PASS | 36/36 valid critic responses; edge-fault Hit@1 3/3; latent faults invisible to single-trace critique |
| 06 probes + sandbox | PASS | `unshare -rnm` sandbox + adversarial test; typed patch guard; replay-without-tools bug found/fixed (invalid run kept) |
| 07 optimizer | PASS | real loop fixed an edge fault with the reference-equal 1-line patch for $0.42; Claude-free deployment |
| 04b RepairBench v2 | PASS | 3 domains × 14 variants; Qwen3-8B vs Sonnet 5.5 calibration → levels inventory 4, scheduling 4, records 3; activation validated (fault-active worlds 3/450, fault-free 209/210); inventory held-out ordering replaced by rounding |
| 08 pilot | done (report IN PROGRESS → close with main study) | v1.1 locked n=12: static 0.23, AK(pre-D025) 0.54, B4 0.73, B9 0.73, random 0.23. Fixes: D025 selection bias, D027 freeze provenance; D028 panel rule |
| 09–15 | running / not run | main study option B (§6) |

**Important findings so far:**
- **Raw-history search (B4) is a strong baseline** on single observable faults (the Meta-Harness risk). AgentKarma's advantage, if any, should show on interacting pairs, multi-repair, shams, latent faults and cost.
- **Calibration:** with deterministic glue, the 8B worker ≈ Sonnet 5.5 on healthy networks, so the benchmark measures harness repair, not worker capability.
- **Acceptance noise:** the old 6-world panel with regression 0.05 rejected correct fixes (→ D028).

## 5. Decisions (full table: `docs/decisions.md`)
- **D001–D013:** environment, models, budget, sandbox, layout, runtime semantics.
- **D014:** H1′ + B4+L.
- **D016/D017/D023:** RepairBench v1 design.
- **D018:** component versioning.
- **D024/D025:** priority ties and selection fix.
- **D026:** ARB v2 + calibration rule.
- **D027:** freeze aliases.
- **D028:** panel = 10 accept worlds, max_regression 0.15.
- **D029:** main study option B, $120 cap.

## 6. Current status and next steps (update this section as work proceeds)
**Spend:** $21.28 of $120 before the main study (s00_07 4.02, s04b 5.94, s08 11.32). The main stage `s09_13_main` cap is $85.

**Main study (option B; config `configs/experiments/main.yaml`; driver `scripts/experiments/main_matrix.py`):**
- **Benchmark:** ARB v2, frozen levels, seed 11, 3 episodes, batch 6. The panel is the 10 accept worlds (D028).
- **Models:** critic Sonnet 5.5, programmer Opus 5.5.
- **Every run is frozen and evaluated on the 15 locked worlds** with no API key. Static baselines cover all 42 variants plus HotpotQA.
- **Matrix:**

  | group | methods | variants | runs |
  |---|---|---|---:|
  | main faults (E1/E2) | agentkarma, raw_history (B4), raw_history_ledger (B4+L), lowest_karma (B9), random (B2) | 27 | 135 |
  | controls | agentkarma, raw_history | 9 | 18 |
  | held-out transfer (E7) | agentkarma, raw_history | 6 | 12 |
  | ablations (E4) | agentkarma_noprobe, trace_only | 9 predefined | 18 |
  | natural (E3) | agentkarma, raw_history | HotpotQA | 2 |

- **Estimates:** about $75 Claude and about 20 GPU-hours for the matrix. Total including the remaining steps is about 24–30 h wall.
- **Outputs:**
  - `experiments/steps/10_controlled_main/` (data/logs);
  - optimization runs in `artifacts/optimization/opt__<method>__arb2_<domain>_<vid>__s11__main/`;
  - checkpoints in `artifacts/checkpoints/`;
  - eval runs in `artifacts/runs/E10main__*`.
- **Resume:** rerun the same driver command. Completed runs are skipped via `summary.json` and the `eval_done.jsonl` keys. A partial run dir must be inspected and renamed `*_INVALID` with an `INVALID.md`.

**After the matrix:**
1. Step 09 report: baseline fidelity matrix. AgentGrad, TRUCE, GRSE/MASkills and BPD-score are not reproduced; mark them NOT RUN with the reason.
2. Step 10 report: paired locked recovery and regression, flag-stratified; localization (first target vs fault component).
3. Step 11: HotpotQA (E3).
4. Step 12: ablations, plus the pair factorial 0/A/B/AB from reference half-repairs (GPU only).
5. Step 13: held-out transfer. Scaling 3/5/10 agents and dev-drift are likely NOT RUN (scope).
6. Step 14: reliability (critic agreement on a sample with the second critic; false blame on controls).
7. Step 15: paper tables and figures.

**Launch log:**
- **2026-12-04 18:48 UTC:** driver launched detached:
  `nohup setsid env PYTHONNOUSERSITE=1 .venv/bin/python scripts/experiments/main_matrix.py --lanes 6 --eval-conc 6 >> experiments/steps/10_controlled_main/logs/driver.log 2>&1 &`
  - Progress: `experiments/steps/10_controlled_main/logs/driver_events.log` (one line per finished optimize/evaluate, plus `[error]` lines).
  - Is it alive? `pgrep -f main_matrix.py`. Resume with the same command.
- **Smoke before launch** (inventory serialization fault, which counts as matrix runs): AgentKarma accepted the edge repair (probe +1.0, panel 0→1.0, $0.23, 1,466 s); B4+L accepted the same edge ($0.31, 1,187 s). Both used 38 worker tasks.

- **Slurm limit:** partition `ws-ia` allows 24 h per job. Job 350514 ends at 23:41 cluster time on 2026-12-04 (19:41 UTC).
  - At 19:00 UTC the driver parent is stopped (and `STOP` touched), so running optimize/evaluate subprocesses can finish.
  - Runs still unfinished when the job ends are moved by the driver to `artifacts/optimization/_interrupted/` (with an INVALID.md) on the next launch and rerun.
  - Evaluations whose key is not in `eval_done.jsonl` are simply redone.
- **To continue in a new job:** start a new code-server job, open a session in `ml8502_project/AgentKarma`, then run:
  `bash scripts/resume_main.sh 6`
  - It starts vLLM if needed, waits for it, removes `STOP` and relaunches the driver detached.
  - Then check progress (`logs/driver_events.log`) and the spend.
- **Progress at 20:45 cluster time on 2026-12-04:** all 42 static ARB evaluations done (healthy locked: inventory 0.87, scheduling 0.93, records 1.00); 6+ optimize runs done; main stage $4.58.
- **Ready but not yet run:**
  - `benchmark_private/repairbench/pair_factorial.py` (step 12 0/A/B/AB, GPU only; run after the matrix);
  - `benchmark_private/analysis/main_analysis.py` (step 10 tables; rerun any time).

### STATE AT JOB END (2026-12-04 19:22 UTC): resume from here
- **Drained cleanly at 19:00 UTC:** no processes in flight and **no partial optimization dirs**.
- **Done:**
  - all 43 static evaluations;
  - **34 of 185 optimizer runs**, all evaluated on locked: the first 7 main-fault variants × 5 methods (one random run still pending), in plan order (`data/main_plan.json`);
  - `data/eval_done.jsonl` has 76 rows.
- **Spend:** main stage $17.22 of $85; **global $38.50 of $120**. That is about $0.45 per run, so about $83 projected for the full matrix; watch the cap and ask the user before exceeding $120.
- **Throughput:** about 15 optimize runs per hour with 6 lanes, so about 10 h remain for the matrix.
- **Next session, in order:**
  1. `bash scripts/resume_main.sh 6`. The user asked to keep the same experiments: do **not** change the matrix or the config.
  2. Re-arm a monitor on `logs/driver_events.log` (grep `[error]|rc=[1-9]|driver done|budget`).
  3. **Known bug to fix:** `benchmark_private/analysis/main_analysis.py` produced an empty per-method table at the interim snapshot, although the method evaluations exist (static rows work). Debug `succ`/`rows` keys (likely the method-run rows or the `_eval_dir` glob). Analysis only; it does not affect runs.
  4. After the matrix: `pair_factorial.py` (step 12) → step reports 09–15 → commit and tag.
- If the Slurm job ends again: the same procedure. Drain about 40 min early (`touch experiments/steps/10_controlled_main/STOP`; new code honors it), save this section, push.

**Before anything costly beyond option B: ask the user.**

## 7. User messages (chronological summary)
1. Initial request: implement the spec. Plan first; never fabricate; preserve failures; get approval before expensive runs; REPORT.md per step.
2. "check again, gpu should be 2… max claude credit can be 50$… use this repo and push code with detailed readme with all commits… add detailed plan."
3. "if u need more claude credit, u can go max 100$. go with one gpu then. for different steps, make commits too."
4. "Please start working. Also make complete benchmark using bigger model like the one which is capable and decide which taks is small for small model." → step 08 pilot ($15) + step 04b.
5. Usage-limit pause, then "continue".
6. "U can do B. Make max amount to 120 dollars then.and complete it" → D029.
7. "How much time for total execution. Also make sure to make a file that i can use to understand above complete history. So if u start new session u can use that file to continue" → this file.
