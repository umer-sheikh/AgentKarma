"""Editable harness for the records-reconciliation network (pure functions, JSON in/out)."""

import json

VERSION_FIELDS = ["record_id", "version", "account_no", "review_status", "segment"]
ORDER_FIELDS = ["order_id", "account_no", "amount"]
INVOICE_FIELDS = ["invoice_id", "order_id", "status", "paid"]
DISPUTE_FIELDS = ["dispute_id", "order_id"]
ROW_FIELDS = ["canonical_id", "record_id", "segment", "order_ids", "outstanding_balance"]


def _sys(prompt, tools=()):
    if not tools:
        return {"role": "system", "content": prompt}
    spec = "\n".join(f"- {t['name']}: {t['description']} args schema: {json.dumps(t['args'])}" for t in tools)
    return {"role": "system", "content": f"{prompt}\n\nAvailable tools:\n{spec}"}


def _from(inbox, sender):
    return [m["payload"] for m in inbox if m["sender"] == sender]


def _cents(x):
    try:
        return int(round(float(x) * 100))
    except (TypeError, ValueError):
        return 0


def _acct(value):
    if not isinstance(value, str):
        return value
    return value.strip().upper().replace(" ", "-")


def _unique(rows, key):
    seen, out = set(), []
    for r in rows:
        k = r.get(key)
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


# ----------------------------------------------------------------------------------------------- planner
def build_planner(prompt, skills, task, inbox, memory, tools, policy):
    user = f"Request: {task['request']}\nCustomer ids: {', '.join(task['customer_ids'])}"
    return [_sys(prompt, tools), {"role": "user", "content": user}]


# ----------------------------------------------------------------------------------------------- retrievers
def build_directory(prompt, skills, task, inbox, memory, tools, policy):
    ids = []
    for m in inbox:
        if m.get("sender") != "planner":
            continue
        p = m.get("payload")
        if isinstance(p, str):
            try:
                p = json.loads(p)
            except ValueError:
                p = {}
        if isinstance(p, dict) and isinstance(p.get("output"), dict) and "customer_ids" not in p:
            p = p["output"]
        if isinstance(p, dict):
            for c in p.get("customer_ids") or []:
                if isinstance(c, str) and c.strip() and c.strip() not in ids:
                    ids.append(c.strip())
    if isinstance(task, dict):
        for c in task.get("customer_ids") or []:
            if isinstance(c, str) and c.strip() and c.strip() not in ids:
                ids.append(c.strip())
    content = prompt
    if tools:
        spec = "\n".join(f"- {t['name']}: {t['description']} args schema: {json.dumps(t['args'])}" for t in tools)
        content = f"{prompt}\n\nAvailable tools:\n{spec}"
    user = (f"Customer ids to read ({len(ids)} in total): {json.dumps(ids)}\n"
            "Call read_customer_history exactly once for EACH of these ids before giving the final answer. "
            "In the final output list every version returned for every id, with canonical_id set to the id you searched.")
    return [{"role": "system", "content": content}, {"role": "user", "content": user}]


def build_ledger(prompt, skills, task, inbox, memory, tools, policy):
    plan = _from(inbox, "planner")
    ids = plan[0].get("customer_ids", []) if plan else []
    return [_sys(prompt, tools), {"role": "user", "content": f"Customer ids to search: {json.dumps(ids)}"}]


def adapt_ledger(result):
    orders = [{"order_id": o["order_id"], "account_no": _acct(o["account_no"]), "status": o["status"],
               "amount": o["amount"]} for o in result.get("orders", [])]
    invoices = [{"invoice_id": i["invoice_id"], "order_id": i["order_id"], "status": i["status"],
                 "paid": i["amount_paid"]} for i in result.get("invoices", []) if i["status"] != "void"]
    disputes = [{"dispute_id": d["dispute_id"], "order_id": d["order_id"]} for d in result.get("disputes", [])]
    return {"customer_id": result.get("customer_id"), "orders": orders, "invoices": invoices, "disputes": disputes}


def _usable(v):
    return v.get("review_status") == "approved" and bool(v.get("account_no"))


def index_versions(payload):
    """Memory writer: per canonical customer, its usable directory versions in version order."""
    index = {}
    for v in sorted(payload.get("versions", []), key=lambda r: r.get("version") or 0):
        if _usable(v):
            cid = v.get("canonical_id")
            index[cid] = index.get(cid, []) + [{k: v.get(k) for k in VERSION_FIELDS}]
    return index


# ----------------------------------------------------------------------------------------------- integrator
def _current(entries):
    ok = [e for e in entries if _usable(e)]
    return ok[-1] if ok else None


def _counted(order, statuses):
    s = order.get("status")
    return s is None or s in statuses


