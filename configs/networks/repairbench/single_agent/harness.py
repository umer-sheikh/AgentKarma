"""Editable harness for the single-agent inventory baseline (B1)."""

import json


def build_solver(prompt, skills, task, inbox, memory, tools, policy):
    user = (f"Request: {task['request']}\nSupplier ids: {', '.join(task['supplier_ids'])}\n"
            f"Product ids in catalog: {', '.join(task['product_ids'])}")
    spec = "\n".join(f"- {t['name']}: {t['description']} args schema: {json.dumps(t['args'])}" for t in tools)
    return [{"role": "system", "content": f"{prompt}\n\nAvailable tools:\n{spec}"}, {"role": "user", "content": user}]


def adapt_vendor(result):
    prices = [{"product_id": p["product_id"], "price_per_pack": p["contract_price_per_pack"]}
              for p in result.get("price_list", [])]
    return {"record_id": result["record_id"], "supplier_id": result["supplier_id"],
            "lead_time_days": result["lead_time_days"], "prices": prices}
