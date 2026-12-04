"""PRIVATE: records-reconciliation world for AgentRepairBench v2 (stdlib only, self-contained).

A world is a small customer master + ledger:
  - a customer directory with record versions per canonical customer (review status, possibly missing
    account numbers, account re-issues, segment changes);
  - decoy customers that share a billing name with requested customers;
  - an order/invoice ledger indexed by billing name (rows of same-name customers and of superseded
    accounts appear together; some legacy rows carry non-canonical account formatting);
  - open disputes on some orders;
  - reconciliation rules (counted order statuses, minimum balance, excluded segments, report cap).

The answer is a short list of reconciled records (<= 8 rows). The reference `solve` runs SQL on an
in-memory sqlite database; `solve_py` is an independent pure-Python path (also used, with switches, to
compute structural activation flags). Worlds are only rejected for structural reasons.
"""

import hashlib
import json
import random
import sqlite3

DOMAIN = "records"
PREDICTION_KEYS = ("records", "proof_ids")
METRIC_KEYS = ("success", "precision", "recall", "id_set_correct", "proof_ok")

# generator knobs per difficulty level (ranges are inclusive)
LEVELS = {
    1: {"n_customers": [2, 3], "n_decoys": [0, 1], "n_versions": [1, 2], "p_unapproved": 0.15, "p_incomplete": 0.15,
        "p_account_change": 0.5, "orders_current": [1, 2], "orders_other": [0, 1], "orders_decoy": [1, 2],
        "p_legacy_format": 0.2, "p_partial": 0.35, "p_void": 0.25, "p_one_dispute": 0.4, "p_two_disputes": 0.1,
        "p_equal_min": 0.25, "p_below_min": 0.3, "p_cap_binds": 0.5, "max_retrieved_orders": 16},
    2: {"n_customers": [4, 5], "n_decoys": [1, 1], "n_versions": [1, 3], "p_unapproved": 0.2, "p_incomplete": 0.2,
        "p_account_change": 0.5, "orders_current": [2, 3], "orders_other": [0, 2], "orders_decoy": [1, 2],
        "p_legacy_format": 0.2, "p_partial": 0.35, "p_void": 0.25, "p_one_dispute": 0.6, "p_two_disputes": 0.15,
        "p_equal_min": 0.3, "p_below_min": 0.2, "p_cap_binds": 0.95, "max_retrieved_orders": 24},
    3: {"n_customers": [5, 6], "n_decoys": [1, 2], "n_versions": [2, 3], "p_unapproved": 0.25, "p_incomplete": 0.25,
        "p_account_change": 0.6, "orders_current": [2, 3], "orders_other": [1, 2], "orders_decoy": [1, 3],
        "p_legacy_format": 0.25, "p_partial": 0.4, "p_void": 0.3, "p_one_dispute": 0.45, "p_two_disputes": 0.25,
        "p_equal_min": 0.3, "p_below_min": 0.3, "p_cap_binds": 0.95, "max_retrieved_orders": 32},
    4: {"n_customers": [6, 7], "n_decoys": [2, 3], "n_versions": [2, 4], "p_unapproved": 0.3, "p_incomplete": 0.3,
        "p_account_change": 0.6, "orders_current": [2, 4], "orders_other": [1, 2], "orders_decoy": [1, 3],
        "p_legacy_format": 0.3, "p_partial": 0.4, "p_void": 0.3, "p_one_dispute": 0.45, "p_two_disputes": 0.3,
        "p_equal_min": 0.3, "p_below_min": 0.3, "p_cap_binds": 0.95, "max_retrieved_orders": 40},
}

NAMES = ["Harbor Supply", "Northwind Traders", "Bluefield Foods", "Summit Office", "Redwood Clinic", "Keystone Tools",
         "Pioneer Labs", "Coastal Print", "Brightline Media", "Granite Works", "Maple Dental", "Orchard Cafe",
         "Silverline Freight", "Juniper Studio", "Lakeside Hotel", "Copperleaf Farms", "Ironbridge Motors",
         "Willow Pharmacy"]
SEGMENTS = ["retail", "wholesale", "partner", "internal"]
ORDER_STATUSES = ["shipped"] * 5 + ["open"] * 3 + ["cancelled"] * 2

