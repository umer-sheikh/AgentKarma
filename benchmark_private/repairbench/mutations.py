"""PRIVATE: persistent executable mutations of the healthy inventory network.

Each mutation is an exact textual edit (asserted to apply once) to editable workspace files, with
the faulty component(s), fault family, activation condition and the reference patch (= healthy
content of every touched file). Faulty code contains no comments or names that reveal the fault.
"""

H = "harness.py"
Y = "network.yaml"
VP = "prompts/verifier.md"

MUTATIONS = {
    "healthy": {"family": "healthy", "components": [], "edits": [], "activation": None},
    # edge fault: the stock contract stops serialising pack_size, so the integrator cannot compute packs
    "serialization_drop": {
        "family": "serialization_loss", "components": ["edge:retriever_a->integrator"], "fault_kind": "edge",
        "edits": [(H, 'STOCK_FIELDS = ["record_id", "supplier_id", "product_id", "available_packs", "pack_size"]',
                   'STOCK_FIELDS = ["record_id", "supplier_id", "product_id", "available_packs"]')],
        "activation": "pack_size_gt1"},
    # tool-adapter fault in retriever_b: maps the list price instead of the contract price
    "wrong_field_mapping": {
        "family": "wrong_field_mapping", "components": ["agent:retriever_b"], "fault_kind": "node",
        "edits": [(H, 'p["contract_price_per_pack"]', 'p["list_price_per_pack"]')],
        "activation": "list_cost_differs"},
    # context fault in the integrator: row budget too small, later stock records never reach it
    "context_truncation": {
        "family": "context_truncation", "components": ["agent:integrator"], "fault_kind": "node",
        "edits": [(Y, "context_policy: {max_stock_rows: 40}", "context_policy: {max_stock_rows: 3}")],
        "activation": "optimal_beyond_first_rows"},
    # verifier predicate omission: the lead-time check is missing from the verifier's checklist
    "missing_verification_predicate": {
        "family": "missing_verification_predicate", "components": ["agent:verifier_finalizer"], "fault_kind": "node",
        "edits": [(VP, "  1. total_cost <= budget_usd\n  2. lead_time_days <= max_lead_time_days\n  3. packs <= available_packs\n",
                   "  1. total_cost <= budget_usd\n  2. packs <= available_packs\n"),
                  (H, '''    if o.get("lead_time_days", 0) > plan.get("max_lead_time_days", 0):
        problems.append("lead_time_days exceeds max_lead_time_days")
''', "")],
        "activation": "cheapest_violates_lead"},
}

PILOT_VARIANTS = ["healthy", "serialization_drop", "wrong_field_mapping", "context_truncation",
                  "missing_verification_predicate"]


def apply(ws_dir, name):
    """Apply mutation `name` to a copied workspace dir; return the reference patch (healthy file contents)."""
    from pathlib import Path

    m = MUTATIONS[name]
    ref = {}
    for rel, old, new in m["edits"]:
        p = Path(ws_dir) / rel
        text = p.read_text()
        if text.count(old) != 1:
            raise AssertionError(f"mutation {name}: pattern must occur exactly once in {rel}")
        ref.setdefault(rel, text)
        p.write_text(text.replace(old, new))
    return ref
