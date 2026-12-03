# Benchmark card: AgentRepairBench (inventory pilot, `pilot-v1`)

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
