# Step 04b: Complete AgentRepairBench v2 (3 domains) and capability calibration

**Status:** PASS (with documented limitations, §6)
**Date (UTC):** 2026-12-04
**Owner / run IDs:**
- domain development: experiments `E0arb2inv`, `E0arb2dev`, `E0arb2rec_*`
- calibration and tiers: `E0cal` (Qwen3-8B and `capable_claude-sonnet-5-5`)
- final dev validation: `E0arb2final`

**Scientific experiment ID:** E0 (benchmark construction; no method was run on v2)
**Decision:** D026 (`docs/decisions.md`). Benchmark card: `docs/benchmark_card.md`.

## 1. Objective and hypothesis
- **User request (2026-12-04):** "make complete benchmark using bigger model like the one which is capable and decide which tasks is small for small model."
- **Goal:** extend the one-domain v1 pilot to the full controlled benchmark of the spec:
  - three domains, each with healthy, sham, single-fault, interacting-pair, multi-repair and held-out-template variants;
  - fixed dev/accept/locked splits;
  - a difficulty level chosen by a capable reference worker (Claude Sonnet 5.5) against the small worker (Qwen3-8B), rather than by hand.
- **Gates:**
  - **(G1)** healthy and sham variants solved by Qwen3-8B on dev;
  - **(G2)** each planted fault lowers success on the worlds where its structural activation flag is on, and leaves flag-off worlds intact;
  - **(G3)** the difficulty level is frozen by the pre-registered rule, with no world filtered by model outcome;
  - **(G4)** fault metadata, gold and tiers remain evaluator-only, and the locked split is unreachable from calibration code.

## 2. Implementation and environment
- **Domains** (`benchmark_private/repairbench/domains/<d>/`: `world.py`, `mutations.py`, `reference_network/`, `DEV_LOG.md`; public tools in `src/agentkarma/benchmarks/repairbench/tools_<d>.py`):
  - **inventory:** a v1 extension with versioned vendor price sheets and 4 difficulty levels.
  - **scheduling:** jobs/resources/downtime notices/due hours → minimum makespan. Exhaustive branch-and-bound reference.
  - **records:** customer master + ledger reconciliation. SQL reference cross-checked by an independent Python path.
  - The domain contract is in `benchmark_private/repairbench/domains/README.md`. Each domain was built by a separate engineering sub-agent against that contract and validated in its own DEV_LOG.
- **Build:** `benchmark_private/repairbench/build_v2.py --domain D --phase cal|dev|final`.
  - Opaque variant ids; revealing-token assertion; world-hash disjointness across splits.
  - Fault manifests, gold and flags are written under `benchmark_private/data/` (gitignored).
- **Loader:** `src/agentkarma/benchmarks/repairbench/v2.py` (`RepairBenchV2`, bench name `arb2_<domain>`).
  - The run digest now includes world content and fault-manifest hashes (`split_content_hash`; `evaluation/runner.py`). This fix came from a finding by the records sub-agent.
- **Evaluator:** `benchmark_private/evaluator_server.py` dispatches `arb2_*` to the domain `world.py`; official metric keys come from `METRIC_KEYS`.
- **Calibration driver:** `scripts/experiments/arb2_calibrate.py run|decide|tiers` over `scripts/experiments/arb2_run.py`.
  - The capable worker is Claude Sonnet 5.5 used as a drop-in worker on the **healthy** network only, on stage `s04b_benchmark` with a per-invocation cap.
  - `EvaluatorClient(allowed_splits=(split,))` makes locked unreachable.
