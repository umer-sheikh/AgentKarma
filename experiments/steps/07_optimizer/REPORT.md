# Step 07 — End-to-end repair loop

**Status:** PASS
**Date (UTC):** 2026-12-03/04
**Owner / run IDs:**
- `opt__agentkarma__inventory_v9d30f5__s11__s07trial3` (**valid**)
- `…s07trial` and `…s07trial2` (INVALID: replay without tools, see step 06 §4.3; trial2 stopped manually)
- checkpoint `02ce6f08984a046d`
- deployment demo `E0deploydemo__frozen__ckpt_02ce6f08984a046d__dev__s11__e31b4983b43f`
**Scientific experiment ID:** E0

## 1. Objective and hypothesis
- **Goal:** rank/select, ledger updates, patch validation on fresh dev panels, checkpoint versions and budget stops; a tiny mock run and an approved real trial.
- **Gate:** complete trace-to-patch loop; the final runner has no Claude; budget exhausted safely.

## 2. Implementation and environment
- **`programming/programmer.py`:** one structured Claude call returns a typed `PatchManifest` (schema-validated; function sources must parse; one retry).
  - The packet holds the target's editable source. For an edge target it also includes the consumer's context builder, so both ends stay compatible.
  - It also holds the ledger row and the critic's evidence and probe suggestions for the target, plus one failing trace digest.
  - Full-scope methods (`trace_only`, `raw_history`) get all components plus traces or capped raw history, and choose the target themselves.
- **`programming/optimizer.py`:** one episode =
  1. run the batch in the sandbox;
  2. critic on failing traces → ledger;
  3. select (`agentkarma` priority | `lowest_karma` | `random` | programmer-chosen);
  4. patch → guard;
  5. `agentkarma` probe pre-screen (matched suffix replay on failing batch tasks → `repair_uplift`; Δ ≤ 0 rejects before acceptance spend);
  6. fresh acceptance panel, paired (same seed), with the accept rule: mean gain ≥ 0.02, paired 90% bootstrap LB ≥ −0.02, regression ≤ 0.05;
  7. commit with incident-edge epoch reset, or archive as rejected; attempts are always recorded.

  Budget exceptions stop the run cleanly. `episodes.jsonl`, `patch_attempts.jsonl` and `summary.json` hold cumulative costs. The class asserts that the locked split never appears in the stream or panel.
- **`programming/selection.py`:** ties broken by stronger harm evidence (more negative provisional mean), then ID (**D024**). Introduced after trial 1 showed an exact tie decided alphabetically.
- **`evaluation/deploy.py`:** `freeze` copies a workspace into `artifacts/checkpoints/<id>/`. `evaluate_checkpoint` runs in the sandbox and asserts that neither `agentkarma.providers.anthropic` nor `anthropic` is imported, before and after.
- **CLI:** `optimize` (with `--dry-run` plan), `matrix --dry-run`, `freeze`, `evaluate --no-critic`.
- **Config:** `configs/experiments/pilot.yaml`: episodes 3, batch 6, ≤4 critic reviews per episode, 3 probe tasks, panel 6, accept rule as above, cost model from step 05.
- **Bug fixes in this step:**
  - (a) tool registry in replays (step 06 §4.3);
  - (b) `patch_attempts` and ledger `patch_uplift` used the *post-commit* versions as "parent" in trial 3, so the record shows the child hash as `parent` and the observation is keyed to the new edge version. The parent snapshot is now taken at episode start (test strengthened).
- **Real trial command** (worker Qwen3-8B; critic and programmer `claude-opus-5-5`; seed 11; run cap $1.35):
  ```bash
  ALLOW_REAL_CLAUDE=1 OPT_MAX_USD=1.35 .venv/bin/agentkarma optimize --method agentkarma --benchmark repairbench --variant v9d30f5 --episodes 2 --tag s07trial3
  .venv/bin/agentkarma freeze --opt-run opt__agentkarma__inventory_v9d30f5__s11__s07trial3 --label s07trial3_final
  env -u ANTHROPIC_API_KEY .venv/bin/agentkarma evaluate --checkpoint 02ce6f08984a046d --benchmark repairbench --variant v9d30f5 --split dev --no-critic --experiment E0deploydemo
  ```

## 3. Tests and validation
| Test / command | Expected | Observed | Status | Log path |
|---|---|---|---|---|
| mock e2e: ledger target = faulty edge, probe Δ=1, panel gain 1, accept, next batch all succeed, final version changed, parent recorded correctly | yes | yes | PASS | `tests/unit/test_optimizer.py` |
| mock: non-helpful patch rejected (probe or panel); network unchanged; both attempts recorded | yes | yes | PASS | same |
| mock: guard rejection recorded as an attempt | yes | yes | PASS | same |
| locked split refused by the optimizer constructor | AssertionError | yes | PASS | same |
| deployment module imports no Anthropic code (fresh interpreter) | False, False | False, False | PASS | same |
| priority tie broken by stronger harm | edge first | yes | PASS | `test_ledger.py::test_priority_tie_broken_by_stronger_harm` |
| real trial finishes within the run cap; cost guard active | ≤ $1.35 | $0.418 | PASS | `logs/s07_trial3.log` |
| frozen evaluation with `ANTHROPIC_API_KEY` removed from the environment | runs | runs (12 tasks) | PASS | `logs/deploy_demo.log` |
| budget stop path | clean stop | `BudgetExceeded`/`LiveCallsDisabled` → `budget_stop` row + summary `budget_exhausted` (code path + guard unit tests); not triggered by the real trial | PASS (code + unit level) | `optimizer.py`, `test_usage_guard.py` |
| `pytest -q` / `ruff check .` | pass / clean | 88 passed / clean | PASS | `logs/pytest.log` |

