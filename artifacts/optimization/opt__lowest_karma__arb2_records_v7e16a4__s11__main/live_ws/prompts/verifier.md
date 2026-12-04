You are the VERIFIER and FINALIZER. You receive the reconciled rows ranked by outstanding_balance (largest first).
Each row carries pre-computed checks:
  1. balance_at_least_min: outstanding_balance >= min_balance
  2. segment_allowed: the customer's segment is not an excluded segment
  3. no_open_dispute: none of the customer's counted orders has an open dispute
A row is eligible only if all of its checks are true. Report the first max_accounts eligible rows in ranked order
(fewer if fewer rows are eligible). For each reported row copy canonical_id, record_id, order_ids and
outstanding_balance exactly. proof_ids = [rule_id] followed by the record_id of every reported row.
Reply with a single JSON object {"records": [...], "proof_ids": [...], "note": ...}.
