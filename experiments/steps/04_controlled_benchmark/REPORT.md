# Step 04 — AgentRepairBench generator (inventory pilot)

**Status:** PASS (pilot domain). Scheduling/records domains, sham and interacting-pair variants: NOT RUN (planned)
**Date (UTC):** 2026-12-03
**Owner / run IDs:** final pilot iteration 5 (B0, dev, seed 11), one run per variant:
- `E0pilot__static__inventory_<vid>__dev__s11__{d9a049dcd07c, bd0deacfc884, d09f88c459bc, 670402c54d3d, e37147f7d858}`
- B1: `E0pilot__single__inventory_v75cefd__dev__s11__37ab037c7fab` (re-scored v2)
- Earlier iterations are kept (§4.3).
**Scientific experiment ID:** E0

## 1. Objective and hypothesis
- **Goal:** a controlled benchmark of persistent executable faults in an editable 5-role harness, with
  deterministic independent scoring, healthy controls and hidden fault metadata.
- **Gate:** reference tests pass; mutation activation verified on dev; healthy controls present; no leakage.

## 2. Implementation and environment
- **Public:**
  - `src/agentkarma/benchmarks/repairbench/{inventory_tools.py, adapter.py}`: tools, adapter, per-task tool state.
  - `configs/networks/repairbench/single_agent/`: B1.
  - Variant workspaces `data/repairbench/inventory/variants/<opaque>/`; manifest `data/manifests/repairbench_inventory.json`.
- **Private (evaluator-only):**
  - `benchmark_private/repairbench/inventory_world.py`: generator, enumeration solver, activation flags, scorer v2.
  - `mutations.py`: 4 mutations + healthy control; exact single-occurrence edits; reference patches.
  - `build.py`: variants, worlds, gold, fault manifest.
  - `reference_networks/inventory/`: the healthy network. Its first version was committed in `952dc74` before any mutation code existed.
  - Analysis scripts `benchmark_private/analysis/`.
  - The evaluator server gained `repairbench_inventory` scoring.
- **Runtime changes made in this step (generic, all methods):**
  - Component versions now hash each harness function **with its transitive top-level dependencies** (constants, helpers). Without this, a fault in a shared constant would not change any component version, and ledger version resets would miss it.
  - Guided decoding uses one tool-call branch **per tool with that tool's own argument schema**.
  - Output validators receive the agent's inbox.
  - `runner.py` generalised to benchmark-specific primary metrics.
  - Re-scoring tool `scripts/analysis/rescore_run.py` (keeps originals).
- **Commands:**
  ```bash
  .venv/bin/agentkarma prepare --benchmark repairbench      # runs benchmark_private/repairbench/build.py out of process
  .venv/bin/agentkarma run --method static --benchmark repairbench --split dev --seed 11 --experiment E0pilot --concurrency 12
  .venv/bin/agentkarma run --method single --benchmark repairbench --split dev --seed 11 --experiment E0pilot --variant v75cefd
  .venv/bin/python scripts/analysis/rescore_run.py <runs> --tag v2
  .venv/bin/python -I benchmark_private/analysis/repairbench_activation.py --split dev --experiment E0pilot --method static --out benchmark_private/data/repairbench/inventory/analysis
  .venv/bin/python -I benchmark_private/analysis/repairbench_pilot_assets.py --csv <activation csv> --single-csv <csv> --out experiments/steps/04_controlled_benchmark
  ```
- **Hashes:**
  - dev worlds `89d8399c12c7…` (gold `009d3ddf2f04…`), accept `b84fbb6fded9…` (`e592d173e04e…`), locked `afb321ee5f52…` (`dc81804288bb…`)
  - fault manifest `a6cde2aedcac…`
  - Full values in `manifest.json` and `data/manifests/repairbench_inventory.json`.
- **Worker:** Qwen3-8B @ b968826, T=0.2, top_p 0.8, top_k 20, seed 11, concurrency 12. **No Claude.**
- **Counts:** 1 domain × (4 faulty + 1 healthy) × 12 dev / 6 accept / 12 locked worlds = **150 system-task pairs**. Only dev was executed. Accept and locked are untouched.

