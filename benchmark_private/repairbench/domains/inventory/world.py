"""PRIVATE (AgentRepairBench v2, inventory domain): world generator, reference solver, scorer, activation flags.

Self-contained, stdlib only (loaded by the evaluator via importlib under `python -I`).

Changes vs the v1 pilot (benchmark_private/repairbench/inventory_world.py):
- difficulty LEVELS 1..4 (products, suppliers, substitutes, stock density, budget slack, lead-time window,
  price revisions); the v1 pilot corresponds to level 2;
- vendor prices are VERSIONED: each vendor has a full base price sheet and later revision sheets (with an
  effective_date) that re-price some products. The price in effect for (supplier, product) is the one on the
  most recent sheet that lists the product;
- the scorer bills at the price in effect (scoring v2 otherwise unchanged: feasible AND optimal AND declared
  cost correct);
- activation flags are computed by simulating the network's deterministic glue under each fault's
  semantics (`simulate`) and scoring the resulting order. Worlds are never filtered by any method's outcome.
"""

import datetime
import hashlib
import json
import math
import random

DOMAIN = "inventory"
PREDICTION_KEYS = ("supplier_id", "product_id", "packs", "total_cost", "proof_ids")
METRIC_KEYS = ("success", "feasible", "valid_record", "proof_ok", "cost_correct")

FAMILIES = [("nitrile gloves", "NG", 0.11), ("AA batteries", "BA", 0.45), ("printer paper ream", "PP", 4.20),
            ("safety goggles", "SG", 3.10), ("cable ties", "CT", 0.06), ("hand sanitizer bottle", "HS", 2.40),
            ("sticky notes pad", "SN", 0.90), ("LED bulbs", "LB", 1.80)]
SUPPLIER_NAMES = ["Northwind", "Brightline", "Coastal", "Harbor", "Summit", "Keystone", "Pioneer", "Redwood",
                  "Bluegate", "Fairfield"]
PACK_SIZES = [6, 10, 12, 20, 24, 50]
TRUNC_ROWS = 3  # row budget of the context-policy fault (activation flag only)
BASE_DATE = datetime.date(2026, 1, 5)

# generator knobs per difficulty level (v1 pilot ~ level 2)
LEVELS = {
    1: {"n_products": 3, "n_allowed": [1, 2], "n_suppliers": 3, "p_stock": 0.85, "stock_packs": [4, 40],
        "units": [40, 200], "max_lead": [7, 12], "lead": [2, 12], "budget_slack": [1.15, 1.5],
        "n_revision_sheets": [1, 1], "n_revised": [0, 1], "p_no_discount": 0.25, "p_tight_lead": 0.15,
        "p_short_cheapest": 0.1, "min_options": 2},
    2: {"n_products": 4, "n_allowed": [2, 3], "n_suppliers": 3, "p_stock": 0.75, "stock_packs": [2, 40],
        "units": [40, 300], "max_lead": [5, 10], "lead": [2, 15], "budget_slack": [1.05, 1.45],
        "n_revision_sheets": [1, 1], "n_revised": [1, 2], "p_no_discount": 0.25, "p_tight_lead": 0.25,
        "p_short_cheapest": 0.3, "min_options": 3},
    3: {"n_products": 5, "n_allowed": [3, 4], "n_suppliers": 4, "p_stock": 0.7, "stock_packs": [2, 30],
        "units": [60, 400], "max_lead": [4, 9], "lead": [2, 14], "budget_slack": [1.0, 1.2],
        "n_revision_sheets": [1, 2], "n_revised": [1, 3], "p_no_discount": 0.2, "p_tight_lead": 0.35,
        "p_short_cheapest": 0.35, "min_options": 4},
    4: {"n_products": 6, "n_allowed": [3, 5], "n_suppliers": 5, "p_stock": 0.7, "stock_packs": [2, 30],
        "units": [80, 500], "max_lead": [3, 8], "lead": [2, 14], "budget_slack": [1.0, 1.08],
        "n_revision_sheets": [2, 2], "n_revised": [2, 3], "p_no_discount": 0.2, "p_tight_lead": 0.45,
        "p_short_cheapest": 0.4, "min_options": 5},
}


# ----------------------------------------------------------------------------------------------------------
# prices
def price_table(world, field="contract_price_per_pack", pick="latest"):
    """supplier_id -> product_id -> per-pack price. pick='latest': most recent sheet listing the product
    (the price in effect); pick='earliest': the oldest sheet listing it."""
    tab = {}
    for v in world["vendors"]:
        cur = {}
        for sh in sorted(v["price_sheets"], key=lambda s: s["effective_date"]):
            for p in sh["price_list"]:
                if pick == "latest" or p["product_id"] not in cur:
                    cur[p["product_id"]] = p[field]
        tab[v["supplier_id"]] = cur
    return tab