- **Config:** `configs/benchmarks/arb2.yaml` (v2.0): splits, calibration rule, frozen levels.
- **Worker:** Qwen3-8B (vLLM 0.13.0, T=0.2, top_p 0.8, 300 s request timeout). Calibration seeds 11 and 12; dev validation seed 11.
- **Commands:**
  ```bash
  python -I benchmark_private/repairbench/build_v2.py --domain <d> --phase cal
  python scripts/experiments/arb2_calibrate.py run --domain <d>          # Qwen 2 seeds + Sonnet 1 seed per level
  python scripts/experiments/arb2_calibrate.py decide                    # -> tables/calibration.md, frozen levels
  python -I benchmark_private/repairbench/build_v2.py --domain <d> --phase final
  python scripts/experiments/arb2_run.py --domain <d> --split dev --variants all --seeds 11 --experiment E0arb2final --tag final_dev --out data/final_dev_<d>.jsonl
  python scripts/experiments/arb2_calibrate.py tiers --domain <d> --split accept --cap 1.2
  python benchmark_private/analysis/arb2_activation.py                   # -> tables/final_dev_activation.md
  ```

## 3. Tests and validation
| Test / command | Expected | Observed | Status | Log path |
|---|---|---|---|---|
| per-domain unit tests (oracle worker): every fault fails exactly on flag-on worlds, shams never fail, each mutation changes exactly its declared components, reference patch restores them | yes | yes (inventory 47, scheduling, records suites) | PASS | `tests/unit/test_arb2_{inventory,scheduling,records}.py` |
| interacting pairs: each single repair restores success; joint repair needed for neither (AND-type masking) | yes | yes in all 3 domains, with the real 8B worker on flagged dev worlds | PASS | domain `DEV_LOG.md`s |
| multi_repair: alternative repair locations each restore success | yes | yes (8B worker) | PASS | same |
| no revealing tokens in public variant files; split world hashes disjoint | yes | yes | PASS | `build_v2.py` assertions |
| locked split refused by the calibration client | `PermissionError` | `PermissionError` (an attempted locked tiers step in the driver script was refused; no task ran, $0) | PASS | `logs/cal_{records,scheduling}_locked_*.log`, `logs/tiers_records.log` |
| rebuild after the held-out replacement (§4.4) leaves world content unchanged | identical public world files | `sha256sum -c` OK for all 7 inventory world files; only the replaced variant id changed | PASS | §4.4 |
| public variant workspaces pyflakes-clean (no lint-visible fault hints) | 0 findings | 0 findings in 42 files, after the §4.4 fix | PASS | `tests/unit/test_arb2_variant_lint.py` |
| `pytest -q` / `ruff check .` | pass / clean | 227 passed / clean (`artifacts/` now excluded from ruff: archived model-written harness copies) | PASS | `logs/pytest.log` |

## 4. Results (measured only)
### 4.1 Capability calibration (healthy network; 8 calibration worlds per level; Qwen3-8B 2 seeds, Sonnet 5.5 1 seed)
Pre-registered rule: freeze the **largest** level with Qwen3-8B success ≥ 0.75 **and** Sonnet ≥ 0.90.
Tiers per world:
- **T1:** Qwen solves on both seeds;
- **T2:** Sonnet solves, Qwen fails at least once;
- **T3:** Sonnet fails.

| domain | level | Qwen3-8B (runs) | Sonnet 5.5 (runs) | T1 | T2 | T3 | meets rule |
|---|---:|---|---|---:|---:|---:|---|
| inventory | 1 | 1.00 (16) | 1.00 (8) | 8 | 0 | 0 | yes |
| inventory | 2 | 1.00 (16) | 1.00 (8) | 8 | 0 | 0 | yes |
| inventory | 3 | 1.00 (16) | 1.00 (8) | 8 | 0 | 0 | yes |
| inventory | 4 | 1.00 (16) | 1.00 (8) | 8 | 0 | 0 | yes |
| scheduling | 1 | 1.00 (16) | 1.00 (8) | 8 | 0 | 0 | yes |
| scheduling | 2 | 1.00 (16) | 1.00 (8) | 8 | 0 | 0 | yes |
| scheduling | 3 | 0.88 (16) | 1.00 (8) | 7 | 1 | 0 | yes |
| scheduling | 4 | 1.00 (16) | 1.00 (8) | 8 | 0 | 0 | yes |
| records | 1 | 1.00 (16) | 1.00 (8) | 8 | 0 | 0 | yes |
| records | 2 | 1.00 (16) | 1.00 (8) | 8 | 0 | 0 | yes |
| records | 3 | 1.00 (16) | 1.00 (8) | 8 | 0 | 0 | yes |
| records | 4 | 0.62 (16) | 0.88 (8) | 5 | 2 | 1 | **no** |

