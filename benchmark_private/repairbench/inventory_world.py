"""PRIVATE: inventory world generator and independent reference solver/scorer.

Worlds are generated from integer seeds; the solver enumerates every (supplier, product) option.
Activation flags describe structural properties of a world (used to verify that faults can matter);
worlds are never filtered by any method's performance.
"""

import math
import random

FAMILIES = [("nitrile gloves", "NG", 0.11), ("AA batteries", "BA", 0.45), ("printer paper ream", "PP", 4.20),
            ("safety goggles", "SG", 3.10), ("cable ties", "CT", 0.06), ("hand sanitizer bottle", "HS", 2.40),
            ("sticky notes pad", "SN", 0.90), ("LED bulbs", "LB", 1.80)]
SUPPLIER_NAMES = ["Northwind", "Brightline", "Coastal", "Harbor", "Summit", "Keystone", "Pioneer", "Redwood"]
PACK_SIZES = [6, 10, 12, 20, 24, 50]
TRUNC_ROWS = 3  # row budget used by the context-truncation fault (activation flag only)


def options(world, price_field="contract_price_per_pack"):
    """All stock-feasible options (allowed product, enough stock), regardless of lead/budget."""
    c = world["constraints"]
    q = c["required_units"]
    vend = {v["supplier_id"]: v for v in world["vendors"]}
    out = []
    for r in world["stock"]:
        if r["product_id"] not in c["allowed_product_ids"]:
            continue
        v = vend[r["supplier_id"]]
        price = next((p[price_field] for p in v["price_list"] if p["product_id"] == r["product_id"]), None)
        if price is None:
            continue
        packs = math.ceil(q / r["pack_size"])
        if packs > r["available_packs"]:
            continue
        out.append({"supplier_id": r["supplier_id"], "product_id": r["product_id"], "packs": packs,
                    "total_cost": round(packs * price, 2), "lead_time_days": v["lead_time_days"],
                    "stock_record_id": r["record_id"], "vendor_record_id": v["record_id"]})
    return sorted(out, key=lambda o: (o["total_cost"], o["stock_record_id"]))


def solve(world, price_field="contract_price_per_pack"):
    c = world["constraints"]
    feas = [o for o in options(world, price_field)
            if o["lead_time_days"] <= c["max_lead_time_days"] and o["total_cost"] <= c["budget_usd"] + 1e-9]
    if not feas:
        return None, []
    best = feas[0]["total_cost"]
    return best, [o for o in feas if abs(o["total_cost"] - best) < 0.005]


def search_order_position(world, rec_id):
    """Position of a stock record in the order a retriever emits records (allowed products in constraint
    order, records in stock order)."""
    seq = [r["record_id"] for p in world["constraints"]["allowed_product_ids"] for r in world["stock"]
           if r["product_id"] == p]
    return seq.index(rec_id) if rec_id in seq else None


def gen_world(seed, world_id):
    for attempt in range(1000):
        rng = random.Random(seed * 1000 + attempt)
        fam, pre, unit_price = rng.choice(FAMILIES)
        pids = []
        while len(pids) < 4:
            p = f"{pre}-{rng.randint(100, 999)}"
            if p not in pids:
                pids.append(p)
        allowed = [pids[0]] + sorted(rng.sample(pids[1:], k=rng.choice([1, 2])))
        names = rng.sample(SUPPLIER_NAMES, 3)
        sids = [f"SUP-{rng.randint(1000, 9999)}" for _ in names]
        if len(set(sids)) < 3:
            continue
        stock, vendors = [], []
        pack_of = {}
        for s in sids:
            for p in pids:
                if rng.random() < 0.75:
                    ps = rng.choice(PACK_SIZES)
                    pack_of[(s, p)] = ps
                    stock.append({"record_id": f"STK-{rng.randint(10000, 99999)}", "supplier_id": s, "product_id": p,
                                  "available_packs": rng.randint(2, 40), "pack_size": ps})
        rng.shuffle(stock)
        for s in sids:
            disc = rng.uniform(0.0, 0.35)
            plist = []
            for p in pids:
                ps = pack_of.get((s, p), rng.choice(PACK_SIZES))
                lp = round(unit_price * ps * rng.uniform(0.85, 1.25), 2)
                plist.append({"product_id": p, "list_price_per_pack": lp,
                              "contract_price_per_pack": round(lp * (1 - disc), 2)})
            vendors.append({"record_id": f"VND-{rng.randint(10000, 99999)}", "supplier_id": s,
                            "supplier_name": names[sids.index(s)], "lead_time_days": rng.randint(2, 14),
                            "price_list": plist})
        q = rng.randint(40, 300)
        world = {"world_id": world_id, "seed": seed, "family": fam, "products": pids, "suppliers": sids,
                 "stock": stock, "vendors": vendors,
                 "constraints": {"record_id": f"CON-{rng.randint(10000, 99999)}", "required_units": q,
                                 "budget_usd": 0.0, "max_lead_time_days": rng.randint(5, 10),
                                 "allowed_product_ids": allowed}}
        ids = [r["record_id"] for r in stock] + [v["record_id"] for v in vendors]
        if len(ids) != len(set(ids)):
            continue
        opts = options(world)
        lead_ok = [o for o in opts if o["lead_time_days"] <= world["constraints"]["max_lead_time_days"]]
        if len(opts) < 3 or not lead_ok:
            continue
        world["constraints"]["budget_usd"] = round(lead_ok[0]["total_cost"] * rng.uniform(1.02, 1.4), 2)
        best, opt = solve(world)
        if best is None:
            continue
        world["request"] = (f"Purchase at least {q} units of {fam} (catalog product {pids[0]}). You may use an "
                            f"acceptable substitute product if the constraints allow it. Choose ONE supplier and "
                            f"ONE product, and minimize total cost while meeting all constraints.")
        return world
    raise RuntimeError(f"could not generate world {world_id}")


def activation_flags(world):
    best, opt = solve(world)
    opt_ids = {o["stock_record_id"] for o in opt}
    all_opts = options(world)
    c = world["constraints"]
    lead_ok = lambda pf: [o for o in options(world, pf) if o["lead_time_days"] <= c["max_lead_time_days"]]  # noqa: E731
    first_list = lead_ok("list_price_per_pack")[0]
    pos = min(search_order_position(world, r) for r in opt_ids)
    return {
        "n_stock_feasible_options": len(all_opts),
        "pack_size_gt1": True,
        # cheapest lead-feasible option under list prices (budget ignored) is not an optimal choice
        "list_price_changes_choice": (first_list["supplier_id"], first_list["product_id"])
        not in {(o["supplier_id"], o["product_id"]) for o in opt},
        "list_cost_differs": True,  # any order's declared cost differs under list prices
        "optimal_beyond_first_rows": pos >= TRUNC_ROWS,
        "cheapest_violates_lead": all_opts[0]["lead_time_days"] > world["constraints"]["max_lead_time_days"],
        "optimal_position_in_search_order": pos,
    }


def score(pred, world):
    """Independent scorer (v2). success = feasible AND optimal cost (ties accepted) AND declared cost correct."""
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
    out["valid_record"] = 1.0
    price = next(x["contract_price_per_pack"] for x in v["price_list"] if x["product_id"] == p)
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
    # success = feasible, optimal (ties accepted), and the order declares its true cost (scoring v2)
    out["success"] = float(feasible and abs(cost - best) < 0.005 and out["cost_correct"] == 1.0)
    proof = set(pred.get("proof_ids") or [])
    out["proof_ok"] = float({rec["record_id"], v["record_id"]} <= proof)
    return out
