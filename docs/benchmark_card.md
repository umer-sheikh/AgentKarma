# Benchmark card: AgentRepairBench v2 (`arb2`, 3 domains)

**Status:** complete (step 04b, 2026-12-04); D026. The v1 inventory pilot (`pilot-v1`/v1.1) used in steps 04–08 is documented in the appendix and remains frozen for the pilot's reproducibility.
**Purpose:** persistent, executable faults in an *editable* multi-agent harness, with hidden fault metadata, deterministic reference solvers and structural activation flags. This lets fault localization, repair, recovery, healthy regression and transfer be measured separately from terminal accuracy. It complements MAST/AEGIS (labelled traces; per-run output corruptions) and natural benchmarks (HotpotQA, MARBLE). **No "first benchmark" claim** (`docs/related_work.md`).

## Shared design
- **Topology:** 5 agents per domain (planner, retriever_a, retriever_b, integrator, verifier_finalizer).
  - The edge set is fixed per domain and includes conditional routes.
  - Each agent has a prompt, a context builder, a tool adapter, an optional memory writer/reader, an output contract and deterministic glue.
  - Worker: frozen Qwen3-8B (vLLM, T=0.2, top_p 0.8).
- **Information split:** the world reaches agents **only through tools**; the public task holds only the request text and id lists. Tools are public modules: `src/agentkarma/benchmarks/repairbench/tools_<domain>.py`.
- **Evaluator-only code** (`benchmark_private/repairbench/domains/<d>/world.py`, stdlib only, loaded by the evaluator under `python -I`): generator `gen_world(seed, world_id, level)`, exhaustive/SQL reference `solve`, `score`, and `activation_flags`.
  - Activation flags are computed by simulating the network's deterministic glue under each fault's semantics. They are structural and never derived from model outcomes.
- **Worlds are never filtered by any method's or model's performance**; rejection is structural only (infeasible, duplicate ids, too many candidate levels).
- **Variant IDs:** published as opaque IDs (`v` + 6 hex of `sha256("akrb2-<domain>:<name>")`).
  - The build asserts that no variant file contains revealing tokens (fault, bug, mutat, inject, wrong, drop, broken, healthy, sham, truncat, stale, heldout).
  - Fault manifests, reference patches, gold answers, flags and tier labels live only in `benchmark_private/data/repairbench/v2/<d>/` (gitignored).
- **Paired design:** within a split, every variant runs on the same worlds; splits are disjoint by world-content hash.
  - The run digest includes the public-world and fault-manifest hashes plus the level (`RepairBenchV2.split_content_hash`).

## Variants per domain (14)
| group | variants | purpose |
|---|---|---|
| control | `healthy` | false-positive / regression control |
| shams | `sham_refactor` (behaviour-identical code rewrite), `sham_prompt` (equivalent rewording) | plausible-irrelevant edits; must score as healthy |
| single faults (main) | `serialization_drop`, `wrong_field_mapping`, `context_truncation`, `stale_memory_selection`, `missing_verification_predicate`, `wrong_routing_condition` | one fault per MAST-aligned family; node or edge |
| interacting pairs | `interacting_pair_a`, `interacting_pair_b` | two co-planted faults with AND-type masking: each single repair alone restores success on flagged worlds (verified with the 8B worker, see DEV_LOGs) |
| multiple valid repairs | `multi_repair` | ≥2 accepted repair locations (e.g. producer-side or consumer-side normalization) |
| held-out templates | `heldout_boundary`, `heldout_ordering` (inventory: `heldout_rounding`) | fault templates never used in method development, for transfer (boundary comparisons; sort keys / rounding) |

Per-domain planted components (from the private fault manifests; the table is safe to publish after the locked evaluation):

**inventory:** single-supplier purchase at minimum cost under budget, lead time, stock and **versioned vendor price sheets**. The answer is supplier, product, packs, declared total and proof ids. Success = feasible ∧ optimal ∧ declared cost correct.