# fault-relevant constants mirrored here only to compute activation flags (never shown to agents)
TRUNC_ROWS = 8          # integrator ledger-row budget in the context-budget variant
ROUTE_MIN_FAULTY = 2    # dispute-routing bound in the routing variant (healthy bound: 1)


# ----------------------------------------------------------------------------------------------- helpers
def _norm(acct):
    return acct.strip().upper().replace(" ", "-") if isinstance(acct, str) else acct


def _cents(x):
    return int(round(float(x) * 100))


def _cust(w, cid):
    return next(c for c in w["customers"] if c["canonical_id"] == cid)


def retrieved(w):
    """Ledger rows in the order a ledger retriever receives them: one name-indexed search per requested
    customer (request order), rows in ledger order, first occurrence kept."""
    orders, seen = [], set()
    for cid in w["customer_ids"]:
        names = {v["name"] for v in _cust(w, cid)["versions"]}
        for o in w["orders"]:
            if o["customer_name"] in names and o["order_id"] not in seen:
                seen.add(o["order_id"])
                orders.append(o)
    ids = {o["order_id"] for o in orders}
    disputes = [d for d in w["disputes"] if d["order_id"] in ids]
    return orders, disputes


# ----------------------------------------------------------------------------------------------- pure-Python path
def candidates(w, *, pick="latest", validity=True, paid_field="amount_paid", ignore_order_status=False,
               ignore_void=False, normalize=True, truncate=None):
    """One reconciled row per requested customer that has a current version (pure Python).
    Keyword switches emulate alternative (non-reference) semantics for activation flags."""
    r = w["rules"]
    orders, _ = retrieved(w)
    if truncate is not None:
        orders = orders[:truncate]
    inv_by_order = {}
    for i in w["invoices"]:
        inv_by_order.setdefault(i["order_id"], []).append(i)
    rows = []
    for cid in w["customer_ids"]:
        vs = sorted(_cust(w, cid)["versions"], key=lambda v: v["version"])
        usable = [v for v in vs if v["review_status"] == "approved" and v["account_no"]] if validity else vs
        if not usable:
            continue
        cur = usable[-1] if pick == "latest" else usable[0]
        acct = cur["account_no"]
        mine = []
        for o in orders:
            a = _norm(o["account_no"]) if normalize else o["account_no"]
            if acct is not None and a == acct and (ignore_order_status or o["status"] in r["counted_statuses"]):
                mine.append(o)
        billed = sum(_cents(o["amount"]) for o in mine)
        paid = sum(_cents(i[paid_field]) for o in mine for i in inv_by_order.get(o["order_id"], [])
                   if ignore_void or i["status"] != "void")
        rows.append({"canonical_id": cid, "record_id": cur["record_id"], "account_no": acct, "segment": cur["segment"],
                     "order_ids": sorted(o["order_id"] for o in mine), "balance_cents": billed - paid})
    return rows


def select(w, rows, *, check_segment=True, route_min=1, strict_min=False, rank_desc=True):
    r = w["rules"]
    _, disputes = retrieved(w)
    disputed = {d["order_id"] for d in disputes} if len(disputes) >= route_min else set()
    lo = _cents(r["min_balance"])
    ok = [x for x in rows
          if (x["balance_cents"] > lo if strict_min else x["balance_cents"] >= lo)
          and (not check_segment or x["segment"] not in r["excluded_segments"])
          and not (set(x["order_ids"]) & disputed)]
    ok.sort(key=lambda x: ((-x["balance_cents"] if rank_desc else x["balance_cents"]), x["canonical_id"]))
    return ok[: r["max_accounts"]]


def _out(rows):
    return [{"canonical_id": x["canonical_id"], "record_id": x["record_id"], "order_ids": list(x["order_ids"]),
             "outstanding_balance": round(x["balance_cents"] / 100, 2)} for x in rows]


def solve_py(w, cand_kw=None, sel_kw=None):
    return _out(select(w, candidates(w, **(cand_kw or {})), **(sel_kw or {})))


