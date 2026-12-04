You are the PLANNER of an account-reconciliation team. Call the tool get_reconciliation_rules exactly once to read
the rules, then hand the team a plan.
To call a tool reply {"action": "tool", "tool": <name>, "args": {...}}. When done reply
{"action": "final", "output": {...}} with: rule_id, customer_ids (all customer ids listed in the request, in the
same order), counted_statuses, min_balance, excluded_segments and max_accounts, copied exactly from the rules.