| variant | kind | component(s) | planted change |
|---|---|---|---|
| serialization_drop | edge | retriever_a→integrator | `pack_size` dropped from the stock contract |
| wrong_field_mapping | node | retriever_b | vendor adapter maps list price instead of contract price |
| context_truncation | node | integrator | integrator sees only the first 3 stock rows |
| stale_memory_selection | node | retriever_b | price-book memory writer selects the earliest effective date |
| missing_verification_predicate | node | verifier_finalizer | lead-time check removed (prompt + validator) |
| wrong_routing_condition | edge | integrator→verifier_finalizer | option-list route capped at #suppliers instead of #suppliers×#products |
| interacting_pair_a | pair | integrator + verifier_finalizer | quote marks every option in-stock ∧ verifier loses packs≤available |
| interacting_pair_b | pair | retriever_b + edge retriever_b→integrator | memory keyed by record id ∧ contract drops prices |
| multi_repair | edge | planner→integrator | units emitted as `quantity`, read as `required_units` (fix either side) |
| heldout_boundary | node | verifier_finalizer | lead time == max rejected (strict bound) |
| heldout_rounding | node | integrator | packs computed with floor instead of ceil division (orders fall short of the required units) |

**scheduling:** assign jobs (durations, release hours, eligible resources, predecessors, shift windows, downtime notices where the latest-issued notice is in force, due hours) to resources and minimize makespan. Every optimal schedule is accepted; the exhaustive branch-and-bound reference is used.

| variant | kind | component(s) | planted change |
|---|---|---|---|
| serialization_drop | edge | retriever_a→integrator | `release` dropped from the job contract |
| wrong_field_mapping | node | retriever_a | `estimate_hours` mapped to duration |
| context_truncation | node | integrator | job-row budget 30 → 5 |
| stale_memory_selection | node | retriever_b | downtime memory keeps the earliest-issued notice |
| missing_verification_predicate | node | verifier_finalizer | due-hour overrun no longer reported |
| wrong_routing_condition | edge | planner→integrator | plan route bound 12 → 3 dependencies |
| interacting_pair_a | pair | edge integrator→verifier + verifier | span written as makespan ∧ verifier trusts option makespan |
| interacting_pair_b | pair | planner + integrator | plan keeps one successor per job ∧ integrator ignores job-card predecessors |
| multi_repair | node | retriever_b | memory key `outages` vs reader `downtime` (fix writer or reader) |
| heldout_boundary | node | integrator | touching a downtime boundary is treated as an overlap |
| heldout_ordering | node | integrator | equal-makespan tie-break ignores lateness |

**records:** reconcile a customer master and an order/invoice ledger. Inputs include versioned customer records, same-name decoys, re-issued accounts, legacy account formatting, disputes and rules (counted statuses, minimum balance, excluded segments, report cap). The answer is ≤8 reconciled rows. The reference is SQL on in-memory sqlite, cross-checked by an independent Python path.

| variant | kind | component(s) | planted change |
|---|---|---|---|
| serialization_drop | edge | retriever_b→integrator | order status dropped by the contract |
| wrong_field_mapping | node | retriever_b | payments read from `amount_billed` |
| context_truncation | node | integrator | ledger rows 60 → 8 |
| stale_memory_selection | node | retriever_a | customer-version memory reversed (oldest usable version used) |
| missing_verification_predicate | node | verifier_finalizer | segment check removed |
| wrong_routing_condition | edge | retriever_b→verifier_finalizer | dispute route bound > 0 → > 1 |
| interacting_pair_a | pair | retriever_b + edge retriever_b→integrator | void-invoice filter removed in adapter ∧ contract |
| interacting_pair_b | pair | retriever_a + integrator | usability filter removed in index ∧ current-version selection |
| multi_repair | node | retriever_b | legacy account formats not normalized (fix adapter, contract or join) |
| heldout_boundary | node | verifier_finalizer | balance == minimum treated as below |
| heldout_ordering | node | verifier_finalizer | rank key ascending (cap keeps the smallest balances) |