# ----------------------------------------------------------------------------------------------- SQL reference
_SQL = """
WITH usable AS (
  SELECT * FROM versions WHERE review_status = 'approved' AND account_no IS NOT NULL AND account_no <> ''),
cur AS (
  SELECT u.* FROM usable u JOIN requested q ON q.cid = u.cid
  WHERE u.version = (SELECT MAX(u2.version) FROM usable u2 WHERE u2.cid = u.cid)),
mo AS (
  SELECT c.cid, o.order_id, o.amount_cents FROM cur c
  JOIN orders o ON UPPER(REPLACE(TRIM(o.account_no), ' ', '-')) = c.account_no
  WHERE o.status IN (SELECT status FROM counted)),
paid AS (
  SELECT mo.cid, SUM(i.paid_cents) AS p FROM mo JOIN invoices i ON i.order_id = mo.order_id
  WHERE i.status <> 'void' GROUP BY mo.cid),
bal AS (
  SELECT c.cid, c.record_id, c.segment,
         COALESCE((SELECT SUM(mo.amount_cents) FROM mo WHERE mo.cid = c.cid), 0)
         - COALESCE((SELECT paid.p FROM paid WHERE paid.cid = c.cid), 0) AS bal
  FROM cur c)
SELECT b.cid, b.record_id, b.bal FROM bal b
WHERE b.bal >= (SELECT min_cents FROM rules)
  AND b.segment NOT IN (SELECT segment FROM excluded)
  AND NOT EXISTS (SELECT 1 FROM mo JOIN disputes d ON d.order_id = mo.order_id WHERE mo.cid = b.cid)
ORDER BY b.bal DESC, b.cid ASC
LIMIT (SELECT max_accounts FROM rules)
"""


def solve(w):
    """Independent reference (SQL on in-memory sqlite): the final reconciled record list."""
    db = sqlite3.connect(":memory:")
    try:
        c = db.cursor()
        c.executescript("""
            CREATE TABLE versions (cid TEXT, record_id TEXT, version INTEGER, account_no TEXT, review_status TEXT,
                                   segment TEXT);
            CREATE TABLE requested (cid TEXT);
            CREATE TABLE orders (order_id TEXT, account_no TEXT, amount_cents INTEGER, status TEXT);
            CREATE TABLE invoices (invoice_id TEXT, order_id TEXT, paid_cents INTEGER, status TEXT);
            CREATE TABLE disputes (order_id TEXT);
            CREATE TABLE counted (status TEXT);
            CREATE TABLE excluded (segment TEXT);
            CREATE TABLE rules (min_cents INTEGER, max_accounts INTEGER);
        """)
        for cu in w["customers"]:
            for v in cu["versions"]:
                c.execute("INSERT INTO versions VALUES (?,?,?,?,?,?)", (cu["canonical_id"], v["record_id"], v["version"],
                                                                        v["account_no"], v["review_status"], v["segment"]))
        c.executemany("INSERT INTO requested VALUES (?)", [(x,) for x in w["customer_ids"]])
        c.executemany("INSERT INTO orders VALUES (?,?,?,?)",
                      [(o["order_id"], o["account_no"], _cents(o["amount"]), o["status"]) for o in w["orders"]])
        c.executemany("INSERT INTO invoices VALUES (?,?,?,?)",
                      [(i["invoice_id"], i["order_id"], _cents(i["amount_paid"]), i["status"]) for i in w["invoices"]])
        c.executemany("INSERT INTO disputes VALUES (?)", [(d["order_id"],) for d in w["disputes"]])
        r = w["rules"]
        c.executemany("INSERT INTO counted VALUES (?)", [(s,) for s in r["counted_statuses"]])
        c.executemany("INSERT INTO excluded VALUES (?)", [(s,) for s in r["excluded_segments"]])
        c.execute("INSERT INTO rules VALUES (?,?)", (_cents(r["min_balance"]), r["max_accounts"]))
        out = []
        for cid, rec, bal in c.execute(_SQL).fetchall():
            ids = [x for (x,) in db.execute("""
                SELECT o.order_id FROM versions v JOIN orders o ON UPPER(REPLACE(TRIM(o.account_no), ' ', '-')) = v.account_no
                WHERE v.record_id = ? AND o.status IN (SELECT status FROM counted) ORDER BY o.order_id""", (rec,))]
            out.append({"canonical_id": cid, "record_id": rec, "order_ids": ids, "outstanding_balance": round(bal / 100, 2)})
        return out
    finally:
        db.close()