def options(world, field="contract_price_per_pack", pick="latest", check_stock=True):
    """All options (allowed product, supplier has a price, enough stock unless check_stock=False),
    regardless of lead/budget; sorted by (total_cost, stock record id)."""
    c = world["constraints"]
    q = c["required_units"]
    prices = price_table(world, field, pick)
    vend = {v["supplier_id"]: v for v in world["vendors"]}
    out = []
    for r in world["stock"]:
        if r["product_id"] not in c["allowed_product_ids"]:
            continue
        v = vend[r["supplier_id"]]
        price = prices[r["supplier_id"]].get(r["product_id"])
        if price is None:
            continue
        packs = math.ceil(q / r["pack_size"])
        if check_stock and packs > r["available_packs"]:
            continue
        out.append({"supplier_id": r["supplier_id"], "product_id": r["product_id"], "packs": packs,
                    "total_cost": round(packs * price, 2), "lead_time_days": v["lead_time_days"],
                    "stock_record_id": r["record_id"], "vendor_record_id": v["record_id"]})
    return sorted(out, key=lambda o: (o["total_cost"], o["stock_record_id"]))


def solve(world):
    """Independent reference: (optimal cost, all optimal options) by full enumeration."""
    c = world["constraints"]
    feas = [o for o in options(world)
            if o["lead_time_days"] <= c["max_lead_time_days"] and o["total_cost"] <= c["budget_usd"] + 1e-9]
    if not feas:
        return None, []
    best = feas[0]["total_cost"]
    return best, [o for o in feas if abs(o["total_cost"] - best) < 0.005]


# ----------------------------------------------------------------------------------------------------------
# deterministic simulation of the healthy network's glue (and of each fault's semantics) -> activation flags
def search_order_rows(world, limit=None):
    """Stock rows in the order the stock retriever emits them (allowed products in constraint order,
    records in stock order)."""
    rows = [r for p in world["constraints"]["allowed_product_ids"] for r in world["stock"] if r["product_id"] == p]
    return rows if limit is None else rows[:limit]


