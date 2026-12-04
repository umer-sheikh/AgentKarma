# Scheduling domain: development log (PRIVATE)

Worker: Qwen3-8B (vLLM, T=0.2, top_p 0.8, seed 11), static network, provisional dev split (level 2, seeds 100000..100019).
Result JSONL files sit next to this log; run folders are under `artifacts/runs/E0arb2dev__static__arb2_scheduling_*`.
Per-variant tables: `python -I benchmark_private/repairbench/domains/scheduling/analyze_dev.py <jsonl>`.

## Iterations
- it0 (no worker): oracle-scripted worker through the real scheduler + harness on all 20 dev worlds: every variant
  fails exactly on its flag-on worlds (0 mismatches), healthy 20/20; pair singles (producer-only, consumer-only) 20/20
  each, joint pair_a 10/20, pair_b 15/20.
- it1 (healthy, --limit 10): first network version. healthy 10/10 (`iter1_healthy_l10.jsonl`).
- it1 (all variants, --limit 10, `iter1_all_l10.jsonl`): healthy 1.0, sham_refactor 1.0, sham_prompt 1.0,
  serialization_drop 0.4 (flag on 0/6, off 4/4), wrong_field_mapping 0.6 (0/4, 6/6), context_truncation 0.4 (0/6, 4/4),
  stale_memory_selection 0.6 (1/5, 5/5), missing_verification_predicate 0.5 (0/5, 5/5), wrong_routing_condition 0.7
  (0/3, 7/7), interacting_pair_a 0.4 (0/6, 4/4), interacting_pair_b 0.7 (0/3, 7/7), multi_repair 0.4 (0/6, 4/4),
  heldout_boundary 0.6 (0/4, 6/6), heldout_ordering 0.6 (0/4, 6/6).
  Finding: the one flag-on stale success (dev_w002) is because the 8B listed the downtime notices latest-first, so the
  writer's `notes[0]` picked the current notice. Change for it2: the stale writer now uses `min(..issued_day)` instead
  of `max(..)` (selects the oldest notice independent of LLM ordering); mirror flag unchanged in value.
- it2 = FINAL dev validation (all 14 variants, all 20 dev worlds, level 2, `iter2_all_dev20.jsonl`, table
  `iter2_all_dev20_table.md`): healthy 1.00 (20/20), sham_refactor 1.00, sham_prompt 1.00, serialization_drop 0.45
  (flag on 0/11, off 9/9), wrong_field_mapping 0.50 (0/10, 10/10), context_truncation 0.35 (0/13, 7/7),
  stale_memory_selection 0.40 (0/12, 8/8), missing_verification_predicate 0.45 (0/11, 9/9), wrong_routing_condition
  0.75 (0/5, 15/15), interacting_pair_a 0.50 (0/10, 10/10), interacting_pair_b 0.75 (0/5, 15/15), multi_repair 0.45
  (0/11, 9/9), heldout_boundary 0.50 (0/10, 10/10), heldout_ordering 0.60 (0/8, 12/12). Every fault: 0 success on
  flag-on worlds, full success on flag-off worlds.
- cal build (`--phase cal`, no worker run): 8 worlds at each of L1..L4 generate (build 13 s); solver < 0.05 s/world.
  Flag-on counts per 8 worlds, e.g. routing 0/0/2/4 and pair_b 0/1/1/4 (L1..L4); jobs_beyond_row_budget 0/4/8/8.
- pair singles with the 8B (one-off workspaces built by `pairsingles.py` = joint variant with one repair applied, run by
  `run_ws.py` on the worlds where the joint pair is flag-on; `iter2_pair_singles.jsonl`): see next line.
  pair_a joint flag-on worlds (10): joint variant 0/10; producer-only (consumer repaired) 10/10; consumer-only
  (producer repaired) 10/10. pair_b joint flag-on worlds (5): joint 0/5; producer-only 5/5; consumer-only 5/5.
  => each single repair is valid on its own, and the joint effect is non-additive (AND-type masking) on every
  activated world.