**Frozen levels:** inventory 4, scheduling 4, records 3 (`configs/benchmarks/arb2.yaml`).
- The scheduling L3 T2 world fails with a schema error on both Qwen seeds.
- One records L4 world (T3) also fails for Sonnet; for Qwen it was a context/infra error.

**Answer to "which tasks are small enough for the small model":** with the deterministic glue in the healthy networks, *every* inventory and scheduling level up to 4, and records up to 3, is small-model-solvable (≥ 0.88). Only records L4 (≈ 32 ledger orders, 6–7 customers, 2–3 decoys) separates the two models: 0.62 vs 0.88. The difficulty of this benchmark is therefore the *planted harness fault*, not the task size.

### 4.2 Tiers on the accept split (healthy network, frozen level; 10 worlds)
| domain | Qwen3-8B (seed 11 / 12) | Sonnet 5.5 | T1 | T2 | T3 |
|---|---|---|---:|---:|---:|
| inventory | 1.00 / 1.00 | 1.00 | 10 | 0 | 0 |
| scheduling | 0.90 / 0.90 | 1.00 | 9 | 1 (`accept_w006`) | 0 |
| records | 0.90 / 0.90 | 1.00 | 9 | 1 (`accept_w000`) | 0 |

- Both T2 worlds fail identically on both Qwen seeds (scheduling: infeasible schedule; records: 2 of 3 rows correct). They are capacity limits of the 8B worker, not harness faults.
- **Consequence for acceptance:** the attainable accept-panel success of a perfectly repaired network is 0.90 in scheduling and records. A T2 world can neither be fixed nor regressed by a correct repair.
- Tier labels are stored evaluator-side (`benchmark_private/data/repairbench/v2/<d>/tiers_accept.json`).
- **Locked tiers were not computed:** the calibration client cannot read locked, by design. They can be computed after the main study from the deploy-path evaluation of the healthy network.

### 4.3 Fault activation on the final dev split (static network, Qwen3-8B seed 11, 20 worlds, frozen level)
Full table: `tables/final_dev_activation.md` (data `data/final_dev_activation.json`).
- "flag on/off" is success on the worlds where the variant's structural activation flag is true/false.
- "non-ok" counts tasks whose final output failed the schema.

| domain | healthy | shams | faults: success on flag-on worlds | faults: success on flag-off worlds |
|---|---|---|---|---|
| inventory | 20/20 | 20/20, 20/20 | **0** on all 11 faults (0/172) | 48/48 |
| scheduling | 20/20 | 20/20, 20/20 | 0 on 10 of 11 faults; `stale_memory_selection` 3/17 (3/153 overall) | 66/67 (`interacting_pair_a` 12/13) |
| records | 20/20 | 20/20, 20/20 | **0** on all 11 faults (0/125) | 95/95 |

Activation counts (flagged worlds dev/accept/locked) range from always-on to sparse:
- **Always on (20/10/15 or near):**
  - inventory: `serialization_drop`, `interacting_pair_b`, `multi_repair`, `heldout_rounding` (20/10/13);
  - scheduling: `context_truncation`.
- **Sparse:**
  - records `wrong_routing_condition` **3/2/2**;
  - records `missing_verification_predicate` 8/**1**/6;
  - records `heldout_boundary` 6/2/7.
