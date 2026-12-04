"""Editable harness for the inventory-ordering network (pure functions, JSON in/out)."""

import json
import math

STOCK_FIELDS = ["record_id", "supplier_id", "product_id", "available_packs"]
VENDOR_FIELDS = ["record_id", "supplier_id", "lead_time_days", "prices"]


def _sys(prompt, tools=()):
    if not tools:
        return {"role": "system", "content": prompt}
    spec = "\n".join(f"- {t['name']}: {t['description']} args schema: {json.dumps(t['args'])}" for t in tools)
    return {"role": "system", "content": f"{prompt}\n\nAvailable tools:\n{spec}"}


def _from(inbox, sender):
    return [m["payload"] for m in inbox if m["sender"] == sender]


# ---- planner --------------------------------------------------------------------------------------------
def build_planner(prompt, skills, task, inbox, memory, tools, policy):
    user = (f"Request: {task['request']}\nSupplier ids: {', '.join(task['supplier_ids'])}\n"
            f"Product ids in catalog: {', '.join(task['product_ids'])}")
    return [_sys(prompt, tools), {"role": "user", "content": user}]


# ---- stock retriever --------------------------------------------------------------------------------------
def build_stock(prompt, skills, task, inbox, memory, tools, policy):
    plan = _from(inbox, "planner")
    pids = plan[0].get("product_ids", []) if plan else []
    return [_sys(prompt, tools), {"role": "user", "content": f"Product ids to search: {json.dumps(pids)}"}]


# ---- vendor retriever -------------------------------------------------------------------------------------
def build_vendor(prompt, skills, task, inbox, memory, tools, policy):
    plan = _from(inbox, "planner")
    sids = plan[0].get("supplier_ids", []) if plan else []
    return [_sys(prompt, tools), {"role": "user", "content": f"Supplier ids to read: {json.dumps(sids)}"}]


def adapt_vendor(result):
    """Flatten the vendor's price sheets into one price entry per (sheet, product)."""
    prices = []
    for sheet in result.get("price_sheets", []):
        for p in sheet.get("price_list", []):
            prices.append({"product_id": p["product_id"], "price_per_pack": p["contract_price_per_pack"],
                           "effective_date": sheet.get("effective_date")})
    return {"record_id": result["record_id"], "supplier_id": result["supplier_id"],
            "lead_time_days": result["lead_time_days"], "prices": prices}


def file_prices(payload):
    """Shared price book: supplier_id -> product_id -> {effective_date, price_per_pack} in effect."""
    book = {}
    for v in payload.get("vendors", []):
        latest = {}
        for e in v.get("prices", []):
            pid, day = e.get("product_id"), str(e.get("effective_date") or "")
            if pid not in latest or day > latest[pid]["effective_date"]:
                latest[pid] = {"effective_date": day, "price_per_pack": e.get("price_per_pack")}
        book[v.get("supplier_id")] = latest
    return book


# ---- integrator -------------------------------------------------------------------------------------------
def _resolve(entries):
    cur = {}
    for e in entries:
        pid, day = e.get("product_id"), str(e.get("effective_date") or "")
        if pid not in cur or day > cur[pid]["effective_date"]:
            cur[pid] = {"effective_date": day, "price_per_pack": e.get("price_per_pack")}
    return cur


def _quote(row, vendor, prices, required_units):
    price = (prices.get(row.get("product_id")) or {}).get("price_per_pack")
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


def _rank(x):
    v = x.get("total_cost")
    return (0, v) if isinstance(v, (int, float)) else (1, 0)


