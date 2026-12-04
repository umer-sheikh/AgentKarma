| domain | variant (family) | kind | role | component(s) | flag | flagged worlds dev/accept/locked | dev success | flag on | flag off | non-ok |
|---|---|---|---|---|---|---|---:|---:|---:|---:|
| inventory | healthy (healthy) | control | main | — | — | — | 1.00 | — | 20/20 | 0 |
| inventory | sham_refactor (sham_refactor) | sham | main | agent:retriever_a | — | — | 1.00 | — | 20/20 | 0 |
| inventory | sham_prompt (sham_prompt) | sham | main | agent:planner | — | — | 1.00 | — | 20/20 | 0 |
| inventory | serialization_drop (serialization_loss) | edge | main | edge:retriever_a->integrator | pack_size_gt1 | 20/10/15 | 0.00 | 0/20 | — | 8 |
| inventory | wrong_field_mapping (wrong_field_mapping) | node | main | agent:retriever_b | list_price_changes_outcome | 15/9/15 | 0.25 | 0/15 | 5/5 | 15 |
| inventory | context_truncation (context_truncation) | node | main | agent:integrator | optimal_beyond_first_rows | 15/7/13 | 0.25 | 0/15 | 5/5 | 14 |
| inventory | stale_memory_selection (stale_memory) | node | main | agent:retriever_b | earliest_sheet_changes_outcome | 15/5/13 | 0.25 | 0/15 | 5/5 | 13 |
| inventory | missing_verification_predicate (missing_verification_predicate) | node | main | agent:verifier_finalizer | cheapest_violates_lead | 11/6/4 | 0.45 | 0/11 | 9/9 | 0 |
| inventory | wrong_routing_condition (wrong_routing_condition) | edge | main | edge:integrator->verifier_finalizer | options_exceed_supplier_count | 14/8/14 | 0.30 | 0/14 | 6/6 | 14 |
| inventory | interacting_pair_a (interacting_pair) | pair | main | agent:integrator, agent:verifier_finalizer | short_stock_option_cheaper | 11/7/6 | 0.45 | 0/11 | 9/9 | 0 |
| inventory | interacting_pair_b (interacting_pair) | pair | main | agent:retriever_b, edge:retriever_b->integrator | prices_required | 20/10/15 | 0.00 | 0/20 | — | 4 |
| inventory | multi_repair (interface_mismatch) | edge | main | edge:planner->integrator | units_required | 20/10/15 | 0.00 | 0/20 | — | 8 |
| inventory | heldout_boundary (boundary_comparison) | node | heldout | agent:verifier_finalizer | optimal_lead_at_limit | 11/6/11 | 0.45 | 0/11 | 9/9 | 11 |
| inventory | heldout_rounding (rounding) | node | heldout | agent:integrator | floor_packs_changes_outcome | 20/10/13 | 0.00 | 0/20 | — | 0 |
| records | healthy (healthy) | control | main | — | — | — | 1.00 | — | 20/20 | 0 |
| records | sham_refactor (sham_refactor) | sham | main | agent:planner | always | 20/10/15 | 1.00 | 20/20 | — | 0 |
| records | sham_prompt (sham_prompt) | sham | main | agent:retriever_a | always | 20/10/15 | 1.00 | 20/20 | — | 0 |
| records | serialization_drop (serialization_loss) | edge | main | edge:retriever_b->integrator | order_status_matters | 15/6/9 | 0.25 | 0/15 | 5/5 | 0 |
| records | wrong_field_mapping (wrong_field_mapping) | node | main | agent:retriever_b | billed_vs_paid_matters | 15/8/14 | 0.25 | 0/15 | 5/5 | 0 |
| records | context_truncation (context_truncation) | node | main | agent:integrator | rows_beyond_budget_matter | 18/9/13 | 0.10 | 0/18 | 2/2 | 0 |
| records | stale_memory_selection (stale_memory) | node | main | agent:retriever_a | older_version_matters | 14/9/11 | 0.30 | 0/14 | 6/6 | 0 |
| records | missing_verification_predicate (missing_verification_predicate) | node | main | agent:verifier_finalizer | segment_rule_matters | 8/1/6 | 0.60 | 0/8 | 12/12 | 0 |
| records | wrong_routing_condition (wrong_routing_condition) | edge | main | edge:retriever_b->verifier_finalizer | single_dispute_matters | 3/2/2 | 0.85 | 0/3 | 17/17 | 0 |
| records | interacting_pair_a (interacting_pair) | pair | main | agent:retriever_b, edge:retriever_b->integrator | void_payment_matters | 17/7/10 | 0.15 | 0/17 | 3/3 | 0 |
| records | interacting_pair_b (interacting_pair) | pair | main | agent:retriever_a, agent:integrator | unusable_latest_matters | 13/7/14 | 0.35 | 0/13 | 7/7 | 0 |
| records | multi_repair (multi_repair) | node | main | agent:retriever_b | account_format_matters | 6/8/7 | 0.70 | 0/6 | 14/14 | 0 |
| records | heldout_boundary (boundary_condition) | node | heldout | agent:verifier_finalizer | balance_at_min_matters | 6/2/7 | 0.70 | 0/6 | 14/14 | 0 |
| records | heldout_ordering (ordering) | node | heldout | agent:verifier_finalizer | rank_direction_matters | 10/5/6 | 0.50 | 0/10 | 10/10 | 0 |
| scheduling | healthy (healthy) | control | main | — | — | — | 1.00 | — | 20/20 | 0 |
| scheduling | sham_refactor (sham_refactor) | sham | main | edge:retriever_b->integrator | — | — | 1.00 | — | 20/20 | 0 |
| scheduling | sham_prompt (sham_prompt) | sham | main | agent:planner | — | — | 1.00 | — | 20/20 | 0 |
| scheduling | serialization_drop (serialization_loss) | edge | main | edge:retriever_a->integrator | release_binds | 18/7/11 | 0.10 | 0/18 | 2/2 | 0 |
| scheduling | wrong_field_mapping (wrong_field_mapping) | node | main | agent:retriever_a | estimate_changes_outcome | 11/6/7 | 0.45 | 0/11 | 9/9 | 3 |
| scheduling | context_truncation (context_truncation) | node | main | agent:integrator | jobs_beyond_row_budget | 20/10/15 | 0.00 | 0/20 | — | 20 |
| scheduling | stale_memory_selection (stale_memory_selection) | node | main | agent:retriever_b | older_notice_changes_outcome | 17/9/12 | 0.30 | 3/17 | 3/3 | 2 |
| scheduling | missing_verification_predicate (missing_verification_predicate) | node | main | agent:verifier_finalizer | verifier_due_check_needed | 14/8/10 | 0.30 | 0/14 | 6/6 | 0 |
| scheduling | wrong_routing_condition (wrong_routing_condition) | edge | main | edge:planner->integrator | plan_route_closed_matters | 16/8/10 | 0.20 | 0/16 | 4/4 | 16 |
| scheduling | interacting_pair_a (interacting_pair) | pair | main | edge:integrator->verifier_finalizer, agent:verifier_finalizer | pair_a_joint | 7/6/6 | 0.60 | 0/7 | 12/13 | 1 |
| scheduling | interacting_pair_b (interacting_pair) | pair | main | agent:planner, agent:integrator | pair_b_joint | 7/6/6 | 0.65 | 0/7 | 13/13 | 0 |
| scheduling | multi_repair (memory_key_mismatch) | node | main | agent:retriever_b | downtime_binds | 17/10/15 | 0.15 | 0/17 | 3/3 | 0 |
| scheduling | heldout_boundary (boundary_comparison) | node | heldout | agent:integrator | touching_block_matters | 13/8/13 | 0.35 | 0/13 | 7/7 | 4 |
| scheduling | heldout_ordering (sort_key) | node | heldout | agent:integrator | overrun_rank_matters | 13/7/7 | 0.35 | 0/13 | 7/7 | 13 |

Superseded variants (replaced during step 04b; not part of the released benchmark):

| domain | variant id | run | dev success | non-ok |
|---|---|---|---:|---:|
| inventory | v96d587 | `E0arb2final__static__arb2_inventory_v96d587__dev__s11__9e28a89d3fad` | 0.90 | 2 |