- **How faults surface:**
  - Several faults surface as a schema error rather than a wrong answer: scheduling `context_truncation` 20/20, `wrong_routing_condition` 16/20, `heldout_ordering` 13/20; inventory `wrong_field_mapping` 15, `context_truncation` 14, `wrong_routing_condition` 14, `stale_memory_selection` 13.
  - Records faults never do (0 non-ok).

### 4.4 Held-out template replaced (inventory): failure preserved
- **Problem:** the original inventory `heldout_ordering` (v96d587: the integrator ranks quotes by price per pack instead of total cost) was **inert at the frozen level 4**.
  - Its flag was on in 0/20 dev, 0/10 accept and 0/15 locked worlds.
  - Static dev success was 0.90; 2 failures were schema errors on flag-off worlds (run `E0arb2final__static__arb2_inventory_v96d587__dev__s11__9e28a89d3fad`, kept).
- **Cause:** level 4 sets the budget to 1.00–1.08× the optimum, which leaves about one option passing the budget and lead filters, so any re-ordering is masked. This was not visible during development at provisional level 2, where 5/20 dev worlds were flagged.
  - Offline check over the 45 frozen worlds: alternative sort keys (lead time, supplier id, descending total, available packs, no sort) were flagged on ≤ 1/45 worlds.
  - Level 3 would flag only 7/45, so changing the level would not fix it.
- **Fix:** the slot was replaced by **`heldout_rounding`** (vc73a72; new template "rounding": `_quote` computes packs with floor instead of ceil division).
  - Its new flag `floor_packs_changes_outcome` is on in 20/10/13 worlds. Static dev: 0/20 on flag-on worlds, 0 non-ok (run `E0arb2final__static__arb2_inventory_vc73a72__dev__s11__2a201e34bb2f`).
  - **Second correction:** the first version of the edit (`required_units // ps`) removed the only use of `math`, leaving an unused import, a lint-visible hint at the fault location that the healthy network lacks. It was changed to `math.floor(required_units / ps)` (same semantics for positive integers) and rerun. The first run is kept: `data/superseded_heldout_rounding_floordiv_final_dev.jsonl`, run `…vc73a72__dev__s11__aa7b6afd33f4`, also 0/20.
  - A new test, `tests/unit/test_arb2_variant_lint.py`, requires every public variant workspace to be pyflakes-clean.
- **Integrity checks:**
  - Public world files are byte-identical after the rebuild (`sha256sum -c`); the other 13 variants' files are unchanged.
  - The fault-manifest hash, and therefore the inventory run digests, changed.
  - No method has run on v2, so no result is affected. Logged in the inventory `DEV_LOG.md` and the benchmark card.

## 5. Resources
| Resource | Planned cap | Actual | Notes |
|---|---:|---:|---|
| Claude USD, stage `s04b_benchmark` | 8.00 | **5.94** | calibration 4.10 (1,211 calls, Sonnet 5.5 worker); accept tiers 1.76 (420 calls); v1 capable-worker smoke 0.07 |
| Cumulative Claude USD (project) | 50 planned / 100 hard | **21.28** | s00_07 4.02 + s08 11.32 + s04b 5.94 |
| Qwen3-8B task runs on v2 | — | 3,114 tasks across 209 runs | development (all three domains), calibration, final dev, tiers |
| Wall time | — | 11.4 h summed over runs | runs overlapped across domains on the single GPU |
| Disk | — | runs ≈ 865 MB, of which raw payloads 800 MB stay local (gitignored); traces/predictions/results committed | |

## 6. Analysis and paper assets
- **The benchmark now has the full variant design of the spec in three domains.**
  - 42 variant workspaces: 3 healthy, 6 shams and 33 planted faults (18 single, 6 interacting pairs, 3 multi-repair, 6 held-out templates).
  - 45 frozen worlds per domain.
  - Activation is structural and was validated with the real worker. On fault-active worlds, success was 0 for 32 of 33 faults (3/450 tasks overall); on fault-free worlds, 209/210 tasks were solved.
