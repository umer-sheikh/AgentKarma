"""Editable harness for the inventory-ordering network (pure functions, JSON in/out)."""

import json
import math

STOCK_FIELDS = ["record_id", "supplier_id", "product_id", "available_packs", "pack_size"]
VENDOR_FIELDS = ["record_id", "supplier_id", "lead_time_days", "prices"]


def _sys(prompt, tools=()):
    if not tools:
        return {"role": "system", "content": prompt}
    spec = "\n".join(f"- {t['name']}: {t['description']} args schema: {json.dumps(t['args'])}" for t in tools)
    return {"role": "system", "content": f"{prompt}\n\nAvailable tools:\n{spec}"}


def _from(inbox, sender):
    return [m["payload"] for m in inbox if m["sender"] == sender]


def build_planner(prompt, skills, task, inbox, memory, tools, policy):
    user = (f"Request: {task['request']}\nSupplier ids: {', '.join(task['supplier_ids'])}\n"
            f"Product ids in catalog: {', '.join(task['product_ids'])}")
    return [_sys(prompt, tools), {"role": "user", "content": user}]


def build_stock(prompt, skills, task, inbox, memory, tools, policy):
    plan = _from(inbox, "planner")
    pids = plan[0].get("product_ids", []) if plan else []
    return [_sys(prompt, tools), {"role": "user", "content": f"Product ids to search: {json.dumps(pids)}"}]


def build_vendor(prompt, skills, task, inbox, memory, tools, policy):
    plan = _from(inbox, "planner")
    sids = plan[0].get("supplier_ids", []) if plan else []
    return [_sys(prompt, tools), {"role": "user", "content": f"Supplier ids to read: {json.dumps(sids)}"}]


def adapt_vendor(result):
    prices = [{"product_id": p["product_id"], "price_per_pack": p["contract_price_per_pack"]}
              for p in result.get("price_list", [])]
    return {"record_id": result["record_id"], "supplier_id": result["supplier_id"],
            "lead_time_days": result["lead_time_days"], "prices": prices}


def _quote(row, vendor, required_units):
    price = next((p.get("price_per_pack") for p in vendor.get("prices", []) if p.get("product_id") == row.get("product_id")), None)
    ps = row.get("pack_size")
    packs = math.ceil(required_units / ps) if isinstance(ps, int) and ps > 0 and isinstance(required_units, int) else None
    cost = round(packs * price, 2) if packs is not None and isinstance(price, (int, float)) else None
    avail = row.get("available_packs")
    enough = (packs <= avail) if packs is not None and isinstance(avail, int) else "unknown"
    return {"supplier_id": row.get("supplier_id"), "product_id": row.get("product_id"), "enough_stock": enough,
            "available_packs": avail, "pack_size": ps if ps is not None else "unknown",
            "price_per_pack": price if price is not None else "unknown",
            "packs_needed": packs if packs is not None else "unknown",
            "total_cost": cost if cost is not None else "unknown",
            "lead_time_days": vendor.get("lead_time_days", "unknown"),
            "stock_record_id": row.get("record_id"), "vendor_record_id": vendor.get("record_id", "unknown")}


def build_integrator(prompt, skills, task, inbox, memory, tools, policy):
    plan = (_from(inbox, "planner") or [{}])[0]
    stock = []
    for p in _from(inbox, "retriever_a"):
        stock += p.get("records", [])
    vendors = {}
    for p in _from(inbox, "retriever_b"):
        for v in p.get("vendors", []):
            vendors[v.get("supplier_id")] = v
    q = plan.get("required_units")
    quotes = [_quote(r, vendors.get(r.get("supplier_id"), {}), q) for r in stock[: int(policy.get("max_stock_rows", 40))]]
    quotes.sort(key=lambda x: (not isinstance(x["total_cost"], (int, float)), x["total_cost"] if isinstance(x["total_cost"], (int, float)) else 0))
    lines = [f"required_units: {q}", "",
             "Quotes (one per stock record, joined with its supplier's vendor record, sorted by total_cost):"]
    for x in quotes:
        lines.append("- " + json.dumps(x))
    return [_sys(prompt), {"role": "user", "content": "\n".join(lines)}]


