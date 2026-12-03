# Step 06 — Interventions and safe persistent programming

**Status:** PASS (after a replay bug was found and fixed; the invalid first run is preserved)
**Date (UTC):** 2026-12-03/04
**Owner / run IDs:** probe experiment `s06_probe` (valid: `data/`; invalid first attempt: `data_INVALID_replay_without_tools/`); ledger `artifacts/ledgers/step06_probes.sqlite`
**Scientific experiment ID:** E0 / E5 (first real-worker probes)

## 1. Objective and hypothesis
- **Goal:** feasible no-op, single and pair probes with cost accounting; a restricted typed patch grammar;
  an isolated sandbox for model-written code; contract checks; rollback.
- **Gate:** the four matched conditions work; the sandbox cannot see labels or secrets; invalid patches are rejected.

## 2. Implementation and environment
- **`programming/sandbox.py` + `harness_server.py`:**
  - Candidate workspaces run in a subprocess under `unshare -rnm`: no network; tmpfs over the repo, `~/Downloads`, `~/.ssh`, `~/.claude`, `~/.config`, `~/.cache` and `/l/users/<user>`; empty environment; RLIMIT_AS 1 GB / CPU 120 s / 64 files / 10 MB file size; 10 s per-call timeout.
  - The stdlib-only server runs on the resolved base interpreter, since the venv lives under the hidden repo.
  - **Probes, optimizer runs and frozen evaluations all use it by default.**
- **`programming/patch_schema.py`:** typed ops `replace_text | replace_function | add_function | set_agent_field | set_edge_field | add_file(skills)`, operator class, expected parent hashes.
- **`programming/guard.py`:**
  - editable-file allowlist; no traversal;
  - stdlib import allowlist; forbidden builtins, dunders, `while` and `global`;
  - frozen topology, entry/terminal, feedback rounds, worker budget and tools; no call-cap or max-token increases;
  - record-id-like literals rejected.
- **`programming/versioning.py`:** atomic apply into a copy; changed-component diff; content-addressed `VersionStore` (accepted and rejected archived); exact rollback.
- **`runtime/replay.py` fix:** the replay and probe APIs now **carry the benchmark tool registry** and raise if the original trace used tools the replay lacks (§4.3).
- **Experiment:** `scripts/experiments/probe_demo.py`.
  - RepairBench dev worlds w000–w003 of two faulty variants, K=2, seeds 2000+k, worker Qwen3-8B (T=0.2), harness in the sandbox. Ops are engineer-written, feasible (no answers) and mirror diagnoses the step-05 critic proposed.
  - **serialization-fault variant, pair probe:** A = restore `pack_size` in the stock contract (edge retriever_a→integrator); B = "neutral" integrator prompt wording change.
  - **truncation-fault variant, single probe:** raise the integrator row budget (context policy).
- **Commands:**
  ```bash
  .venv/bin/pytest -q tests/unit/test_sandbox_patch.py tests/unit/test_replay.py
  .venv/bin/python scripts/experiments/probe_demo.py --worlds 4 --k 2 --concurrency 8
  ```

## 3. Tests and validation
| Test / command | Expected | Observed | Status | Log path |
|---|---|---|---|---|
| adversarial sandbox (guard bypassed): read `.env`, locked gold, `~/.ssh/id_rsa`, another project's `.env`, model dir | all denied | all denied | PASS | `tests/unit/test_sandbox_patch.py` |
| sandbox: outbound network / write into repo / credential env vars | blocked / denied / none | yes | PASS | same |
| sandbox: infinite loop | killed by timeout | killed (process exited) | PASS | same |
| guard rejects: traversal, absolute path, non-editable file, `import os`, `open`, `while`, dunder, answer-like id in a skill | reject | reject (8 cases) | PASS | same |
| guard rejects: new edge, tool permission increase, call-cap increase, worker-budget change | reject | reject | PASS | same |
| reference-like repair changes only `edge:retriever_a->integrator`; stale parent hash / stale parent version refused | yes | yes | PASS | same |
| atomicity: failing second op leaves the parent byte-identical | yes | yes | PASS | same |
| commit, then rollback restores every file byte-identically; history archived | yes | yes | PASS | same |
| pair probe through the sandbox: 4 conditions in order; contrast computed | yes | yes | PASS | same |
| replay with tools reuses recordings (0 live, 0 mismatch) and **refuses to run without the tool registry** | yes | yes | PASS | `test_replay.py::test_replay_with_tools_reuses_recordings_and_requires_registry` |
| **Real worker:** prefix identical / hash-mismatch fallbacks (valid run) | 48/48 / 0 | 48/48 / 0 | PASS | `data/probe_records.jsonl` |
| `pytest -q` / `ruff check .` | pass / clean | 88 passed / clean | PASS | `logs/pytest.log` |