- **Capable-vs-small calibration finding:** on these networks the 8B worker is nearly as good as Sonnet 5.5 at every size tried. The reason is that deterministic glue (joins, arithmetic, validators) does the reasoning-heavy work.
  - So the benchmark isolates **harness repair**: a fault is "hard" because the network is wrong, not because the worker is weak.
  - This supports H1′ (persistent harness edits are the lever) and limits claims about worker-capability interactions.
- **Limitations (must be stated in the paper):**
  1. **Healthy at ceiling on dev** (1.00 everywhere). The accept split has one T2 world in scheduling and records (ceiling 0.90).
  2. **Uneven activation:**
     - records routing (2 locked flagged worlds) and accept-split `missing_verification_predicate` (1 flagged world) give little power;
     - always-on faults leave no flag-off worlds for regression checks.
     - **Analysis must be flag-stratified and paired by world.**
  3. **Symptom visibility varies:** schema errors make some faults easy to see in traces, while silent wrong answers (records) make others hard. This is a natural axis for E2 (localization).
  4. **One stochastic leak:** scheduling `stale_memory_selection` succeeds on 3/17 flagged worlds, because the 8B sometimes orders notices so that the stale writer is bypassed.
  5. **Hand-designed faults by one author;** held-out templates are held out from method development only.
  6. **The held-out replacement** (§4.4) is a post-validation change. It was structural and made before any method ran.
- **Paper assets:** calibration table (§4.1) and activation table (§4.3) as appendix tables; the benchmark card.

## 7. Decisions, blockers and next step
- **Gate verdict:** PASS.
  - **G1:** healthy and shams 20/20 in all domains.
  - **G2:** see §4.3; the one exception is documented.
  - **G3:** levels frozen by the rule; worlds never filtered by outcome.
  - **G4:** locked is refused; private data is gitignored.
- **Decisions:** D026 (design and calibration), applied. The inventory held-out replacement is recorded here and in the card.
- **Open for user approval** (no main-study spend before approval; see `../08_pilot_protocol/REPORT.md` §7):
  - main-study option and caps;
  - Sonnet 5.5 vs Opus 5.5 as critic/programmer;
  - D028 (acceptance panel = all 10 accept worlds, max_regression 0.15);
  - H1′ as the primary hypothesis.
  - **Proposed:** run the main study on ARB v2 (frozen levels) instead of v1.1, with flag-stratified paired analysis. Exclude no variant; report records routing and the always-on faults with their counts.
- **Next:** write `configs/experiments/main.yaml` after approval; steps 09/10.

## 8. Artifact index
- `manifest.json`
- `tables/calibration.md`, `tables/final_dev_activation.md`
- `data/cal_runs_{inventory,scheduling,records}.jsonl`, `data/calibration_table.json`
- `data/final_dev_{inventory,scheduling,records}.jsonl`, `data/final_dev_inventory_heldout_rounding.jsonl`, `data/superseded_heldout_rounding_floordiv_final_dev.jsonl`, `data/final_dev_activation.json`
- `data/tier_runs_{inventory,scheduling,records}_accept.jsonl`
- `logs/` (calibration per domain/level/worker, final dev, tiers, refused locked attempts)
- Run folders: `../../../artifacts/runs/E0cal__*`, `E0arb2final__*`, `E0arb2inv__*`, `E0arb2dev__*`, `E0arb2rec_*__*`
- Private (not committed): `benchmark_private/data/repairbench/v2/<d>/{gold_*.json, fault_manifest.json, tiers_accept.json}`
- Code: `benchmark_private/repairbench/{build_v2.py, domains/}`, `src/agentkarma/benchmarks/repairbench/{v2.py, tools_*.py}`, `scripts/experiments/{arb2_run.py, arb2_calibrate.py}`, `benchmark_private/analysis/arb2_activation.py`
