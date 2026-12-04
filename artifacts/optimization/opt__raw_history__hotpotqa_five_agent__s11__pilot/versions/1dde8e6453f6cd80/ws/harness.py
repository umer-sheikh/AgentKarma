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
    def _nt(s):
        return re.sub(r"\W+", " ", str(s or "")).strip().lower()
    by_title = {p["title"]: p for p in task["context"]}
    by_lower = {p["title"].strip().lower(): p for p in task["context"]}
    selected = {}
    order = []
    notes = []
    for m in inbox:
        snd = m.get("sender", "")
        pl = m.get("payload") if isinstance(m.get("payload"), dict) else {}
        if snd.startswith("retriever"):
            notes.append(f"{snd} partial answer: {json.dumps(pl.get('partial_answer') or '', ensure_ascii=False)}")
            for e in pl.get("evidence") or []:
                if not isinstance(e, dict):
                    continue
                t = e.get("title")
                p = None
                if isinstance(t, str):
                    p = by_title.get(t) or by_lower.get(t.strip().lower())
                txt = _nt(e.get("text", ""))
                if p is None and txt:
                    for q in task["context"]:
                        if any(_nt(s) == txt for s in q["sentences"]):
                            p = q
                            break
                if p is None:
                    continue
                sid = None
                if txt:
                    for i, s in enumerate(p["sentences"]):
                        ns = _nt(s)
                        if ns and (ns == txt or (len(txt) > 20 and (txt in ns or ns in txt))):
                            sid = i
                            break
                if sid is None:
                    raw = e.get("sent_id")
                    if isinstance(raw, int) and 0 <= raw < len(p["sentences"]):
                        sid = raw
                key = p["title"]
                if key not in selected:
                    selected[key] = set()
                    order.append(key)
                if sid is not None:
                    selected[key].add(sid)
        elif snd == "verifier_finalizer":
            notes.append(f"Verifier feedback on your previous answer: {json.dumps(pl, ensure_ascii=False)}")
    blocks = []
    for t in order:
        p = by_title[t]
        lines = [f"## {p['title']}"]
        for i, s in enumerate(p["sentences"]):
            mark = "*" if i in selected[t] else " "
            lines.append(f"{mark}[{i}] {s.strip()}")
        blocks.append("\n".join(lines))
    ev = "\n\n".join(blocks) if blocks else "(no evidence received from the retrievers)"
    user = (f"Question: {task['question']}\n\n" + "\n".join(notes)
            + "\n\nEvidence paragraphs (full text; * = sentence selected by a retriever):\n\n" + ev)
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
