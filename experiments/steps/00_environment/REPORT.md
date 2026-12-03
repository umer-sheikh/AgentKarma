# Step 00 — Environment and literature audit

**Status:** PASS
**Date (UTC):** 2026-12-03/04
**Owner / run IDs:** `s00_claude_ping` (live Claude check); doctor manifest `manifest.json`
**Scientific experiment ID:** E0

## 1. Objective and hypothesis
- **Question:** can the planned stack (frozen Qwen3-8B on local vLLM + Claude offline critic) run on the
  available hardware under hard spend controls? Does the closest published work already establish
  AgentKarma's contribution?
- **Success criterion (gate):** GPU/model compatibility and budget controls documented and tested; a
  closest-work audit exists with verified sources.
- No preregistered protocol yet (that is step 08).

## 2. Implementation and environment
- **Files created:**
  - `pyproject.toml`, `requirements.lock`, `.gitignore`, `.env.example`
  - `src/agentkarma/{cli,doctor,utils}.py`, `src/agentkarma/providers/{usage,base,anthropic}.py`
  - `configs/{budget,pricing}.yaml`, `configs/models/{critic,worker}.yaml`
  - `scripts/{check_secrets.sh,claude_ping.py}`
  - `docs/{related_work,related_work_partA,related_work_partB,decisions,security}.md`
  - spec imported into `docs/spec/` and `experiments/`.
- **Commands** (working dir `ml8502_project/AgentKarma`, `PYTHONNOUSERSITE=1`):
  ```bash
  ~/.conda/envs/vllm310/bin/python -m venv --system-site-packages .venv
  .venv/bin/pip install -e '.[dev,data]' && .venv/bin/pip install anthropic==0.125.0
  .venv/bin/agentkarma doctor --out experiments/steps/00_environment/manifest.json
  ALLOW_REAL_CLAUDE=1 OPT_MAX_USD=0.05 .venv/bin/python scripts/claude_ping.py --out experiments/steps/00_environment/claude_ping.jsonl
  .venv/bin/pytest -q && .venv/bin/ruff check .
  ```
- **Commits:** `1eb7bda` (spec import), `6198d3f` (bootstrap, doctor, guard), `17f3029` (Claude provider + ping), plus the step-00 docs commit tagged `step00-pass`.
- **Hardware** (from `manifest.json`):
  - host `ws-l2-003`, Ubuntu 24.04.5, kernel 6.12.115;
  - 12 allocated CPUs, 263 GB RAM visible (53 GB allocated by Slurm);
  - **1× NVIDIA RTX 5000 Ada, 32,760 MiB, driver 570.195.03, CC 8.9**.
  - The node itself has only 1 GPU (`scontrol show node ws-l2-003`: `gres/gpu=1`), so the requested 2-GPU setup is not available here. The user approved 1 GPU (D001).
  - `/l` inode quota: 45,904 / 50,000 files.
- **Software:**
  - Python 3.10.19; torch 2.9.0+cu128 (CUDA 12.8, `cuda_available=True`); vLLM 0.13.0; transformers 4.57.6;
  - anthropic 0.125.0 (venv; vLLM env pins 0.71.0, D007); openai 2.15.0; pydantic 2.12.5; networkx 3.4.2; pandas 2.3.3; pyarrow 25.0.1; datasets 4.1.1.
  - Lock: `requirements.lock`.
- **Worker:** `Qwen/Qwen3-8B` @ `b968826d9c46dd6066d109eabc6255188de91218`, downloaded to `/l/users/muhammad.sheikh/agentkarma_models/Qwen3-8B` (5 safetensors shards). Serving is verified in step 01.
- **Critic/programmer:** `claude-opus-5-5`. Blinded second critic: `claude-sonnet-5-5` (D003). Both verified accessible.
- **Datasets:** none used in this step.

