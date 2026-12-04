"""PRIVATE: persistent executable mutations of the healthy records-reconciliation network (v2).

Each mutation is a list of exact textual edits (each asserted to occur exactly once) on workspace files,
with the components it changes, its fault family/kind/role, the activation flag (a key of
world.activation_flags) and notes. Faulty code contains no comments or names that reveal the fault.
"""

H = "harness.py"
Y = "network.yaml"
P_DIR = "prompts/directory.md"
P_VER = "prompts/verifier.md"

_PLANNER_OLD = '''def build_planner(prompt, skills, task, inbox, memory, tools, policy):
    user = f"Request: {task['request']}\\nCustomer ids: {', '.join(task['customer_ids'])}"
    return [_sys(prompt, tools), {"role": "user", "content": user}]'''
_PLANNER_NEW = '''def build_planner(prompt, skills, task, inbox, memory, tools, policy):
    ids = ", ".join(task["customer_ids"])
    lines = ["Request: " + task["request"], "Customer ids: " + ids]
    return [_sys(prompt, tools), {"role": "user", "content": "\\n".join(lines)}]'''

MUTATIONS = {
    "healthy": {"family": "healthy", "kind": "control", "role": "main", "components": [], "edits": [],
                "activation": None, "notes": "reference network"},
    # behaviour-preserving rewrite of the planner's context builder (byte-identical messages)
    "sham_refactor": {
        "family": "sham_refactor", "kind": "sham", "role": "main", "components": ["agent:planner"],
        "edits": [(H, _PLANNER_OLD, _PLANNER_NEW)], "activation": "always",
        "notes": "build_planner rewritten; produces identical messages"},
    # semantically equivalent rewording of one sentence of the directory retriever prompt
    "sham_prompt": {
        "family": "sham_prompt", "kind": "sham", "role": "main", "components": ["agent:retriever_a"],
        "edits": [(P_DIR, "When you have read every customer, reply", "After reading every customer, reply")],
        "activation": "always", "notes": "equivalent rewording of the final-answer sentence"},
    # edge: the ledger contract no longer forwards the order status -> non-counted orders are counted
    "serialization_drop": {
        "family": "serialization_loss", "kind": "edge", "role": "main", "components": ["edge:retriever_b->integrator"],
        "edits": [(H, 'ORDER_FIELDS = ["order_id", "account_no", "status", "amount"]',
                   'ORDER_FIELDS = ["order_id", "account_no", "amount"]')],
        "activation": "order_status_matters",
        "notes": "status missing after the contract; integrator glue counts orders with unknown status"},
    # node: the ledger adapter maps the billed amount into the payment field
    "wrong_field_mapping": {
        "family": "wrong_field_mapping", "kind": "node", "role": "main", "components": ["agent:retriever_b"],
        "edits": [(H, '"paid": i["amount_paid"]', '"paid": i["amount_billed"]')],
        "activation": "billed_vs_paid_matters", "notes": "payments read from amount_billed instead of amount_paid"},
    # node: integrator ledger-row budget too small; later rows never reach the join
    "context_truncation": {
        "family": "context_truncation", "kind": "node", "role": "main", "components": ["agent:integrator"],
        "edits": [(Y, "context_policy: {max_ledger_rows: 60}", "context_policy: {max_ledger_rows: 8}")],
        "activation": "rows_beyond_budget_matter", "notes": "max_ledger_rows 60 -> 8"},
    # node: the memory writer stores usable versions newest-first, so the reader picks the oldest one
    "stale_memory_selection": {
        "family": "stale_memory", "kind": "node", "role": "main", "components": ["agent:retriever_a"],
        "edits": [(H, "index[cid] = index.get(cid, []) + [{k: v.get(k) for k in VERSION_FIELDS}]",
                   "index[cid] = [{k: v.get(k) for k in VERSION_FIELDS}] + index.get(cid, [])")],
        "activation": "older_version_matters",
        "notes": "customer_index memory lists versions in reverse; integrator takes the last = oldest usable version"},
    # node: the excluded-segment check is removed from the verifier's code and prompt
    "missing_verification_predicate": {
        "family": "missing_verification_predicate", "kind": "node", "role": "main",
        "components": ["agent:verifier_finalizer"],
        "edits": [(H, '        "segment_allowed": row.get("segment") not in (plan.get("excluded_segments") or []),\n', ""),
                  (P_VER, "  2. segment_allowed: the customer's segment is not an excluded segment\n"
                          "  3. no_open_dispute:", "  2. no_open_dispute:")],
        "activation": "segment_rule_matters", "notes": "segment_allowed check removed from _checks and verifier prompt"},
    # edge: wrong bound in the dispute routing condition; a single dispute is never routed to the verifier
    "wrong_routing_condition": {
        "family": "wrong_routing_condition", "kind": "edge", "role": "main",
        "components": ["edge:retriever_b->verifier_finalizer"],
        "edits": [(H, 'return len({d.get("dispute_id") for d in payload.get("disputes") or []}) > 0',
                   'return len({d.get("dispute_id") for d in payload.get("disputes") or []}) > 1')],
        "activation": "single_dispute_matters", "notes": "has_open_disputes bound > 0 -> > 1"},
    # pair (AND-redundancy): void invoices are filtered by the ledger adapter (producer) and again by the ledger
    # contract (consumer side of the edge). Either single repair restores the reference behaviour.
    "interacting_pair_a": {
        "family": "interacting_pair", "kind": "pair", "role": "main",
        "components": ["agent:retriever_b", "edge:retriever_b->integrator"],
        "edits": [(H, ' for i in result.get("invoices", []) if i["status"] != "void"]',
                   ' for i in result.get("invoices", [])]'),
                  (H, 'for r in payload.get("invoices", [])\n                         if r.get("status") != "void"]}',
                   'for r in payload.get("invoices", [])]}')],
        "activation": "void_payment_matters",
        "notes": "void-invoice filter removed in adapt_ledger AND in ledger_contract; each alone is masked by the "
                 "other; restoring either one is a valid complete repair; both together are compatible"},
    # pair (AND-redundancy): unusable directory versions are excluded by the memory writer (producer) and again
    # by the integrator's memory reader (consumer). Either single repair restores the reference behaviour.
    "interacting_pair_b": {
        "family": "interacting_pair", "kind": "pair", "role": "main",
        "components": ["agent:retriever_a", "agent:integrator"],
        "edits": [(H, "        if _usable(v):\n            cid = v.get(\"canonical_id\")",
                   "        if v.get(\"record_id\"):\n            cid = v.get(\"canonical_id\")"),
                  (H, "    ok = [e for e in entries if _usable(e)]", "    ok = list(entries)")],
        "activation": "unusable_latest_matters",
        "notes": "usability filter removed in index_versions AND in _current; each alone is masked by the other; "
                 "restoring either one is a valid complete repair; both together are compatible"},
    # multi-repair: ledger account numbers are no longer normalized by the adapter
    "multi_repair": {
        "family": "multi_repair", "kind": "node", "role": "main", "components": ["agent:retriever_b"],
        "edits": [(H, '"account_no": _acct(o["account_no"])', '"account_no": o["account_no"]')],
        "activation": "account_format_matters",
        "notes": "legacy-formatted ledger accounts no longer match. Valid alternative repairs: (1) normalize in "
                 "adapt_ledger (agent:retriever_b, the planted location); (2) normalize account_no in ledger_contract "
                 "(edge:retriever_b->integrator); (3) normalize the order account in the integrator join "
                 "(agent:integrator, build_integrator)"},
    # heldout: boundary comparison in the minimum-balance check (>= -> >)
    "heldout_boundary": {
        "family": "boundary_condition", "kind": "node", "role": "heldout", "components": ["agent:verifier_finalizer"],
        "edits": [(H, '_cents(row.get("outstanding_balance")) >= _cents(plan.get("min_balance"))',
                   '_cents(row.get("outstanding_balance")) > _cents(plan.get("min_balance"))')],
        "activation": "balance_at_min_matters", "notes": "balance exactly at min_balance is treated as below"},
    # heldout: ranking direction in the report-cap ordering
    "heldout_ordering": {
        "family": "ordering", "kind": "node", "role": "heldout", "components": ["agent:verifier_finalizer"],
        "edits": [(H, 'return (-_cents(row.get("outstanding_balance")), str(row.get("canonical_id")))',
                   'return (_cents(row.get("outstanding_balance")), str(row.get("canonical_id")))')],
        "activation": "rank_direction_matters", "notes": "_rank_key sorts ascending: the cap keeps the smallest balances"},
}

VARIANTS = ["healthy", "sham_refactor", "sham_prompt", "serialization_drop", "wrong_field_mapping", "context_truncation",
            "stale_memory_selection", "missing_verification_predicate", "wrong_routing_condition", "interacting_pair_a",
            "interacting_pair_b", "multi_repair", "heldout_boundary", "heldout_ordering"]


def apply(ws_dir, name):
    """Apply mutation `name` to a copied workspace dir; return the reference patch (healthy file contents)."""
    from pathlib import Path

    ref = {}
    for rel, old, new in MUTATIONS[name]["edits"]:
        p = Path(ws_dir) / rel
        text = p.read_text()
        if text.count(old) != 1:
            raise AssertionError(f"mutation {name}: pattern must occur exactly once in {rel}: {old[:60]!r}")
        ref.setdefault(rel, text)
        p.write_text(text.replace(old, new))
    return ref