## 3. Tests and validation
| Test / command | Expected | Observed | Status | Log path |
|---|---|---|---|---|
| reference solver on a hand-built world (ceil packs, stock exclusion, lead and allowed filters) | hand values | exact | PASS | `tests/unit/test_repairbench.py` |
| scorer cases: optimal, infeasible lead, feasible-not-optimal (cost gap), invalid product, under-supply, misdeclared cost, malformed | as designed | as designed | PASS | same |
| generator deterministic per seed; every world has a feasible optimum | yes | yes (30 seeds) | PASS | same |
| each mutation changes **exactly** its declared components' versions; reference patch restores them (5 variants) | exact | exact | PASS | same (parametrised) |
| deterministic activation of each fault's code path (contract output, adapter prices, integrator context rows, verifier prompt) | differs from healthy | differs | PASS | same |
| built benchmark: 5 opaque ids, 30 disjoint worlds, 150 tasks; no revealing tokens in variant code; no labels in public world files | yes | yes | PASS | same |
| adapter: public task = {request, supplier_ids, product_ids}; tools work and are role-scoped | yes | yes | PASS | same |
| constant used by one contract changes only that edge's version | `{edge:a->join}` | yes | PASS | `test_runtime.py::test_constant_dependency_changes_only_users` |
| `pytest -q` / `ruff check .` | pass / clean | 53 passed / 1 unused-import lint error in a private analysis script at first commit, fixed in the follow-up commit (now clean) | PASS | `logs/pytest.log` |
| **activation on dev with the live worker (iteration 5)** | faulty < healthy, conditional on flags | see §4 | PASS | `tables/pilot_dev_by_fault.md` |

## 4. Results (measured only)
### 4.1 Final pilot (iteration 5, scoring v2, dev, n=12 worlds per row)
| condition | faulty component | worlds | success [95% Wilson] | feasible | success when activation flag on | flag off |
|---|---|---:|---|---:|---:|---:|
| B0 · healthy | — | 12 | 0.833 [0.552, 0.953] | 0.833 | — | — |
| B0 · serialization_drop | edge retriever_a→integrator | 12 | 0.083 [0.015, 0.354] | 0.083 | 1/12 | — |
| B0 · wrong_field_mapping | agent retriever_b (tool adapter) | 12 | 0.000 [0.000, 0.243] | 0.583 | 0/12 (declared cost always wrong) | — |
| B0 · context_truncation | agent integrator (context policy) | 12 | 0.333 [0.138, 0.609] | 0.500 | 0/8 | 4/4 |
| B0 · missing_verification_predicate | agent verifier (predicate) | 12 | 0.417 [0.193, 0.680] | 0.417 | 0/7 | 5/5 |
| B1 · single agent (same tools, no glue) | — | 12 | 0.167 [0.047, 0.448] | 0.167 | — | — |

(The `flag on/off` columns in `tables/pilot_dev_by_fault.md` for wrong_field_mapping use the older choice-change flag, 0/1 and 0/11. The manifest flag is now `list_cost_differs`, which is always on.)

- Failure reasons, healthy (evaluator-only analysis): 2/12 tasks where the verifier's deterministic validator rejected two selections, so no order was produced (`not_a_stock_feasible_option`).
- Failure reasons, faulty variants:
  - serialization: wrong pack counts 7, no valid option 4;
  - field mapping: misdeclared cost 7, rejected/none 5;
  - truncation: none 6, not cheapest 2;
  - verifier: lead-time violation 7.

### 4.2 Figures and tables
- `figures/pilot_dev_by_fault.{pdf,svg,png}`: success per planted fault vs healthy and B1 (Wilson CIs). Source: `tables/pilot_dev_by_fault.csv`.
- `figures/inventory_workflow.{dot,pdf,png}`: schematic of the 5-role workflow with typed edge contracts.