# ----------------------------------------------------------------------------------------------- generator
def _ids(rng, prefix, n, used):
    out = []
    for _ in range(n * 50):
        if len(out) == n:
            break
        x = f"{prefix}-{rng.randint(10000, 99999)}"
        if x not in used:
            used.add(x)
            out.append(x)
    return out


def _legacy(rng, acct):
    return rng.choice([acct.lower(), acct.replace("-", " "), " " + acct.lower()])


def _make_customer(rng, K, name, used, segment=None):
    cid = _ids(rng, "CUS", 1, used)[0]
    nv = rng.randint(*K["n_versions"])
    acct = _ids(rng, "ACC", 1, used)[0]
    seg = segment or rng.choice(["retail", "retail", "wholesale", "wholesale", "partner", "internal"])
    versions = []
    for v in range(1, nv + 1):
        if v > 1 and rng.random() < K["p_account_change"]:
            acct = _ids(rng, "ACC", 1, used)[0]
        if v > 1 and rng.random() < 0.2:
            seg = rng.choice(SEGMENTS)
        status = "approved"
        if rng.random() < K["p_unapproved"]:
            status = rng.choice(["pending", "rejected"])
        account = None if rng.random() < K["p_incomplete"] else acct
        versions.append({"record_id": _ids(rng, "DIR", 1, used)[0], "version": v, "name": name, "account_no": account,
                         "review_status": status, "segment": seg,
                         "updated_on": f"2026-{rng.randint(1, 9):02d}-{rng.randint(10, 28):02d}"})
    return {"canonical_id": cid, "versions": versions}


def _current(cu):
    us = [v for v in sorted(cu["versions"], key=lambda v: v["version"]) if v["review_status"] == "approved" and v["account_no"]]
    return us[-1] if us else None


