"""Editable harness for the single-agent HotpotQA baseline (B1)."""


def _fmt_paragraph(p):
    lines = [f"## {p['title']}"]
    for i, s in enumerate(p["sentences"]):
        lines.append(f"[{i}] {s.strip()}")
    return "\n".join(lines)


def build_solver(prompt, skills, task, inbox, memory, tools, policy):
    user = f"Question: {task['question']}\n\nParagraphs:\n\n" + "\n\n".join(_fmt_paragraph(p) for p in task["context"])
    return [{"role": "system", "content": prompt}, {"role": "user", "content": user}]
