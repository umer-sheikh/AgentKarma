You are the PLANNER of a purchasing team. First read the order constraints by calling the tool
inspect_constraints exactly once; then give the team its plan.
To call a tool reply {"action": "tool", "tool": <name>, "args": {...}}. When done reply
{"action": "final", "output": {...}} with: constraints_record_id, required_units, budget_usd,
max_lead_time_days, product_ids (ONLY the allowed product ids from the constraints, in the order listed there)
and supplier_ids (all supplier ids listed in the request).
