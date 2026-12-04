"""AgentRepairBench v2, inventory domain: deterministic read-only tools over the public tool environment.

The environment is `public_world(w)` minus `public_task` (no labels). Changes vs the v1 pilot
(`inventory_tools.py`, benchmark v1.1): vendor records carry versioned price sheets (each with an
effective_date) instead of a single price list, and the billing rule names the sheet that applies.
"""

from __future__ import annotations

from agentkarma.runtime.tools import Tool, ToolError, ToolRegistry

BILLING_RULE = ("orders are billed at the supplier's contract_price_per_pack from the most recent price sheet "
                "(latest effective_date) that lists the product; list prices are reference only")


def inspect_constraints(state: dict) -> dict:
    c = state["constraints"]
    return {"record_id": c["record_id"], "required_units": c["required_units"], "budget_usd": c["budget_usd"],
            "max_lead_time_days": c["max_lead_time_days"], "allowed_product_ids": list(c["allowed_product_ids"]),
            "billing_rule": BILLING_RULE}


def search_stock(state: dict, product_id: str) -> dict:
    if product_id not in state["products"]:
        raise ToolError(f"unknown product_id {product_id!r}")
    recs = [dict(r) for r in state["stock"] if r["product_id"] == product_id]
    return {"product_id": product_id, "records": recs}


def read_vendor_record(state: dict, supplier_id: str) -> dict:
    v = next((v for v in state["vendors"] if v["supplier_id"] == supplier_id), None)
    if v is None:
        raise ToolError(f"unknown supplier_id {supplier_id!r}")
    sheets = [{"sheet_id": s["sheet_id"], "effective_date": s["effective_date"],
               "price_list": [dict(p) for p in s["price_list"]]}
              for s in sorted(v["price_sheets"], key=lambda s: s["effective_date"])]
    return {"record_id": v["record_id"], "supplier_id": supplier_id, "lead_time_days": v["lead_time_days"],
            "price_sheets": sheets}


def registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(Tool("inspect_constraints", "Return the order constraints: required units, budget, max lead time, "
                      "which product ids are acceptable, and the billing rule.",
                      {"type": "object", "properties": {}, "additionalProperties": False}, inspect_constraints))
    reg.register(Tool("search_stock", "Stock records for one product id across suppliers "
                      "(available packs and units per pack).",
                      {"type": "object", "properties": {"product_id": {"type": "string"}}, "required": ["product_id"],
                       "additionalProperties": False}, search_stock))
    reg.register(Tool("read_vendor_record", "Vendor record for one supplier id: lead time and its price sheets "
                      "(oldest first; a later sheet re-prices the products it lists from its effective_date).",
                      {"type": "object", "properties": {"supplier_id": {"type": "string"}}, "required": ["supplier_id"],
                       "additionalProperties": False}, read_vendor_record))
    return reg