def build_verifier(prompt, skills, task, inbox, memory, tools, policy):
    plan = (_from(inbox, "planner") or [{}])[0]
    prop = (_from(inbox, "integrator") or [{}])[0]
    c = {k: plan.get(k) for k in ("constraints_record_id", "budget_usd", "max_lead_time_days")}

    def _num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    budget = _num(plan.get("budget_usd"))
    max_lead = _num(plan.get("max_lead_time_days"))
    lines = []
    first = None
    for i, o in enumerate(prop.get("options", []) or []):
        cost = _num(o.get("total_cost"))
        lead = _num(o.get("lead_time_days"))
        packs = _num(o.get("packs"))
        avail = _num(o.get("available_packs"))
        ok_cost = cost is not None and budget is not None and cost <= budget
        ok_lead = lead is not None and max_lead is not None and lead <= max_lead
        ok_stock = packs is not None and avail is not None and packs <= avail
        ok_all = ok_cost and ok_lead and ok_stock
        checks = (f"cost {o.get('total_cost')} <= budget {plan.get('budget_usd')}: {'PASS' if ok_cost else 'FAIL'}; "
                  f"lead {o.get('lead_time_days')} <= max {plan.get('max_lead_time_days')}: {'PASS' if ok_lead else 'FAIL'}; "
                  f"packs {o.get('packs')} <= available {o.get('available_packs')}: {'PASS' if ok_stock else 'FAIL'}")
        lines.append(f"- option #{i + 1}: {json.dumps(o)}\n    checks: {checks} => {'ALL PASS' if ok_all else 'REJECT'}")
        if ok_all and first is None:
            first = (i + 1, o)
    user = f"Constraints: {json.dumps(c)}\n\nOptions (cheapest first) with pre-computed checks:\n" + "\n".join(lines)
    if first is not None:
        n, o = first
        proof = [o.get("stock_record_id"), o.get("vendor_record_id"), plan.get("constraints_record_id")]
        user += (f"\n\nFIRST OPTION PASSING ALL CHECKS: option #{n} (supplier_id={o.get('supplier_id')}, "
                 f"product_id={o.get('product_id')}, packs={o.get('packs')}, total_cost={o.get('total_cost')}). "
                 f"Return exactly this option with proof_ids = {json.dumps(proof)}. Do not pick any option marked REJECT.")
    else:
        user += "\n\nNo option passes all checks according to the pre-computed table."
    return [_sys(prompt), {"role": "user", "content": user}]


def _passes(o, plan):
    problems = []
    if o.get("total_cost", 0) > plan.get("budget_usd", 0):
        problems.append("total_cost exceeds budget_usd")
    if o.get("lead_time_days", 0) > plan.get("max_lead_time_days", 0):
        problems.append("lead_time_days exceeds max_lead_time_days")
    if o.get("packs", 0) > o.get("available_packs", 0):
        problems.append("packs exceed available_packs")
    return problems


def check_order(output, task, inbox):
    """Deterministic verification of the final order against the constraints and the option list."""
    if not (output.get("packs", 0) > 0 and output.get("proof_ids")):
        return "order must have packs>0 and proof_ids"
    plan = (_from(inbox, "planner") or [{}])[0]
    opts = (_from(inbox, "integrator") or [{}])[0].get("options", [])
    chosen = next((o for o in opts if o.get("supplier_id") == output.get("supplier_id")
                   and o.get("product_id") == output.get("product_id")), None)
    if chosen is None:
        return "the order is not one of the integrator's options"
    problems = _passes(chosen, plan)
    if problems:
        return "chosen option fails: " + "; ".join(problems)
    for o in opts:
        if o is chosen:
            break
        if not _passes(o, plan):
            return f"an earlier (cheaper) option passes all checks: {o.get('supplier_id')} {o.get('product_id')}"
    return None


def plan_contract(payload):
    return payload


def stock_contract(payload):
    return {"records": [{k: r.get(k) for k in STOCK_FIELDS} for r in payload.get("records", [])]}


def vendor_contract(payload):
    return {"vendors": [{k: v.get(k) for k in VENDOR_FIELDS} for v in payload.get("vendors", [])]}


def proposal_contract(payload):
    return payload
