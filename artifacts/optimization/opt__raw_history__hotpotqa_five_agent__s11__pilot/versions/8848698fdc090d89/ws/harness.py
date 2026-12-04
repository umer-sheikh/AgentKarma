"""Editable harness for the HotpotQA five-agent network.

Pure functions only (JSON in, JSON out): context builders, edge contracts and routing conditions.
They receive the *public* task view; labels are never available here.
"""

import json


def _fmt_paragraph(p):
    lines = [f"## {p['title']}"]
    for i, s in enumerate(p["sentences"]):
        lines.append(f"[{i}] {s.strip()}")
    return "\n".join(lines)


def _inbox_from(inbox, sender_prefix):
    return [m["payload"] for m in inbox if m["sender"].startswith(sender_prefix)]


def build_planner(prompt, skills, task, inbox, memory, tools, policy):
    titles = [p["title"] for p in task["context"]]
    user = f"Question: {task['question']}\n\nParagraph titles:\n" + "\n".join(f"- {t}" for t in titles)
    return [{"role": "system", "content": prompt}, {"role": "user", "content": user}]


def build_retriever(prompt, skills, task, inbox, memory, tools, policy):
    lo, hi = policy.get("paragraph_slice", [0, len(task["context"])])
    paras = task["context"][lo:hi]
    plan = _inbox_from(inbox, "planner")
    plan_txt = json.dumps(plan[0], ensure_ascii=False) if plan else "(no plan received)"
    user = (f"Question: {task['question']}\n\nPlanner output: {plan_txt}\n\nYour paragraphs:\n\n"
            + "\n\n".join(_fmt_paragraph(p) for p in paras))
    return [{"role": "system", "content": prompt}, {"role": "user", "content": user}]


def build_reasoner(prompt, skills, task, inbox, memory, tools, policy):
    parts = []
    cited_titles = []
    for m in inbox:
        if m["sender"].startswith("retriever"):
            parts.append(f"From {m['sender']}: {json.dumps(m['payload'], ensure_ascii=False)}")
            payload = m["payload"] if isinstance(m["payload"], dict) else {}
            for e in payload.get("evidence") or []:
                t = e.get("title") if isinstance(e, dict) else None
                if isinstance(t, str) and t and t not in cited_titles:
                    cited_titles.append(t)
        elif m["sender"] == "verifier_finalizer":
            parts.append(f"Verifier feedback on your previous answer: {json.dumps(m['payload'], ensure_ascii=False)}")
    by_title = {p["title"]: p for p in task["context"]}
    by_lower = {p["title"].strip().lower(): p for p in task["context"]}
    paras = []
    for t in cited_titles:
        p = by_title.get(t) or by_lower.get(t.strip().lower())
        if p is not None and p not in paras:
            paras.append(p)
    blocks = []
    for p in paras:
        lines = [f"## {p['title']}"]
        for i, s in enumerate(p["sentences"]):
            lines.append(f"[{i}] {s.strip()}")
        blocks.append("\n".join(lines))
    user = f"Question: {task['question']}\n\n" + "\n\n".join(parts)
    if blocks:
        user += ("\n\nFull text of the paragraphs the retrievers drew evidence from "
                 "(canonical titles and sentence ids; use exactly these when citing):\n\n" + "\n\n".join(blocks))
    return [{"role": "system", "content": prompt}, {"role": "user", "content": user}]


def _lookup(task, title, sent_id):
    for p in task["context"]:
        if p["title"] == title and 0 <= sent_id < len(p["sentences"]):
            return p["sentences"][sent_id].strip()
    return None


def build_verifier(prompt, skills, task, inbox, memory, tools, policy):
    prop = _inbox_from(inbox, "reasoner")
    if not prop:
        user = f"Question: {task['question']}\n\n(no proposal received)"
    else:
        p = prop[-1]
        cited = []
        for f in p.get("supporting_facts", []):
            txt = _lookup(task, f.get("title"), f.get("sent_id", -1))
            cited.append(f"- title={json.dumps(f.get('title'), ensure_ascii=False)} sent_id={f.get('sent_id')}: "
                         f"{txt if txt is not None else '[NOT FOUND]'}")
        user = (f"Question: {task['question']}\n\nProposed answer: {p.get('answer')}\n"
                f"Reasoner rationale: {p.get('rationale', '')}\n\nCited sentences:\n" + "\n".join(cited))
    return [{"role": "system", "content": prompt}, {"role": "user", "content": user}]


def pass_plan(payload):
    return payload


def pass_evidence(payload):
    return payload


def pass_proposal(payload):
    return payload


def pass_revision(payload):
    return {"verdict": payload.get("verdict"), "issue": payload.get("issue", "")}


def needs_revision(payload, task):
    return payload.get("verdict") == "revise"