## 4. Results (measured only)
### 4.1 Valid real trial `s07trial3` (serialization-fault variant, dev stream of 12 tasks, accept panel of 6 fresh worlds)
| episode | batch success | critic reviews | selected target | changed components | probe Δ | panel before → after | gain [90% LB] | regression | outcome |
|---:|---:|---:|---|---|---:|---|---|---:|---|
| 0 | 1/6 | 4 | `edge:retriever_a->integrator` | `edge:retriever_a->integrator` | +0.67 | 0.00 → 0.83 | +0.83 [+0.67] | 0.00 | **accepted** |
| 1 | 6/6 | 0 | (no failures in batch) | — | — | — | — | — | no_failures_in_batch |

- **Accepted patch:** a single line in `harness.py`, `STOCK_FIELDS` += `"pack_size"`. Claude's diagnosis named the contract field list and the downstream `_quote` dependency.
- The patch equals the hidden reference repair (verified evaluator-side).
- Costs: worker 24 task runs + 6 probe replays, 145,924 in / 41,282 out tokens; Claude $0.418 (62,447 in / 9,168 out tokens); wall 423 s.

**Frozen checkpoint `02ce6f08984a046d`, Claude-free deployment demo (dev split, n=12):**
- success **0.917** (11/12), vs 0.083 for the faulty variant in step 04 (scoring v2, benchmark v1.0) and 0.833 for the healthy reference.
- **Not a held-out result:** dev was the optimization stream, and the benchmark changed to v1.1 in between. It demonstrates the deployment path only.

### 4.2 Invalid trials (kept, `artifacts/optimization/*/INVALID.md`)
- `s07trial` (1 episode, $0.461):
  - The ledger tied the faulty edge and the integrator (both blamed 4/4, P=0.75); the alphabetical tie-break chose `agent:integrator`.
  - Claude patched the integrator's context builder to look for alternative pack-size keys, and the probe "rejected" it with Δ=0.
  - Because the probe ran without tools, that rejection is not valid evidence. The selection tie, however, is a real finding and led to D024.
- `s07trial2` (stopped after $0.461): same replay bug.

## 5. Resources
| Resource | Planned cap | Actual | Notes |
|---|---:|---:|---|
| Claude USD, step 07 | ≤ 1.35 per run | 0.418 (valid) + 0.922 (invalid trials) = **1.340** | |
| Cumulative Claude USD (project) | 50 planned / 100 hard | **4.016** | stage `s00_07_smoke` 4.016 / 5.0 |
| Worker task runs | — | valid trial 24 + 6 replays; deployment demo 12 | |
| GPU wall | — | ≈ 7 min (valid trial) | |

## 6. Analysis and paper assets
- **The full loop is now real:** critic evidence → ledger priority → Claude patch → matched probe → fresh-panel acceptance → commit → frozen, Claude-free deployment. It recovered a planted edge fault with the minimal correct edit, on the first attempt, for $0.42.
- **Two design lessons for the main study:**
  1. **Cold-start ties are common**, because every μ is the prior, so the selector initially ranks only by recurrence. Tie-breaking and the probe channel decide early choices. The probe pre-screen is what protects the acceptance budget when the wrong component is chosen.
  2. **Replay correctness gates everything.** A silent replay error produced plausible-looking "rejections". Validation must include tool-using benchmarks, and it now does.
- This is anecdotal (n=1 variant, 1 seed). Comparison against B4 (raw history), B9 and B2 starts at step 08 under approved budgets.

## 7. Decisions, blockers and next step
- **Gate verdict:** PASS. The complete trace-to-patch loop ran on the real system, the final runner has no Claude (import assertion plus a key-less run), and the budget guard bounds runs (the stop path is tested at unit level).
- **Decisions:** D024 (tie-break). Pilot config defaults are recorded in `configs/experiments/pilot.yaml`, not frozen.
- **Budget status:** the setup stage (00–07) used $4.02 of its $5 cap.
- **The dry-run matrix** for the full pilot (4 methods × 4 faulty variants + HotpotQA, 3 episodes, 1 seed) has a **worst case of $48**, above the $8 pilot allocation → reduced design needed. **USER APPROVAL REQUIRED before step 08.**
- **Next command (dry run, no spend):**
  `.venv/bin/agentkarma matrix --config configs/experiments/pilot.yaml --dry-run`

## 8. Artifact index
- `manifest.json`
- `logs/s07_trial.log` (invalid), `logs/s07_trial2.log` (invalid, stopped), `logs/s07_trial3.log` (valid), `logs/deploy_demo.log`, `logs/pytest.log`
- `../../../artifacts/optimization/opt__agentkarma__inventory_v9d30f5__s11__s07trial3/` (config, episodes, patch_attempts, ledger, versions, live_ws, summary)
- `../../../artifacts/checkpoints/02ce6f08984a046d/`
- `../../../artifacts/runs/E0deploydemo__frozen__ckpt_02ce6f08984a046d__dev__s11__e31b4983b43f/`