def build_integrator(prompt, skills, task, inbox, memory, tools, policy):
    plan = (_from(inbox, "planner") or [{}])[0]
    stock = []
    for p in _from(inbox, "retriever_a"):
        stock += p.get("records", [])
    vendors = {}
    for p in _from(inbox, "retriever_b"):
        for v in p.get("vendors", []):
            vendors[v.get("supplier_id")] = v
    book = memory.get("price_book") or {}
    q = plan.get("required_units")
    quotes = []
    for r in stock[: int(policy.get("max_stock_rows", 40))]:
        r = _normalize_stock_row(r)
        sid = r.get("supplier_id")
        v = vendors.get(sid, {})
        prices = book.get(sid)
        if prices is None:
            prices = _resolve(v.get("prices", []))
        quotes.append(_quote(r, v, prices, q))
    verified = [x for x in quotes if x.get("enough_stock") is True and isinstance(x.get("packs_needed"), int) and isinstance(x.get("total_cost"), (int, float))]
    dropped = len(quotes) - len(verified)
    verified.sort(key=_rank)
    lines = [f"required_units: {q}", "",
             "Verified quotes (one per stock record with enough stock, joined with its supplier's vendor record and the price in effect, "
             "sorted by total_cost; packs_needed, total_cost and enough_stock are already computed and verified):"]
    for x in verified:
        lines.append("- " + json.dumps(x))
    if dropped:
        lines.append("")
        lines.append(f"({dropped} quote(s) were excluded because pack size, price or stock could not be verified or stock is insufficient; do NOT recreate them.)")
    if not verified:
        lines.append("No quote could be verified. Reply {\"options\": []}.")
    return [_sys(prompt), {"role": "user", "content": "\n".join(lines)}]


# ---- verifier / finalizer ---------------------------------------------------------------------------------
def build_verifier(prompt, skills, task, inbox, memory, tools, policy):
    plan = (_from(inbox, "planner") or [{}])[0]
    prop = (_from(inbox, "integrator") or [{}])[0]
    c = {k: plan.get(k) for k in ("constraints_record_id", "budget_usd", "max_lead_time_days")}
    user = f"Constraints: {json.dumps(c)}\n\nOptions (cheapest first):\n" + "\n".join(
        "- " + json.dumps(o) for o in prop.get("options", []))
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
        first = next((o for o in opts if not _passes(o, plan)), None)
        hint = (f"; the first option that passes all checks is {first.get('supplier_id')} {first.get('product_id')}"
                if first else "")
        return "chosen option fails: " + "; ".join(problems) + hint
    for o in opts:
        if o is chosen:
            break
        if not _passes(o, plan):
            return f"an earlier (cheaper) option passes all checks: {o.get('supplier_id')} {o.get('product_id')}"
    return None


# ---- edges ------------------------------------------------------------------------------------------------
def plan_contract(payload):
    return payload


def units_contract(payload):
    return {"required_units": payload.get("required_units"), "product_ids": payload.get("product_ids")}


def stock_contract(payload):
    return {"records": [{k: r.get(k) for k in STOCK_FIELDS} for r in payload.get("records", [])]}


def vendor_contract(payload):
    return {"vendors": [{k: v.get(k) for k in VENDOR_FIELDS} for v in payload.get("vendors", [])]}


def proposal_contract(payload):
    return payload


def has_options(payload, task):
    """Route the option list to the verifier only when it is non-empty and plausibly sized."""
    opts = payload.get("options") or []
    cap = len(task.get("supplier_ids") or []) * len(task.get("product_ids") or [])
    return 0 < len(opts) <= cap


def _as_pos_int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v if v > 0 else None
    if isinstance(v, float):
        return int(v) if v > 0 and v == int(v) else None
    if isinstance(v, str):
        s = v.strip()
        head = ""
        for ch in s:
            if ch.isdigit():
                head += ch
            else:
                break
        if head and int(head) > 0:
            return int(head)
    return None


def _normalize_stock_row(row):
    r = dict(row)
    ps = None
    for k in ("pack_size", "units_per_pack", "pack_units", "pack_qty", "case_size", "units_per_case"):
        ps = _as_pos_int(row.get(k))
        if ps is not None:
            break
    r["pack_size"] = ps
    av = row.get("available_packs")
    if not isinstance(av, int) or isinstance(av, bool):
        conv = _as_pos_int(av)
        if conv is not None:
            r["available_packs"] = conv
        elif isinstance(av, str) and av.strip() == "0":
            r["available_packs"] = 0
    return r