def simulate(world, field="contract_price_per_pack", pick="latest", max_rows=None, sort="total",
             strict_lead=False, check_lead=True, check_stock=True, option_cap=None, floor_packs=False):
    """Order produced by the network if every LLM step follows its instructions exactly."""
    c = world["constraints"]
    q = c["required_units"]
    prices = price_table(world, field, pick)
    vend = {v["supplier_id"]: v for v in world["vendors"]}
    quotes = []
    for r in search_order_rows(world, max_rows):
        v = vend[r["supplier_id"]]
        price = prices[r["supplier_id"]].get(r["product_id"])
        if price is None:
            continue
        packs = (q // r["pack_size"]) if floor_packs else math.ceil(q / r["pack_size"])
        if check_stock and packs > r["available_packs"]:
            continue
        quotes.append({"supplier_id": r["supplier_id"], "product_id": r["product_id"], "packs": packs,
                       "price_per_pack": price, "total_cost": round(packs * price, 2),
                       "lead_time_days": v["lead_time_days"], "available_packs": r["available_packs"],
                       "stock_record_id": r["record_id"], "vendor_record_id": v["record_id"]})
    quotes.sort(key=lambda x: x["total_cost"] if sort == "total" else x["price_per_pack"])
    if option_cap is not None and not (0 < len(quotes) <= option_cap):
        return None
    for o in quotes:
        if o["total_cost"] > c["budget_usd"]:
            continue
        if check_lead and (o["lead_time_days"] > c["max_lead_time_days"]
                           or (strict_lead and o["lead_time_days"] >= c["max_lead_time_days"])):
            continue
        if check_stock and o["packs"] > o["available_packs"]:
            continue
        return {"supplier_id": o["supplier_id"], "product_id": o["product_id"], "packs": o["packs"],
                "total_cost": o["total_cost"],
                "proof_ids": [o["stock_record_id"], o["vendor_record_id"], c["record_id"]]}
    return None


def _fails(world, **kw):
    return score(simulate(world, **kw) or {}, world)["success"] == 0.0


def activation_flags(world):
    """Structural, per-world: does each fault's semantics (applied to the deterministic glue) change the
    outcome? Names are referenced by mutations.py."""
    n_sup = len(world["suppliers"])
    return {
        "healthy_glue_ok": not _fails(world),
        "pack_size_gt1": any(r["pack_size"] > 1 for r in world["stock"]),
        "list_price_changes_outcome": _fails(world, field="list_price_per_pack"),
        "optimal_beyond_first_rows": _fails(world, max_rows=TRUNC_ROWS),
        "earliest_sheet_changes_outcome": _fails(world, pick="earliest"),
        "cheapest_violates_lead": _fails(world, check_lead=False),
        "options_exceed_supplier_count": _fails(world, option_cap=n_sup),
        "short_stock_option_cheaper": _fails(world, check_stock=False),
        "prices_required": True,
        "units_required": True,
        "optimal_lead_at_limit": _fails(world, strict_lead=True),
        "pack_price_order_changes_outcome": _fails(world, sort="pack_price"),
        "floor_packs_changes_outcome": _fails(world, floor_packs=True),
        "n_stock_feasible_options": len(options(world)),
        "n_suppliers": n_sup,
    }


# ----------------------------------------------------------------------------------------------------------
# generation
def _date(days):
    return (BASE_DATE + datetime.timedelta(days=days)).isoformat()


def gen_world(seed, world_id, level=2):
    k = LEVELS[level]
    for attempt in range(2000):
        rng = random.Random(f"arb2-inventory:{level}:{seed}:{attempt}")
        fam, pre, unit_price = rng.choice(FAMILIES)
        pids = []
        for _ in range(100):
            p = f"{pre}-{rng.randint(100, 999)}"
            if p not in pids:
                pids.append(p)
            if len(pids) == k["n_products"]:
                break
        n_allowed = rng.randint(*k["n_allowed"])
        allowed = [pids[0]] + sorted(rng.sample(pids[1:], k=n_allowed - 1))
        names = rng.sample(SUPPLIER_NAMES, k["n_suppliers"])
        sids = [f"SUP-{rng.randint(1000, 9999)}" for _ in names]
        if len(set(sids)) < len(sids):
            continue
        stock, pack_of = [], {}
        for s in sids:
            for p in pids:
                if rng.random() < k["p_stock"]:
                    ps = rng.choice(PACK_SIZES)
                    pack_of[(s, p)] = ps
                    stock.append({"record_id": f"STK-{rng.randint(10000, 99999)}", "supplier_id": s, "product_id": p,
                                  "available_packs": rng.randint(*k["stock_packs"]), "pack_size": ps})
        rng.shuffle(stock)
        vendors = []
        for s in sids:
            disc = 0.0 if rng.random() < k["p_no_discount"] else rng.uniform(0.05, 0.35)
            base = []
            for p in pids:
                ps = pack_of.get((s, p), rng.choice(PACK_SIZES))
                lp = round(unit_price * ps * rng.uniform(0.85, 1.25), 2)
                base.append({"product_id": p, "list_price_per_pack": lp,
                             "contract_price_per_pack": round(lp * (1 - disc), 2)})
            day = rng.randint(0, 40)
            sheets = [{"sheet_id": f"PS-{rng.randint(10000, 99999)}", "effective_date": _date(day), "price_list": base}]
            last = {x["product_id"]: x for x in base}
            for _ in range(rng.randint(*k["n_revision_sheets"])):
                day += rng.randint(20, 90)
                n_rev = rng.randint(*k["n_revised"])
                if n_rev == 0:
                    continue
                rev = []
                for p in sorted(rng.sample(pids, k=min(n_rev, len(pids))), key=pids.index):
                    lp = round(last[p]["list_price_per_pack"] * rng.choice([rng.uniform(0.75, 0.92), rng.uniform(1.08, 1.3)]), 2)
                    x = {"product_id": p, "list_price_per_pack": lp, "contract_price_per_pack": round(lp * (1 - disc), 2)}
                    rev.append(x)
                    last[p] = x
                sheets.append({"sheet_id": f"PS-{rng.randint(10000, 99999)}", "effective_date": _date(day),
                               "price_list": rev})
            vendors.append({"record_id": f"VND-{rng.randint(10000, 99999)}", "supplier_id": s,
                            "supplier_name": names[sids.index(s)], "lead_time_days": rng.randint(*k["lead"]),
                            "price_sheets": sheets})
        q = rng.randint(*k["units"])
        world = {"world_id": world_id, "seed": seed, "level": level, "family": fam, "products": pids,
                 "suppliers": sids, "stock": stock, "vendors": vendors,
                 "constraints": {"record_id": f"CON-{rng.randint(10000, 99999)}", "required_units": q,
                                 "budget_usd": 0.0, "max_lead_time_days": rng.randint(*k["max_lead"]),
                                 "allowed_product_ids": allowed}}
        ids = ([r["record_id"] for r in stock] + [v["record_id"] for v in vendors]
               + [sh["sheet_id"] for v in vendors for sh in v["price_sheets"]])
        if len(ids) != len(set(ids)):
            continue
        c = world["constraints"]
        if rng.random() < k["p_short_cheapest"]:
            # short stock: the cheapest lead-feasible option (ignoring stock) is a few packs short
            loose = [o for o in options(world, check_stock=False) if o["lead_time_days"] <= c["max_lead_time_days"]]
            if loose:
                row = next(r for r in stock if r["record_id"] == loose[0]["stock_record_id"])
                row["available_packs"] = min(row["available_packs"], max(1, loose[0]["packs"] - rng.randint(1, 3)))
        opts = options(world)
        if len(opts) < k["min_options"]:
            continue
        if rng.random() < k["p_tight_lead"]:
            # tight lead window: the cheapest stock-feasible option sits exactly at the lead-time limit
            c["max_lead_time_days"] = opts[0]["lead_time_days"]
        lead_ok = [o for o in opts if o["lead_time_days"] <= c["max_lead_time_days"]]
        if not lead_ok:
            continue
        c["budget_usd"] = max(lead_ok[0]["total_cost"], round(lead_ok[0]["total_cost"] * rng.uniform(*k["budget_slack"]), 2))
        best, opt = solve(world)
        if best is None:
            continue
        world["request"] = (f"Purchase at least {q} units of {fam} (catalog product {pids[0]}). You may use an "
                            f"acceptable substitute product if the constraints allow it. Choose ONE supplier and "
                            f"ONE product, and minimize total cost while meeting all constraints.")
        return world
    raise RuntimeError(f"could not generate world {world_id} (level {level})")


def public_world(w):
    """Tool environment + public task (no optimal answers, no flags)."""
    pw = {k: w[k] for k in ("world_id", "family", "products", "suppliers", "stock", "constraints")}
    pw["vendors"] = [{k: v[k] for k in ("record_id", "supplier_id", "lead_time_days", "price_sheets")}
                     for v in w["vendors"]]
    pw["public_task"] = {"request": w["request"], "supplier_ids": list(w["suppliers"]), "product_ids": list(w["products"])}
    return pw


def world_hash(w):
    return hashlib.sha256(json.dumps({k: w[k] for k in ("stock", "vendors", "constraints")},
                                     sort_keys=True).encode()).hexdigest()


# ----------------------------------------------------------------------------------------------------------
def score(pred, world):
    """Independent scorer (v2). success = feasible AND optimal cost (ties accepted) AND declared cost correct,
    with cost billed at the contract price in effect (most recent sheet listing the product)."""
    best, opt = solve(world)
    c = world["constraints"]
    out = {"success": 0.0, "feasible": 0.0, "valid_record": 0.0, "proof_ok": 0.0, "cost_correct": 0.0, "cost_gap": None}
    if not isinstance(pred, dict):
        return out
    s, p = pred.get("supplier_id"), pred.get("product_id")
    try:
        packs = int(pred.get("packs"))
    except (TypeError, ValueError):
        return out
    rec = next((r for r in world["stock"] if r["supplier_id"] == s and r["product_id"] == p), None)
    v = next((v for v in world["vendors"] if v["supplier_id"] == s), None)
    if rec is None or v is None or p not in c["allowed_product_ids"]:
        return out
    price = price_table(world)[s].get(p)
    if price is None:
        return out
    out["valid_record"] = 1.0
    cost = round(packs * price, 2)
    feasible = (packs * rec["pack_size"] >= c["required_units"] and packs <= rec["available_packs"]
                and v["lead_time_days"] <= c["max_lead_time_days"] and cost <= c["budget_usd"] + 1e-9)
    out["feasible"] = float(feasible)
    out["cost_gap"] = round(cost - best, 2)
    try:
        declared = float(pred.get("total_cost"))
    except (TypeError, ValueError):
        declared = None
    out["cost_correct"] = float(declared is not None and abs(declared - cost) <= 0.01)
    out["success"] = float(feasible and abs(cost - best) < 0.005 and out["cost_correct"] == 1.0)
    proof = set(pred.get("proof_ids") or [])
    out["proof_ok"] = float({rec["record_id"], v["record_id"]} <= proof)
    return out
