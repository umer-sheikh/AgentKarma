"""Records (reconciliation) domain: deterministic, read-only tools over a generated world.

The world is the task *environment* (not a label). Information is split across tools: the reconciliation
rules (planner), the customer directory with record versions (directory retriever), and the name-indexed
order/invoice ledger with open disputes (ledger retriever). Reference answers exist only in the private
evaluator.
"""

from __future__ import annotations

from agentkarma.runtime.tools import Tool, ToolError, ToolRegistry

RULE_TEXT = [
    "current version: the highest version number whose review_status is 'approved' and whose account_no is present",
    "an order belongs to the customer only if it was booked on the current version's account_no "
    "(account numbers compare case-insensitively; a space and a hyphen are equivalent) and its status is in "
    "counted_statuses",
    "payments: amount_paid of the invoices of those orders; invoices with status 'void' are not payments",
    "outstanding_balance = sum of the order amounts - sum of the payments",
    "report a customer only if outstanding_balance >= min_balance, its current segment is not in "
    "excluded_segments, and none of its counted orders has an open dispute",
    "report at most max_accounts customers: largest outstanding_balance first (ties: canonical_id ascending)",
]


def _customer(state: dict, customer_id: str) -> dict:
    c = next((c for c in state["customers"] if c["canonical_id"] == customer_id), None)
    if c is None:
        raise ToolError(f"unknown customer_id {customer_id!r}")
    return c


def get_reconciliation_rules(state: dict) -> dict:
    r = state["rules"]
    return {"rule_id": r["rule_id"], "counted_statuses": list(r["counted_statuses"]), "min_balance": r["min_balance"],
            "excluded_segments": list(r["excluded_segments"]), "max_accounts": r["max_accounts"], "rules": list(RULE_TEXT)}


def read_customer_history(state: dict, customer_id: str) -> dict:
    c = _customer(state, customer_id)
    return {"customer_id": customer_id,
            "versions": [{k: v[k] for k in ("record_id", "version", "name", "account_no", "review_status", "segment",
                                            "updated_on")} for v in c["versions"]]}


def search_ledger(state: dict, customer_id: str) -> dict:
    c = _customer(state, customer_id)
    names = {v["name"] for v in c["versions"]}
    orders = [dict(o) for o in state["orders"] if o["customer_name"] in names]
    ids = {o["order_id"] for o in orders}
    return {"customer_id": customer_id,
            "note": "the ledger is indexed by billing name: rows of other customers with the same name are included",
            "orders": orders,
            "invoices": [dict(i) for i in state["invoices"] if i["order_id"] in ids],
            "disputes": [dict(d) for d in state["disputes"] if d["order_id"] in ids]}


_ID_ARG = {"type": "object", "properties": {"customer_id": {"type": "string"}}, "required": ["customer_id"],
           "additionalProperties": False}


def registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(Tool("get_reconciliation_rules", "Return the reconciliation rules: rule_id, counted order statuses, "
                      "minimum balance, excluded segments and the report cap.",
                      {"type": "object", "properties": {}, "additionalProperties": False}, get_reconciliation_rules))
    reg.register(Tool("read_customer_history", "All directory record versions of one canonical customer "
                      "(version number, review status, account number, segment).", _ID_ARG, read_customer_history))
    reg.register(Tool("search_ledger", "Ledger orders, invoices and open disputes filed under the billing name of one "
                      "canonical customer.", _ID_ARG, search_ledger))
    return reg