def gen_world(seed, world_id, level=2):
    K = LEVELS[level]
    for attempt in range(2000):
        rng = random.Random(seed * 7919 + attempt)
        used = set()
        names = rng.sample(NAMES, rng.randint(*K["n_customers"]))
        req = [_make_customer(rng, K, n, used) for n in names]
        n_dec = rng.randint(*K["n_decoys"])
        dec = [_make_customer(rng, K, rng.choice(names), used) for _ in range(n_dec)]
        customers = req + dec
        rng.shuffle(customers)
        orders, invoices = [], []
        req_ids = {c["canonical_id"] for c in req}
        for cu in customers:
            cur = _current(cu)
            accts = []
            for v in cu["versions"]:
                # every account ever issued (also on unapproved / incomplete versions) can carry orders
                a = v["account_no"]
                if a and a not in accts:
                    accts.append(a)
            # a version with a missing account still had an account issued in the source system
            for a in accts:
                if cu["canonical_id"] not in req_ids:
                    n = rng.randint(*K["orders_decoy"])
                elif cur is not None and a == cur["account_no"]:
                    n = rng.randint(*K["orders_current"])
                else:
                    n = rng.randint(*K["orders_other"])
                for oid in _ids(rng, "ORD", n, used):
                    status = rng.choice(ORDER_STATUSES)
                    amount = rng.randint(4000, 90000) / 100
                    shown = _legacy(rng, a) if rng.random() < K["p_legacy_format"] else a
                    orders.append({"order_id": oid, "account_no": shown, "customer_name": cu["versions"][0]["name"],
                                   "amount": amount, "status": status})
                    if rng.random() < (0.85 if status != "cancelled" else 0.3):
                        u = rng.random()
                        if u < 0.25:
                            paid = amount
                        elif u < 0.25 + K["p_partial"]:
                            paid = rng.randint(100, max(101, _cents(amount) - 100)) / 100
                        else:
                            paid = 0.0
                        st = "posted"
                        if rng.random() < K["p_void"]:
                            st, paid = "void", (paid if paid > 0 else round(amount / 2, 2))
                        invoices.append({"invoice_id": _ids(rng, "INV", 1, used)[0], "order_id": oid,
                                         "amount_billed": amount, "amount_paid": paid, "status": st})
        rng.shuffle(orders)
        inv_ids = {i["order_id"] for i in invoices}
        assert len(inv_ids) == len(invoices)
        world = {"world_id": world_id, "seed": seed, "level": level, "customers": customers, "orders": orders,
                 "invoices": invoices, "disputes": [], "customer_ids": [c["canonical_id"] for c in req]}
        ret, _ = retrieved(world)
        if len(ret) > K["max_retrieved_orders"]:
            continue
        counted = rng.choice([["shipped"], ["open", "shipped"], ["open", "shipped"]])
        excluded = rng.choice([["internal"], ["internal"], ["internal", "partner"]])
        world["rules"] = {"rule_id": _ids(rng, "RUL", 1, used)[0], "counted_statuses": counted,
                          "excluded_segments": excluded, "min_balance": 0.0, "max_accounts": 99}
        rows = candidates(world)
        # disputes: mostly on counted orders of otherwise reportable customers
        top = sorted([x for x in rows if x["segment"] not in excluded and x["balance_cents"] > 0],
                     key=lambda x: -x["balance_cents"])[:2]
        hot = [oid for x in top for oid in x["order_ids"]]
        u = rng.random()
        nd = 1 if u < K["p_one_dispute"] else (2 if u < K["p_one_dispute"] + K["p_two_disputes"] else 0)
        chosen = []
        for _ in range(nd):
            pool = hot if (hot and rng.random() < 0.65) else [o["order_id"] for o in ret]
            pool = [o for o in pool if o not in chosen]
            if pool:
                chosen.append(rng.choice(pool))
        world["disputes"] = [{"dispute_id": d, "order_id": o,
                              "opened_on": f"2026-{rng.randint(1, 9):02d}-{rng.randint(10, 28):02d}"}
                             for d, o in zip(_ids(rng, "DSP", len(chosen), used), chosen, strict=False)]
        disputed = set(chosen)
        elig = sorted([x for x in rows if x["segment"] not in excluded and not (set(x["order_ids"]) & disputed)
                       and x["balance_cents"] > 0], key=lambda x: x["balance_cents"])
        if not elig:
            continue
        if len({x["balance_cents"] for x in elig}) != len(elig):
            continue  # ties among eligible balances: avoid ambiguous ranking
        eb = [x["balance_cents"] for x in elig]
        equal = rng.random() < K["p_equal_min"]
        if equal:
            lo = rng.choice(eb[: max(1, len(eb) - 1)] if len(eb) > 1 else eb)  # threshold equal to a balance
        elif len(eb) > 1 and rng.random() < K["p_below_min"]:
            lo = rng.randint(eb[0] + 1, eb[1])  # exactly the smallest eligible balance falls below
        else:
            lo = rng.randint(min(100, eb[0]), eb[0])
        world["rules"]["min_balance"] = round(lo / 100, 2)
        passing = [b for b in eb if b >= lo]
        if not equal and len(passing) >= 2 and rng.random() < K["p_cap_binds"]:
            cap = rng.randint(1, len(passing) - 1)
        else:
            cap = len(passing) + rng.randint(0, 2)
        world["rules"]["max_accounts"] = cap
        ref = solve(world)
        if not ref or len(ref) > 8 or ref != solve_py(world):
            continue
        all_ids = ([v["record_id"] for c in customers for v in c["versions"]] + [c["canonical_id"] for c in customers]
                   + [o["order_id"] for o in orders] + [i["invoice_id"] for i in invoices])
        if len(all_ids) != len(set(all_ids)):
            continue
        ids = ", ".join(world["customer_ids"])
        world["public_task"] = {
            "request": (f"Reconcile the customer accounts {ids}. For each canonical customer use its current directory "
                        f"record version, match its ledger orders and payments, compute the outstanding balance, and "
                        f"report the reconciled records required by the reconciliation rules."),
            "customer_ids": list(world["customer_ids"])}
        return world
    raise RuntimeError(f"could not generate world {world_id}")