## 4. Results (measured only)
### 4.1 Matched probes with the real worker (`data/probe_effects.csv`; per-replicate rows in `data/probe_records.jsonl`; CIs: world-cluster bootstrap, n=4 worlds × K=2)
| fault variant | condition | op | replays | success | Δ vs matched no-op [95% CI] |
|---|---|---|---:|---:|---|
| serialization (edge) | 0 | no-op | 8 | 0.50 | — |
| serialization (edge) | A | restore `pack_size` on the stock contract | 8 | **1.00** | **+0.50** [0.00, 1.00] |
| serialization (edge) | B | "neutral" integrator wording | 8 | 0.25 | **−0.25** [−0.75, 0.00] |
| serialization (edge) | AB | A + B | 8 | 1.00 | +0.50 [0.00, 1.00] |
| truncation (integrator context) | intervention | raise row budget 3 → 40 | 8 | **1.00** | **+0.50** [0.00, 1.00] |
| truncation (integrator context) | no-op | — | 8 | 0.50 | — |

- **Interaction contrast** J = R_AB − R_A − R_B + R_0: mean **+0.25** [0.00, 0.75] over 8 replicates (`data/interaction.csv`). It comes entirely from world w000: B alone flips 1 → 0 in both replicates, but not when A is applied.
- Per world, the repairs fixed exactly the failing worlds and left the passing worlds passing:
  - truncation: w002 and w003 0 → 1; w000 and w001 stay 1;
  - serialization A: w001 and w002 0 → 1; w000 stays 1.
- **Noise:** w003 (serialization) failed in the original run (seed 11) but succeeded in all its no-op replays (seeds 2000–2001). The matched no-op arm, not the original run, is the baseline.
- **Cost:** 104 live worker calls vs 480 served from recordings; 115,844 live tokens for 48 replays (≈2.2 live calls per replay instead of ≈12 for a full rerun).

### 4.2 Ledger update
Probe deltas were recorded as `repair_uplift` observations (one per task per probe) in `artifacts/ledgers/step06_probes.sqlite`.

### 4.3 Bug found and fixed (first run INVALID, preserved)
- The first probe run scored 0 for every condition, with ≈6 live calls per replay. `replay()` and `ProbeHarness` did not pass the benchmark **tool registry**, so the replayed agents had no tools. Their requests no longer matched the recordings, everything re-ran live without data, and agents fabricated record IDs (`S-205`, `R-104`).
- The step-02 tests and the HotpotQA experiment did not catch it because they use no tools.
- **Fix:** replay takes `tools`, refuses to run if the original used tools the registry lacks, plus a regression test.
- **Preserved:** `data_INVALID_replay_without_tools/` and `logs/probe_demo_INVALID_replay_without_tools.log`.
- **Process error:** the ledger file derived from the invalid run was deleted while resetting for the rerun. Its content is fully derivable from the preserved raw probe records, but the deletion is disclosed here.
- **Also affected:** the first step-07 trial (`s07trial`) and the stopped `s07trial2` made probe-based decisions with the same bug. Both are marked `INVALID.md` (step 07 report).

## 5. Resources
| Resource | Planned cap | Actual | Notes |
|---|---:|---:|---|
| Worker | — | valid run: 8 original tasks + 48 replays, 115,844 live tokens; wall ≈ 5 min at concurrency 8. Invalid first run: 1,460 s sequential | |
| Critic / Claude | 0 | 0 | engineer-written ops |
| GPU hours | — | ≈0.5 | |

## 6. Analysis and paper assets
- **Matched suffix replay is a cheap, sharp instrument once replay fidelity is correct.** A feasible edge repair and a feasible context repair each turned all failing worlds into successes, without disturbing passing ones. Probes cost about 2 live calls instead of a full 12-call rerun.
- **"Neutral" edits are not neutral for an 8B worker.** A one-word prompt change hurt in one world, and only when the upstream fault was present. This yields a non-zero interaction contrast and supports the spec's requirement for matched sham controls and fresh-panel validation of every edit, including "harmless" ones. Pilot evidence only (n=4 worlds).
- The adversarial sandbox test and the guard suite are paper-appendix material (security of model-written harness code).
- **Lesson:** replay correctness must be checked on a benchmark *with tools*. The new guard makes a silent repeat of this bug impossible.

## 7. Decisions, blockers and next step
- **Gate verdict:** PASS. The four matched conditions work on the real worker (valid run), the sandbox cannot see labels or secrets (adversarial test), and invalid patches are rejected (guard suite).
- **Decision:** D006 implemented (namespace sandbox); replays must carry the tool registry (fix in this step).
- **Cannot claim:** effect sizes (n=4 worlds); that J>0 generalises.
- **Next:** step 07 (optimizer loop; valid trial `s07trial3`).

## 8. Artifact index
- `manifest.json`
- `data/probe_records.jsonl`, `data/probe_effects.csv`, `data/interaction.csv`, `data/probe_meta.json` (valid)
- `data_INVALID_replay_without_tools/` (invalid first run, preserved)
- `logs/probe_demo.log`, `logs/probe_demo_INVALID_replay_without_tools.log`, `logs/pytest.log`
- Code: `src/agentkarma/programming/{sandbox,harness_server,patch_schema,guard,versioning}.py`, `src/agentkarma/runtime/replay.py`, `tests/unit/test_sandbox_patch.py`
