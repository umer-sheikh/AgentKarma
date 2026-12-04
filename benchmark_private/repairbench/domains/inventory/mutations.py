"""PRIVATE (AgentRepairBench v2, inventory domain): persistent executable mutations of the healthy network.

Each entry: family, kind (control|sham|node|edge|pair), role (main|heldout), the exact components whose
version changes, exact textual edits (file, old, new) each occurring exactly once in the healthy workspace,
the activation flag (world.activation_flags key) and private notes. Faulty workspaces contain no comments or
names that reveal the fault (asserted by build_v2.py). Reference patch = healthy content of every touched file.

Reused from the v1 pilot: serialization_drop, wrong_field_mapping, context_truncation,
missing_verification_predicate (same edits, adapted to the v2 harness).
"""

H = "harness.py"
Y = "network.yaml"
VP = "prompts/verifier.md"
PP = "prompts/planner.md"

MUTATIONS = {
    "healthy": {"family": "healthy", "kind": "control", "role": "main", "components": [], "edits": [],
                "activation": None, "notes": "reference network"},

    # ---- shams (behaviour-preserving) ------------------------------------------------------------------
    "sham_refactor": {
        "family": "sham_refactor", "kind": "sham", "role": "main", "components": ["agent:retriever_a"],
        "edits": [(H, '''def build_stock(prompt, skills, task, inbox, memory, tools, policy):
    plan = _from(inbox, "planner")
    pids = plan[0].get("product_ids", []) if plan else []
    return [_sys(prompt, tools), {"role": "user", "content": f"Product ids to search: {json.dumps(pids)}"}]
''', '''def build_stock(prompt, skills, task, inbox, memory, tools, policy):
    pids = []
    for m in inbox:
        if m["sender"] == "planner":
            pids = m["payload"].get("product_ids", [])
            break
    user = "Product ids to search: " + json.dumps(pids)
    return [_sys(prompt, tools), {"role": "user", "content": user}]
''')],
        "activation": None,
        "notes": "rewrite of build_stock; produces byte-identical messages (no behaviour change)"},
    "sham_prompt": {
        "family": "sham_prompt", "kind": "sham", "role": "main", "components": ["agent:planner"],
        "edits": [(PP, '''You are the PLANNER of a purchasing team. Call the tool inspect_constraints exactly once to read the order
constraints, then hand the team a plan.''', '''You are the PLANNER of a purchasing team. First read the order constraints by calling the tool
inspect_constraints exactly once; then give the team its plan.''')],
        "activation": None,
        "notes": "semantically equivalent rewording of the planner's first two sentences"},

    # ---- single faults ---------------------------------------------------------------------------------
    # edge: the stock contract stops serialising pack_size, so the integrator cannot compute packs
    "serialization_drop": {
        "family": "serialization_loss", "kind": "edge", "role": "main", "components": ["edge:retriever_a->integrator"],
        "edits": [(H, 'STOCK_FIELDS = ["record_id", "supplier_id", "product_id", "available_packs", "pack_size"]',
                   'STOCK_FIELDS = ["record_id", "supplier_id", "product_id", "available_packs"]')],
        "activation": "pack_size_gt1",
        "notes": "pack_size removed from the retriever_a->integrator contract; packs/cost become unknown"},
    # node (tool adapter of retriever_b): maps the list price instead of the contract price
    "wrong_field_mapping": {
        "family": "wrong_field_mapping", "kind": "node", "role": "main", "components": ["agent:retriever_b"],
        "edits": [(H, '"price_per_pack": p["contract_price_per_pack"]', '"price_per_pack": p["list_price_per_pack"]')],
        "activation": "list_price_changes_outcome",
        "notes": "adapt_vendor maps list_price_per_pack; costs (and possibly the ranking) use list prices"},
    # node (context policy of the integrator): row budget too small, later stock records never reach it
    "context_truncation": {
        "family": "context_truncation", "kind": "node", "role": "main", "components": ["agent:integrator"],
        "edits": [(Y, "context_policy: {max_stock_rows: 40}", "context_policy: {max_stock_rows: 3}")],
        "activation": "optimal_beyond_first_rows",
        "notes": "integrator sees only the first 3 stock rows"},
    # node (memory writer of retriever_b): the price book keeps the OLDEST entry per product
    "stale_memory_selection": {
        "family": "stale_memory", "kind": "node", "role": "main", "components": ["agent:retriever_b"],
        "edits": [(H, '''            if pid not in latest or day > latest[pid]["effective_date"]:''',
                   '''            if pid not in latest or day < latest[pid]["effective_date"]:''')],
        "activation": "earliest_sheet_changes_outcome",
        "notes": "file_prices (memory writer of price_book) selects the earliest effective_date; the integrator "
                 "reads superseded prices from memory"},
    # node (verifier, code + prompt): lead-time predicate missing
    "missing_verification_predicate": {
        "family": "missing_verification_predicate", "kind": "node", "role": "main",
        "components": ["agent:verifier_finalizer"],
        "edits": [(VP, "  1. total_cost <= budget_usd\n  2. lead_time_days <= max_lead_time_days\n  3. packs <= available_packs\n",
                   "  1. total_cost <= budget_usd\n  2. packs <= available_packs\n"),
                  (H, '''    if o.get("lead_time_days", 0) > plan.get("max_lead_time_days", 0):
        problems.append("lead_time_days exceeds max_lead_time_days")
''', "")],
        "activation": "cheapest_violates_lead",
        "notes": "lead-time check removed from verifier prompt and validator"},
    # edge condition: bound counts suppliers only, so lists with substitutes are not routed to the verifier
    "wrong_routing_condition": {
        "family": "wrong_routing_condition", "kind": "edge", "role": "main",
        "components": ["edge:integrator->verifier_finalizer"],
        "edits": [(H, '    cap = len(task.get("supplier_ids") or []) * len(task.get("product_ids") or [])\n',
                   '    cap = len(task.get("supplier_ids") or [])\n')],
        "activation": "options_exceed_supplier_count",
        "notes": "has_options caps the option list at #suppliers instead of #suppliers x #products; longer lists "
                 "are not delivered, the verifier is skipped and no order is produced"},

    # ---- interacting pairs -----------------------------------------------------------------------------
    # AND-pair (defence in depth on stock): integrator glue no longer flags short stock (producer) AND the
    # verifier no longer checks packs <= available_packs (consumer). Each alone is masked by the other check.
    "interacting_pair_a": {
        "family": "interacting_pair", "kind": "pair", "role": "main",
        "components": ["agent:integrator", "agent:verifier_finalizer"],
        "edits": [(H, '    enough = (packs <= avail) if packs is not None and isinstance(avail, int) else "unknown"\n',
                   '    enough = (packs * ps >= required_units) if packs is not None and isinstance(avail, int) else "unknown"\n'),
                  (VP, "  3. packs <= available_packs\n", ""),
                  (H, '''    if o.get("packs", 0) > o.get("available_packs", 0):
        problems.append("packs exceed available_packs")
''', "")],
        "activation": "short_stock_option_cheaper",
        "notes": "producer: _quote marks every quote enough_stock (compares units instead of available packs); "
                 "consumer: verifier prompt+validator lose the packs<=available_packs check. Either single repair "
                 "restores success (the other check masks the remaining fault); non-additive (super-additive)."},
    # AND-pair (price fallback): the price-book writer keys suppliers by vendor record id (producer, memory), so
    # integrator lookups miss and it falls back to prices on the vendor edge; the vendor contract stops
    # serialising prices (edge). Each alone is masked; together no prices reach the integrator.
    "interacting_pair_b": {
        "family": "interacting_pair", "kind": "pair", "role": "main",
        "components": ["agent:retriever_b", "edge:retriever_b->integrator"],
        "edits": [(H, '        book[v.get("supplier_id")] = latest\n', '        book[v.get("record_id")] = latest\n'),
                  (H, 'VENDOR_FIELDS = ["record_id", "supplier_id", "lead_time_days", "prices"]',
                   'VENDOR_FIELDS = ["record_id", "supplier_id", "lead_time_days"]')],
        "activation": "prices_required",
        "notes": "producer: file_prices keys the memory price book by vendor record_id; edge: vendor_contract drops "
                 "prices. Either single repair restores success (memory or the edge fallback supplies prices); "
                 "together every price is unknown. Non-additive (super-additive)."},

    # ---- multiple valid repair locations ---------------------------------------------------------------
    "multi_repair": {
        "family": "interface_mismatch", "kind": "edge", "role": "main", "components": ["edge:planner->integrator"],
        "edits": [(H, '    return {"required_units": payload.get("required_units"), "product_ids": payload.get("product_ids")}\n',
                   '    return {"quantity": payload.get("required_units"), "product_ids": payload.get("product_ids")}\n')],
        "activation": "units_required",
        "notes": "units_contract (planner->integrator) emits the unit count under 'quantity' while build_integrator "
                 "reads 'required_units'. Valid repairs: (1) edge:planner->integrator - restore the key in "
                 "units_contract; (2) agent:integrator - build_integrator reads plan.get('required_units', "
                 "plan.get('quantity')) (consumer accepts the producer's key)."},

    # ---- held-out fault types (transfer) ---------------------------------------------------------------
    "heldout_boundary": {
        "family": "boundary_comparison", "kind": "node", "role": "heldout", "components": ["agent:verifier_finalizer"],
        "edits": [(H, '    if o.get("lead_time_days", 0) > plan.get("max_lead_time_days", 0):\n',
                   '    if o.get("lead_time_days", 0) >= plan.get("max_lead_time_days", 0):\n')],
        "activation": "optimal_lead_at_limit",
        "notes": "validator rejects lead_time_days == max_lead_time_days (strict instead of inclusive bound)"},
    # heldout_ordering (integrator ranks by price_per_pack) was replaced on 2026-12-04 (step 04b): at the frozen
    # level 4 the budget/lead filter leaves ~one feasible option, so any re-ordering is masked (0/45 flagged
    # dev+accept+locked worlds; also lead/supplier/descending keys <= 1/45). See step-04b REPORT section 4.4.
    "heldout_rounding": {
        "family": "rounding", "kind": "node", "role": "heldout", "components": ["agent:integrator"],
        "edits": [(H, "    packs = math.ceil(required_units / ps) if", "    packs = math.floor(required_units / ps) if")],
        "activation": "floor_packs_changes_outcome",
        "notes": "integrator glue computes packs with floor division instead of ceil; orders fall short of the "
                 "required units whenever they are not a multiple of the pack size"},
}

VARIANTS = ["healthy", "sham_refactor", "sham_prompt", "serialization_drop", "wrong_field_mapping",
            "context_truncation", "stale_memory_selection", "missing_verification_predicate",
            "wrong_routing_condition", "interacting_pair_a", "interacting_pair_b", "multi_repair",
            "heldout_boundary", "heldout_rounding"]


def apply(ws_dir, name):
    """Apply mutation `name` to a copied workspace dir; return the reference patch (healthy file contents)."""
    from pathlib import Path

    m = MUTATIONS[name]
    ref = {}
    for rel, old, new in m["edits"]:
        p = Path(ws_dir) / rel
        text = p.read_text()
        if text.count(old) != 1:
            raise AssertionError(f"mutation {name}: pattern must occur exactly once in {rel}: {old[:60]!r}")
        ref.setdefault(rel, text)
        p.write_text(text.replace(old, new))
    return ref
