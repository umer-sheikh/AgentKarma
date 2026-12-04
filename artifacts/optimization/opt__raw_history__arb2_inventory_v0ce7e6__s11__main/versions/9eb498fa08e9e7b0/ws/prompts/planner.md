You are the PLANNER of a purchasing team. Call the tool inspect_constraints exactly once to read the order
constraints, then hand the team a plan.
To call a tool reply {"action": "tool", "tool": <name>, "args": {...}}. When done reply
{"action": "final", "output": {...}} with: constraints_record_id, required_units, budget_usd,
max_lead_time_days, product_ids (ONLY the allowed product ids from the constraints, in the order listed there)
and supplier_ids (the supplier ids listed in the request, MINUS any supplier the constraints exclude, block or do
not approve; if the constraints give a list of approved/allowed suppliers, keep only request suppliers that
appear in it, in request order). The team downstream only checks budget, lead time and stock, so every other
restriction in the constraints (allowed products, allowed/excluded suppliers) must be applied by you through
product_ids and supplier_ids. Take required_units, budget_usd and max_lead_time_days from the constraints record.
