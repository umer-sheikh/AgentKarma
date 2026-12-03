import json


def build_generic(prompt, skills, task, inbox, memory, tools, policy):
    body = {"task": task, "inbox": inbox, "memory": memory, "tools": [t["name"] for t in tools]}
    return [{"role": "system", "content": prompt}, {"role": "user", "content": json.dumps(body, sort_keys=True)}]


def route_b(payload, task):
    return bool(payload.get("route_b", True))


def keep_value_unit(payload):
    return {"value": payload.get("value"), "unit": payload.get("unit", "?")}


def adapt_lookup(result):
    return {"value": result["v"]}


def write_notes(payload):
    return {"last_total": payload["total"]}


def wants_revision(payload, task):
    return payload.get("verdict") == "revise"
