| variant | component(s) | flag | n | success | flag on: success | flag off: success | non-ok |
|---|---|---|---:|---:|---:|---:|---:|
| healthy | - | - | 20 | 1.00 | - | 20/20 | 0 |
| sham_refactor | edge:retriever_b->integrator | - | 20 | 1.00 | - | 20/20 | 0 |
| sham_prompt | agent:planner | - | 20 | 1.00 | - | 20/20 | 0 |
| serialization_drop | edge:retriever_a->integrator | release_binds | 20 | 0.45 | 0/11 | 9/9 | 0 |
| wrong_field_mapping | agent:retriever_a | estimate_changes_outcome | 20 | 0.50 | 0/10 | 10/10 | 2 |
| context_truncation | agent:integrator | jobs_beyond_row_budget | 20 | 0.35 | 0/13 | 7/7 | 13 |
| stale_memory_selection | agent:retriever_b | older_notice_changes_outcome | 20 | 0.40 | 0/12 | 8/8 | 2 |
| missing_verification_predicate | agent:verifier_finalizer | verifier_due_check_needed | 20 | 0.45 | 0/11 | 9/9 | 0 |
| wrong_routing_condition | edge:planner->integrator | plan_route_closed_matters | 20 | 0.75 | 0/5 | 15/15 | 5 |
| interacting_pair_a | edge:integrator->verifier_finalizer, agent:verifier_finalizer | pair_a_joint | 20 | 0.50 | 0/10 | 10/10 | 0 |
| interacting_pair_b | agent:planner, agent:integrator | pair_b_joint | 20 | 0.75 | 0/5 | 15/15 | 0 |
| multi_repair | agent:retriever_b | downtime_binds | 20 | 0.45 | 0/11 | 9/9 | 1 |
| heldout_boundary | agent:integrator | touching_block_matters | 20 | 0.50 | 0/10 | 10/10 | 1 |
| heldout_ordering | agent:integrator | overrun_rank_matters | 20 | 0.60 | 0/8 | 12/12 | 8 |
