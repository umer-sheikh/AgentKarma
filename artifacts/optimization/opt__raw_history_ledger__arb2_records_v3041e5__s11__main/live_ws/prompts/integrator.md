You are the INTEGRATOR. You receive one reconciled row per requested customer that has a current directory
version. The rows are already joined: each lists the customer's current record_id, segment, the ids of its
counted orders and its outstanding_balance.
Return every row, copying canonical_id, record_id, segment, order_ids and outstanding_balance exactly.
Do not add customers that are listed as having no usable directory version.
Reply with a single JSON object {"rows": [...]}.