## Difficulty calibration with a capable reference worker (D026)
- **Procedure:**
  - Each domain has 4 difficulty levels (generator knobs in `world.py::LEVELS`), each with 8 separate calibration worlds (`cal_L1..cal_L4`, seed base 900000).
  - The **healthy** network is run with Qwen3-8B (2 seeds) and with **Claude Sonnet 5.5 as a drop-in worker** (1 seed).
- **Pre-registered rule:** freeze the largest level with Qwen3-8B healthy success ≥ 0.75 **and** Sonnet ≥ 0.90. Per-world tiers:
  - **T1** small-solvable: Qwen solves on every seed;
  - **T2** capable-only: Sonnet solves, Qwen fails at least once;
  - **T3** unsolved: Sonnet fails.
- The capable worker is calibration-only. It is never part of a method, a baseline or deployment.

| domain | frozen level | why |
|---|---:|---|
| inventory | 4 | both models 1.00 at all levels |
| scheduling | 4 | L3 0.88/1.00, L4 1.00/1.00 |
| records | 3 | L4 fails the rule (Qwen 0.62, Sonnet 0.88) |

Full table: `experiments/steps/04b_benchmark_complete/tables/calibration.md`.

## Splits (per domain, at the frozen level)
| split | worlds | tasks (14 variants) | seed base | access |
|---|---:|---:|---:|---|
| dev | 20 | 280 | 100000 | optimizer stream |
| accept | 10 | 140 | 200000 | acceptance panel |
| locked | 15 | 210 | 300000 | `agentkarma evaluate --no-critic` only (EvaluatorClient refuses it elsewhere) |
| cal_L1–L4 | 8 each | healthy only | 900000 | calibration only |

## Known limitations and biases
- **Glue-heavy networks.** Deterministic glue (joins, arithmetic, sorting, validators) is part of every healthy network, so most difficulty levels are small-model-solvable. Calibration found Qwen3-8B ≈ Sonnet 5.5 on healthy networks everywhere except records L4. The benchmark measures *repair of the harness*, not raw worker capability.
- **Healthy at ceiling** (1.00 on dev in all domains). This means healthy-regression tests have little headroom to detect small regressions, and false positives on healthy/sham variants are the measurable quantity.
- **Uneven activation:** some faults are active on nearly every world (e.g. scheduling `context_truncation`, inventory `serialization_drop`/`interacting_pair_b`/`multi_repair`); others on few (e.g. records `wrong_routing_condition` 3/20 on dev). Paired, flag-stratified analysis is required.
- **Surface symptoms differ:** some faults surface as a schema error (the final output does not parse); others as silent wrong answers.
- **Hand-designed faults** (author bias), one fixed topology shape per domain, and synthetic data only.
- **Held-out templates** are held out from method development, but they were written by the same author as the main faults.
- **Inventory held-out ordering replaced.** The original `heldout_ordering` (ranking by price per pack) was inert at the frozen level 4: 0/45 flagged worlds, because the tight budget leaves about one feasible option and any re-ordering is masked. It was replaced by `heldout_rounding` *before any method ran on v2* (step 04b §4.4).

---

# Appendix: v1 inventory pilot card (steps 04–08)

### Benchmark card: AgentRepairBench (inventory pilot, `pilot-v1`)

**Status:** pilot domain only (inventory ordering). Scheduling and records domains are not built yet.
**Purpose:** persistent, executable faults in an *editable* multi-agent harness, with hidden fault
metadata and deterministic outcomes, so that fault localization, repair, recovery and healthy
regression can be measured independently of terminal accuracy. It complements MAST/AEGIS (labelled
traces; AEGIS injects per-run output corruptions, not persistent code faults) and natural benchmarks
(HotpotQA, MARBLE). **No "first benchmark" claim** (see `docs/related_work.md`).

## Task
"Purchase at least Q units of an item (or an allowed substitute) from ONE supplier at minimum cost
subject to budget, maximum lead time and stock." The answer is supplier, product, packs, declared total
cost and proof record IDs. Information is split across tools:

