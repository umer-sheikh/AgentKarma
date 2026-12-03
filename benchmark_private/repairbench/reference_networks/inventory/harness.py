"""Editable harness for the inventory-ordering network (pure functions, JSON in/out)."""

import json

STOCK_FIELDS = ["record_id", "supplier_id", "product_id", "available_packs", "pack_size"]
VENDOR_FIELDS = ["record_id", "supplier_id", "lead_time_days", "prices"]
MAX_STOCK_ROWS = 40


def _sys(prompt):
    return {"role": "system", "content": prompt}


def _from(inbox, sender):
    return [m["payload"] for m in inbox if m["sender"] == sender]


def build_planner(prompt, skills, task, inbox, memory, tools, policy):
    user = (f"Request: {task['request']}\nSupplier ids: {', '.join(task['supplier_ids'])}\n"
            f"Product ids in catalog: {', '.join(task['product_ids'])}")
    return [_sys(prompt), {"role": "user", "content": user}]


def build_stock(prompt, skills, task, inbox, memory, tools, policy):
    plan = _from(inbox, "planner")
    pids = plan[0].get("product_ids", []) if plan else []
    return [_sys(prompt), {"role": "user", "content": f"Product ids to search: {json.dumps(pids)}"}]


def build_vendor(prompt, skills, task, inbox, memory, tools, policy):
    plan = _from(inbox, "planner")
    sids = plan[0].get("supplier_ids", []) if plan else []
    return [_sys(prompt), {"role": "user", "content": f"Supplier ids to read: {json.dumps(sids)}"}]


def adapt_vendor(result):
    prices = [{"product_id": p["product_id"], "price_per_pack": p["contract_price_per_pack"]}
              for p in result.get("price_list", [])]
    return {"record_id": result["record_id"], "supplier_id": result["supplier_id"],
            "lead_time_days": result["lead_time_days"], "prices": prices}


def build_integrator(prompt, skills, task, inbox, memory, tools, policy):
    plan = (_from(inbox, "planner") or [{}])[0]
    stock = []
    for p in _from(inbox, "retriever_a"):
        stock += p.get("records", [])
    vendors = []
    for p in _from(inbox, "retriever_b"):
        vendors += p.get("vendors", [])
    lines = [f"required_units: {plan.get('required_units')}", "", "Stock records:"]
    for r in stock[:MAX_STOCK_ROWS]:
        lines.append("- " + json.dumps(r))
    lines += ["", "Vendor records:"]
    for v in vendors:
        lines.append("- " + json.dumps(v))
    return [_sys(prompt), {"role": "user", "content": "\n".join(lines)}]


def build_verifier(prompt, skills, task, inbox, memory, tools, policy):
    plan = (_from(inbox, "planner") or [{}])[0]
    prop = (_from(inbox, "integrator") or [{}])[0]
    c = {k: plan.get(k) for k in ("constraints_record_id", "budget_usd", "max_lead_time_days")}
    user = f"Constraints: {json.dumps(c)}\n\nOptions (cheapest first):\n" + "\n".join(
        "- " + json.dumps(o) for o in prop.get("options", []))
    return [_sys(prompt), {"role": "user", "content": user}]


def check_order(output, task):
    """Semantic self-check of the verifier's final order against its own stated predicates."""
    return None if output.get("packs", 0) > 0 and output.get("proof_ids") else "order must have packs>0 and proof_ids"


def plan_contract(payload):
    return payload


def stock_contract(payload):
    return {"records": [{k: r.get(k) for k in STOCK_FIELDS} for r in payload.get("records", [])]}


def vendor_contract(payload):
    return {"vendors": [{k: v.get(k) for k in VENDOR_FIELDS} for v in payload.get("vendors", [])]}


def proposal_contract(payload):
    return payload