## 3. Tests and validation
| Test / command | Expected | Observed | Status | Log path |
|---|---|---|---|---|
| `pytest -q` (guard + doctor tests; 26 total incl. step-01 runtime tests at time of report) | all pass | 26 passed | PASS | `logs/pytest.log` |
| `ruff check .` | clean | All checks passed | PASS | `logs/ruff.log` |
| CostGuard refuses when `ALLOW_REAL_CLAUDE!=1` / `OPT_MAX_USD=0` / unknown model | refuse | refused (unit tests) | PASS | `tests/unit/test_usage_guard.py` |
| CostGuard run/stage/global caps persist across processes | refuse at cap | refused at each cap | PASS | same |
| doctor manifest has no secret values | only present/absent | `ANTHROPIC_API_KEY: present`, no key text | PASS | `tests/unit/test_doctor.py` |
| Sandbox primitive `unshare -rnm` blocks network | `NET_BLOCKED` | `NET_BLOCKED` | PASS | `manifest.json` → `sandbox` |
| tmpfs over `benchmark_private/` inside namespace hides files | file not found | not found | PASS | manual check (D006) |
| podman usable | usable | **not usable**: `/run/user/2729` missing; `crun` OCI runtime not found | FAIL (non-blocking) | `manifest.json` |
| Claude ping: both pinned models return schema-valid JSON | `{"ok":true,"sum":42}` | correct for both | PASS | `claude_ping.jsonl`, `logs/claude_ping.log` |

## 4. Results (measured only)
| Metric | Value | Unit | Numerator / denominator | CI | Run ID / raw data |
|---|---:|---|---|---|---|
| Claude models accessible | 2 | models | 2/2 | N/A | `claude_ping.jsonl` |
| Opus 5.5 ping latency | 2602.6 | ms | 1 call | N/A | same |
| Sonnet 5.5 ping latency | 1546.6 | ms | 1 call | N/A | same |
| Claude spend this step | 0.001974 | USD | 2 calls (508 in / 30 out tokens) | N/A | `artifacts/cost_ledger.jsonl` |
| Papers/artifacts audited from official sources | 15 | items | 15/15 opened | N/A | `docs/related_work*.md` |

No mock data in this step.

## 5. Resources
| Resource | Planned cap | Actual | Notes |
|---|---:|---:|---|
| Worker input/output tokens | 0 | 0 | |
| Critic input/output/cache tokens | — | 508 / 30 / 0 | ping only |
| Task runs / probes / patches | 0 | 0 | |
| API estimated USD | $0.05 (run cap) | $0.001974 | prices: `configs/pricing.yaml` (claude-api reference table cached 2026-11-03; recorded 2026-12-04) |
| GPU hours / wall time | 0 | 0 | model download 8 min 38 s |

## 6. Analysis and paper assets
- **Literature result (`docs/related_work.md`):**
  - No audited work establishes a versioned, intervention-calibrated, longitudinal component + edge ledger used to allocate a persistent repair budget (elements 4 + 5).
  - Trace reading, signed node/edge credit, counterfactual replay and validated persistent patches each have strong precedent: BPD, AgentGrad, DoVer, MASkills, GRSE and Meta-Harness respectively. They must not be claimed as novel.
- **Largest risk:** Meta-Harness Table 3 (raw traces beat scores + summaries: median 50.0 vs 34.9) directly contests the claim that a compressed ledger beats raw-history search. A revised primary hypothesis H1′ and a new **B4+L** ablation (Meta-Harness-style search given the ledger as a read-only file) are proposed (`docs/related_work.md` §3; D014, pending user review).
- **Benchmarks:** HotpotQA official host unreachable → HF mirror fallback (D013). MARBLE database scenario needs Docker Compose, which is unusable on this node → expected BLOCKED (confirm in step 03).
- **Paper assets:** citation corrections table (`docs/related_work.md` §1) for the manuscript's references; comparison matrix §2 replaces the draft's preliminary matrix.

## 7. Decisions, blockers and next step
- **Gate verdict:** PASS. The hardware runs the BF16 worker (verified in step 01), budget controls are implemented and tested, and the audit is complete with verified sources.
- **Decisions made without explicit user guidance:** D002, D003 (Opus 5.5 critic), D005–D007, D010–D013 in `docs/decisions.md`.
- **Known issues:**
  - Podman unusable, so the sandbox is namespace-based (D006).
  - No second GPU.
  - Pricing comes from a cached reference table, not billing; reconcile with the Console.
  - Bandit/BO allocation literature not audited (Risk 3).
- **Cannot be claimed:** novelty of graph scoring, replay probes or persistent patching per se.
- **Next:** step 01 (runtime + real Qwen smoke); no approval needed.

## 8. Artifact index
- `manifest.json`: doctor output (hardware, packages, sandbox, git, credential presence, budget controls)
- `claude_ping.jsonl`: raw live Claude check
- `logs/`: `doctor.log`, `claude_ping.log`, `pytest.log`, `ruff.log`
- `../../../docs/related_work.md` (+ part A/B), `../../../docs/decisions.md`, `../../../docs/security.md`
- `../../../artifacts/cost_ledger.jsonl`: every Claude call with usage and USD