| Role | Access |
|---|---|
| planner | `inspect_constraints` (required units, budget, max lead time, allowed product ids) |
| retriever_a (stock) | `search_stock(product_id)` (available packs, pack size) |
| retriever_b (vendor) | `read_vendor_record(supplier_id)` (lead time, list and contract price per pack) |
| integrator | no tools; receives joined quotes built by harness glue (deterministic join, ceil arithmetic and sort) |
| verifier_finalizer | no tools; selects and verifies the order (deterministic predicate validator, one retry) |

The world reaches agents **only through tools**; `task.public` holds only the request text and id lists.

## Generator and reference solver (evaluator-only, `benchmark_private/repairbench/`)
- **Worlds:**
  - 8 item families; 4 products (1 requested + 1–2 allowed substitutes + disallowed ones); 3 suppliers.
  - Each (supplier, product) has stock with p=0.75: pack sizes {6, 10, 12, 20, 24, 50}, 2–40 packs.
  - Per-supplier contract discount 0–35% off the list price.
  - Q ∈ [40, 300]; max lead time ∈ [5, 10] days; budget = cheapest lead-feasible option × U[1.02, 1.4].
  - Structural rejection only: ≥3 stock-feasible options and ≥1 lead-feasible option. Worlds are **never filtered by method performance**.
- **Reference:** enumerates all options. Success (scoring **v2**) = feasible (units, stock, lead time, budget) AND optimal cost (ties accepted) AND declared total cost equals the true cost (±$0.01). Also reported: `feasible`, `valid_record`, `proof_ok`, `cost_correct`.
- Activation flags per world are structural, evaluator-only.

## Variants (pilot) and fault families
| Family | Faulty component | Kind | Activation condition |
|---|---|---|---|
| healthy | — | control | — |
| serialization_loss | edge retriever_a→integrator (contract field list omits `pack_size`) | edge | always (pack size > 1) |
| wrong_field_mapping | agent retriever_b (tool adapter maps list price instead of contract price) | node | declared cost always wrong; choice changes in a subset |
| context_truncation | agent integrator (context policy row budget 40 → 3) | node | optimal stock record beyond the first 3 rows |
| missing_verification_predicate | agent verifier (lead-time predicate removed from code and prompt) | node | cheapest option violates lead time |

- Variants are published as opaque IDs (`v` + 6 hex) in `data/repairbench/inventory/variants/`.
- Fault metadata, the reference patch (= healthy file contents) and activation flags are stored only in `benchmark_private/data/repairbench/inventory/fault_manifest.json`.
- The healthy reference network lives under `benchmark_private/`, so the clean diff is never exposed.
- A test asserts that variant code contains no revealing tokens (fault, bug, mutat, inject, wrong, drop, broken, healthy, sham, truncat).
- A test asserts that each mutation changes **exactly** its declared components' version hashes, and that the reference patch restores them.

## Splits (shared worlds across variants = paired design)
| split | worlds | tasks (5 variants) | world seed base |
|---|---:|---:|---:|
| dev | 12 | 60 | 100000 |
| accept | 6 | 30 | 200000 |
| locked | 12 | 60 | 300000 |

The same world appears in every variant within a split, never in two splits (world-content hashes are asserted disjoint).
Hashes: `data/manifests/repairbench_inventory.json`.

## Known limitations and biases
- One domain and one topology. Faults are hand-designed (author bias); the families follow MAST categories but are not sampled from real incidents.
- The healthy network includes deterministic glue (join + arithmetic + sort). This was introduced during the pilot because Qwen3-8B's free-text ranking and arithmetic errors otherwise dominated failures (pilot iterations 2–3, `experiments/steps/04_controlled_benchmark/REPORT.md`).
- The single-agent baseline B1 has the same tools but no glue. B0 vs B1 therefore compares *workflow + glue* with *one agent*, not collaboration alone.
- Pilot sizes are small (12 worlds per split); counts will be finalized at step 08.
- Not yet included (planned per spec): sham/plausible-irrelevant edits, interacting two-fault variants, multiple valid repairs, held-out templates/topology for transfer, two more domains.

## License / release plan
Code MIT-compatible with the repo. Generated data is synthetic (no third-party data). Release after the
paper: generator, reference solver, variant workspaces, manifests. Fault manifests are released after the locked evaluation.