def public_world(w):
    """Tool environment + public task (no reference answers, no flags)."""
    return {"rules": dict(w["rules"]), "customers": w["customers"], "orders": w["orders"], "invoices": w["invoices"],
            "disputes": w["disputes"], "public_task": w["public_task"]}


def world_hash(w):
    body = {k: w[k] for k in ("rules", "customers", "orders", "invoices", "disputes", "customer_ids")}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


# ----------------------------------------------------------------------------------------------- flags
def activation_flags(w):
    def as_set(rows):
        return sorted(json.dumps(r, sort_keys=True) for r in rows)

    ref = as_set(solve_py(w))

    def differs(cand_kw=None, sel_kw=None):
        return as_set(solve_py(w, cand_kw, sel_kw)) != ref

    ret, disp = retrieved(w)
    rows = candidates(w)
    return {
        "n_requested": len(w["customer_ids"]),
        "n_reported": len(ref),
        "n_candidates": len(rows),
        "n_retrieved_orders": len(ret),
        "n_retrieved_disputes": len(disp),
        "always": True,
        # serialization: order status not forwarded -> every order on the current account counts
        "order_status_matters": differs({"ignore_order_status": True}),
        # field mapping: payments read from the billed amount
        "billed_vs_paid_matters": differs({"paid_field": "amount_billed"}),
        # context budget: only the first TRUNC_ROWS retrieved ledger rows reach the integrator
        "rows_beyond_budget_matter": differs({"truncate": TRUNC_ROWS}),
        # memory: the oldest usable version is used instead of the latest
        "older_version_matters": differs({"pick": "oldest"}),
        # verifier predicate: excluded segments not enforced
        "segment_rule_matters": differs(None, {"check_segment": False}),
        # routing: dispute notice delivered only with >= ROUTE_MIN_FAULTY disputes
        "single_dispute_matters": differs(None, {"route_min": ROUTE_MIN_FAULTY}),
        # void invoices counted as payments
        "void_payment_matters": differs({"ignore_void": True}),
        # latest version used regardless of review status / missing account
        "unusable_latest_matters": differs({"validity": False}),
        # ledger account formatting not normalized
        "account_format_matters": differs({"normalize": False}),
        # balance exactly at the minimum excluded
        "balance_at_min_matters": differs(None, {"strict_min": True}),
        # report cap filled from the wrong end of the ranking
        "rank_direction_matters": differs(None, {"rank_desc": False}),
    }


# ----------------------------------------------------------------------------------------------- scoring
def _row_key(r):
    try:
        ids = r.get("order_ids") or []
        if not isinstance(ids, list):
            return None
        return (str(r.get("canonical_id")), str(r.get("record_id")), tuple(sorted(str(x) for x in ids)),
                _cents(r.get("outstanding_balance")))
    except (TypeError, ValueError, AttributeError):
        return None


def score(pred, w):
    """success = the reported record list equals the reference set exactly (order-insensitive), with correct
    record_id, matched order ids and outstanding balance (to the cent) for every customer."""
    ref = solve(w)
    out = {"success": 0.0, "precision": 0.0, "recall": 0.0, "id_set_correct": 0.0, "proof_ok": 0.0}
    if not isinstance(pred, dict):
        return out
    recs = pred.get("records")
    if not isinstance(recs, list):
        return out
    keys = [_row_key(r) if isinstance(r, dict) else None for r in recs]
    ref_keys = {_row_key(r) for r in ref}
    good = [k for k in keys if k is not None and k in ref_keys]
    n_good = len(set(good))
    out["precision"] = n_good / len(keys) if keys else 0.0
    out["recall"] = n_good / len(ref_keys) if ref_keys else 0.0
    cids = [k[0] for k in keys if k is not None]
    out["id_set_correct"] = float(None not in keys and len(cids) == len(set(cids))
                                  and set(cids) == {r["canonical_id"] for r in ref})
    out["success"] = float(None not in keys and len(keys) == len(set(keys)) and set(keys) == ref_keys)
    proof = pred.get("proof_ids")
    proof = set(str(x) for x in proof) if isinstance(proof, list) else set()
    out["proof_ok"] = float({w["rules"]["rule_id"]} | {r["record_id"] for r in ref} <= proof)
    return out