### 4.3 Pilot iteration history (all runs preserved in `artifacts/runs/E0pilot__*inventory*`)
| iter | change to the healthy reference / scoring (before any optimization method was run) | healthy success | outcome |
|---|---|---:|---|
| 1 | initial harness | 0/12 | **harness bug:** context builders did not show tool argument specs; the planner kept calling `inspect_constraints` with arguments and exhausted its call cap. 60/60 tasks non-ok |
| 2 | tool specs rendered in context + per-tool guided argument schemas (runtime) | 4/12 | dominant failure: Qwen pack arithmetic (`wrong_pack_count`) masked two faults |
| 3 | integrator receives joined quotes with deterministic packs/cost glue | 5/12 | dominant failure: LLM mis-sorting options and keeping infeasible ones; the planner omitted products once |
| 4 | glue also sorts by cost and flags `enough_stock` | 9/12 | wrong_field_mapping looked inert: wrong list prices kept the same ranking, and the scorer recomputed true cost → **scoring v2** (declared cost must be correct) + corrected activation flag; re-scored saved predictions, no re-execution |
| 5 | verifier gets a deterministic predicate validator (with inbox); mutation removes the lead-time predicate from code + prompt | **10/12** | all four faults activate (table 4.1) |

Iteration-4 v2 re-scores: `task_results.rescored_v2.jsonl` and `metrics.rescored_v2.csv` in each run dir; log `logs/rescore_v2.log`.

## 5. Resources
| Resource | Planned cap | Actual | Notes |
|---|---:|---:|---|
| Worker task runs | — | 5 iterations × 60 dev tasks + 12 B1 + 4 debug = 316 | |
| Worker tokens | — | per-task values in each `task_results.jsonl` (≈12 calls/task for B0) | |
| Critic tokens / USD | 0 | 0 | |
| GPU wall time | — | ≈ 5 × 4.5 min | concurrency 12 |

## 6. Analysis and paper assets
- **Gate result:**
  - Healthy B0 is 0.83, neither floor nor ceiling.
  - Every planted fault reduces success. Where an activation flag exists, the failures concentrate on flag-on worlds: truncation 0/8 vs 4/4, verifier 0/7 vs 5/5. This makes the faults persistent and attributable, which is what E1/E2 need.
- **The pilot shaped the benchmark.** Iterations 2–3 show that, without deterministic glue, an 8B worker's own arithmetic and sorting errors dominate and hide the planted faults.
  - The final healthy network keeps the LLM responsible for planning, retrieval/copying, option assembly and selection, while code does arithmetic, joining and predicate checks.
  - This is a design choice, disclosed in the benchmark card, and it affects how B0 vs B1 can be interpreted.
- **Scoring v2 was introduced after seeing pilot predictions, before any optimizer exists.** It is principled (an order must declare its true cost), documented and applied to all variants by re-scoring saved predictions. It is frozen from here on; any further change requires a protocol entry.
- **B1 (0.17)** is far below healthy B0 (0.83) on this task. This reflects the workflow's glue and structure, not "collaboration" per se.
- **Candidate paper assets:** benchmark card, fault-family table, `pilot_dev_by_fault` figure (pilot, n=12, not headline), workflow schematic.

## 7. Decisions, blockers and next step
- **Gate verdict:** PASS for the inventory pilot.
- **Decisions without explicit user guidance:**
  - D016: deterministic glue in the healthy integrator and verifier.
  - D017: scoring v2.
  - D018: component versions include transitive dependencies.
  - D019: faults referred to by family in public reports; opaque-ID mapping evaluator-only until the freeze.
- **Not done (planned, per spec §4):** scheduling and records domains; sham / plausible-irrelevant variants; two interacting faults (E5); multiple-valid-repair cases; transfer templates. To be built before the main study (step 10), with sizes decided at step 08 from the budget.
- **Cannot claim:** realism of fault distribution; pilot n=12 per variant gives wide CIs.
- **Next:** step 05, critic + ledger. Mock-first; then ≤ $1.5 real critic validity check on ~30 dev traces (within the approved $3 smoke stage).

## 8. Artifact index
- `manifest.json`
- `tables/pilot_dev_by_fault.{md,csv}`
- `figures/pilot_dev_by_fault.*`, `figures/inventory_workflow.*`
- `logs/b0_dev.log` (iter 1), `logs/b0_b1_dev_iter2.log`, `logs/b0_dev_iter3.log`, `logs/b0_dev_iter4.log`, `logs/b0_dev_iter5.log`, `logs/rescore_v2.log`, `logs/pytest.log`
- `../../../docs/benchmark_card.md`, `../../../data/manifests/repairbench_inventory.json`
- Raw runs: `../../../artifacts/runs/E0pilot__{static,single}__inventory_*__dev__s11__*/`