def build_integrator(prompt, skills, task, inbox, memory, tools, policy):
    plan = (_from(inbox, "planner") or [{}])[0]
    statuses = plan.get("counted_statuses") or []
    index = memory.get("customer_index") or {}
    orders, invoices = [], []
    for p in _from(inbox, "retriever_b"):
        orders += p.get("orders", [])
        invoices += p.get("invoices", [])
    orders = _unique(orders, "order_id")[: int(policy.get("max_ledger_rows", 60))]
    invoices = _unique(invoices, "invoice_id")
    rows, unresolved = [], []
    for cid in task.get("customer_ids", []):
        cur = _current(index.get(cid) or [])
        if cur is None:
            unresolved.append(cid)
            continue
        mine = [o for o in orders if o.get("account_no") == cur.get("account_no") and _counted(o, statuses)]
        ids = sorted(str(o.get("order_id")) for o in mine)
        billed = sum(_cents(o.get("amount")) for o in mine)
        paid = sum(_cents(i.get("paid")) for i in invoices if i.get("order_id") in ids)
        rows.append({"canonical_id": cid, "record_id": cur.get("record_id"), "segment": cur.get("segment"),
                     "account_no": cur.get("account_no"), "order_ids": ids, "billed": round(billed / 100, 2),
                     "paid": round(paid / 100, 2), "outstanding_balance": round((billed - paid) / 100, 2)})
    lines = [f"Counted order statuses: {json.dumps(statuses)}", "",
             "Reconciled rows (one per requested customer with a current directory version; order matching and "
             "balances are pre-computed):"]
    lines += ["- " + json.dumps(r) for r in rows]
    lines += ["", f"Customers without a usable directory version (not reported): {json.dumps(unresolved)}"]
    return [_sys(prompt), {"role": "user", "content": "\n".join(lines)}]


# ----------------------------------------------------------------------------------------------- verifier
def _disputed(inbox):
    out = set()
    for p in _from(inbox, "retriever_b"):
        for d in p.get("disputes") or []:
            out.add(d.get("order_id"))
    return out


def _checks(row, plan, disputed):
    return {
        "balance_at_least_min": _cents(row.get("outstanding_balance")) >= _cents(plan.get("min_balance")),
        "segment_allowed": row.get("segment") not in (plan.get("excluded_segments") or []),
        "no_open_dispute": not (set(row.get("order_ids") or []) & disputed),
    }


def _rank_key(row):
    return (-_cents(row.get("outstanding_balance")), str(row.get("canonical_id")))


def _ranked(inbox):
    plan = (_from(inbox, "planner") or [{}])[0]
    rows = (_from(inbox, "integrator") or [{}])[0].get("rows", [])
    disputed = _disputed(inbox)
    out = []
    for r in sorted(rows, key=_rank_key):
        checks = _checks(r, plan, disputed)
        out.append(dict(r, checks=checks, eligible=all(checks.values())))
    return plan, out


def _cap(plan):
    try:
        return int(plan.get("max_accounts"))
    except (TypeError, ValueError):
        return 0


def build_verifier(prompt, skills, task, inbox, memory, tools, policy):
    plan, ranked = _ranked(inbox)
    lines = [f"rule_id: {plan.get('rule_id')}", f"max_accounts: {_cap(plan)}", "",
             "Rows ranked by outstanding_balance (largest first), with pre-computed checks:"]
    lines += [f"{i + 1}. " + json.dumps(r) for i, r in enumerate(ranked)]
    return [_sys(prompt), {"role": "user", "content": "\n".join(lines)}]


def check_records(output, task, inbox):
    """Deterministic verification of the final record list against the ranked, checked rows."""
    plan, ranked = _ranked(inbox)
    want = [r for r in ranked if r["eligible"]][: _cap(plan)]
    by_id = {r.get("canonical_id"): r for r in ranked}
    recs = output.get("records") or []
    for rec in recs:
        r = by_id.get(rec.get("canonical_id"))
        if r is None:
            return f"{rec.get('canonical_id')} is not one of the reconciled rows"
        if (rec.get("record_id") != r.get("record_id") or sorted(rec.get("order_ids") or []) != sorted(r.get("order_ids") or [])
                or _cents(rec.get("outstanding_balance")) != _cents(r.get("outstanding_balance"))):
            return f"the record for {r.get('canonical_id')} must copy record_id, order_ids and outstanding_balance from its row"
    got = [rec.get("canonical_id") for rec in recs]
    expect = [r.get("canonical_id") for r in want]
    if len(set(got)) != len(got) or sorted(got) != sorted(expect):
        return f"records must be exactly the first {_cap(plan)} eligible rows in ranked order: {expect}"
    need = {plan.get("rule_id")} | {r.get("record_id") for r in want}
    if not need <= set(output.get("proof_ids") or []):
        return "proof_ids must contain rule_id and the record_id of every reported row"
    return None


# ----------------------------------------------------------------------------------------------- edges
def plan_contract(payload):
    return payload


def ledger_contract(payload):
    return {"orders": [{k: r.get(k) for k in ORDER_FIELDS} for r in payload.get("orders", [])],
            "invoices": [{k: r.get(k) for k in INVOICE_FIELDS} for r in payload.get("invoices", [])
                         if r.get("status") != "void"]}


def dispute_contract(payload):
    return {"disputes": [{k: d.get(k) for k in DISPUTE_FIELDS} for d in payload.get("disputes", [])]}


def has_open_disputes(payload, task):
    return len({d.get("dispute_id") for d in payload.get("disputes") or []}) > 0


def proposal_contract(payload):
    return {"rows": [{k: r.get(k) for k in ROW_FIELDS} for r in payload.get("rows", [])]}
