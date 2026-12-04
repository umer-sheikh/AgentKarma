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
    for m in inbox:
        if m["sender"].startswith("retriever"):
            parts.append(f"From {m['sender']}: {json.dumps(m['payload'], ensure_ascii=False)}")
        elif m["sender"] == "verifier_finalizer":
            parts.append(f"Verifier feedback on your previous answer: {json.dumps(m['payload'], ensure_ascii=False)}")
    user = f"Question: {task['question']}\n\n" + "\n\n".join(parts)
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
        keys = set()
        titles = []
        for f in p.get("supporting_facts", []):
            t = f.get("title")
            sid = f.get("sent_id", -1)
            keys.add((t, sid))
            if t not in titles:
                titles.append(t)
            txt = _lookup(task, t, sid)
            cited.append(f"- title={json.dumps(t, ensure_ascii=False)} sent_id={sid}: "
                         f"{txt if txt is not None else '[NOT FOUND]'}")
        extra = []
        for para in task["context"]:
            if para["title"] in titles:
                for i, s in enumerate(para["sentences"]):
                    if (para["title"], i) not in keys:
                        extra.append(f"- title={json.dumps(para['title'], ensure_ascii=False)} sent_id={i}: {s.strip()}")
        user = (f"Question: {task['question']}\n\nProposed answer: {p.get('answer')}\n"
                f"Reasoner rationale: {p.get('rationale', '')}\n\nCited sentences:\n" + "\n".join(cited))
        if extra:
            user += ("\n\nOther (uncited) sentences from the same paragraphs, for checking only:\n" + "\n".join(extra))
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
