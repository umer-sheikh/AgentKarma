"""Editable harness for the job-scheduling network (pure functions, JSON in/out)."""

import json

JOB_FIELDS = ["record_id", "job_id", "hours", "release", "eligible", "after"]
CAL_FIELDS = ["record_id", "resource_id", "shift_start", "shift_end"]


def _sys(prompt, tools=()):
    if not tools:
        return {"role": "system", "content": prompt}
    spec = "\n".join(f"- {t['name']}: {t['description']} args schema: {json.dumps(t['args'])}" for t in tools)
    return {"role": "system", "content": f"{prompt}\n\nAvailable tools:\n{spec}"}


def _from(inbox, sender):
    return [m["payload"] for m in inbox if m["sender"] == sender]


def _is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


# ---------------------------------------------------------------------------------------------- planner
def build_planner(prompt, skills, task, inbox, memory, tools, policy):
    user = (f"Request: {task['request']}\nJob ids: {json.dumps(task['job_ids'])}\n"
            f"Resource ids: {json.dumps(task['resource_ids'])}")
    return [_sys(prompt, tools), {"role": "user", "content": user}]


def adapt_brief(result):
    pairs = []
    for d in result.get("dependencies", []):
        for s in d.get("successors", []):
            pairs.append({"before": d.get("job_id"), "after": s})
    due = [{"job_id": x.get("job_id"), "due": x.get("due_hour")} for x in result.get("due_dates", [])]
    return {"record_id": result.get("record_id"), "precedence": pairs, "due_dates": due, "rules": result.get("rules")}


def plan_contract(payload):
    return payload


def plan_in_scope(payload, task):
    pairs = payload.get("precedence") or []
    return len(pairs) <= 12 and len(payload.get("job_ids") or []) > 0


# ---------------------------------------------------------------------------------------------- retrievers
def build_jobs(prompt, skills, task, inbox, memory, tools, policy):
    plan = _from(inbox, "planner")
    ids = (plan[0].get("job_ids") if plan else None) or task["job_ids"]
    return [_sys(prompt, tools), {"role": "user", "content": f"Job ids to read: {json.dumps(ids)}"}]


def adapt_jobs(result):
    rows = []
    for r in result.get("records", []):
        rows.append({"record_id": r.get("record_id"), "job_id": r.get("job_id"), "hours": r.get("booked_hours"),
                     "release": r.get("earliest_start"), "eligible": r.get("eligible_resources", []),
                     "after": r.get("predecessors", [])})
    return {"records": rows}


def job_contract(payload):
    return {"records": [{k: r.get(k) for k in JOB_FIELDS} for r in payload.get("records", [])]}


def build_calendar(prompt, skills, task, inbox, memory, tools, policy):
    plan = _from(inbox, "planner")
    ids = (plan[0].get("resource_ids") if plan else None) or task["resource_ids"]
    return [_sys(prompt, tools), {"role": "user", "content": f"Resource ids to read: {json.dumps(ids)}"}]


def remember_downtime(payload):
    """Downtime blocks in force per resource: the most recently issued notice replaces earlier ones."""
    out = {}
    for c in payload.get("resources", []):
        notes = [n for n in c.get("downtime_notices") or [] if isinstance(n, dict)]
        if not notes:
            out[c.get("resource_id")] = []
            continue
        cur = max(notes, key=lambda n: n.get("issued_day") or 0)
        out[c.get("resource_id")] = [[b.get("start"), b.get("end")] for b in cur.get("blocks") or []]
    return out


def calendar_contract(payload):
    rows = []
    for item in payload.get("resources", []):
        row = {}
        for key in CAL_FIELDS:
            row[key] = item.get(key)
        rows.append(row)
    return {"resources": rows}


# ---------------------------------------------------------------------------------------------- integrator
def _fits(t, h, blocks):
    for b in blocks:
        if t < b[1] and b[0] < t + h:
            return False
    return True


def _first_start(lb, h, s0, s1, blocks):
    for t in range(max(lb, s0), s1 - h + 1):
        if _fits(t, h, blocks):
            return t
    return None


def _pairs(plan, jobs):
    out = set()
    for p in plan.get("precedence") or []:
        if isinstance(p, dict) and isinstance(p.get("before"), str) and isinstance(p.get("after"), str):
            out.add((p["before"], p["after"]))
    for j in jobs:
        for a in j.get("after") or []:
            if isinstance(a, str):
                out.add((a, j["job_id"]))
    return sorted(out)


def _search(jobs, res, pairs, due, bound, best_only, hard_due):
    """List schedules (each job placed at its earliest start after the previous job on its resource).
    best_only: branch-and-bound for the smallest makespan. Otherwise: every schedule with makespan <= bound."""
    jd = {j["job_id"]: j for j in jobs}
    preds = {j: [] for j in jd}
    for a, b in pairs:
        if a in jd and b in jd:
            preds[b].append(a)
    ids = sorted(jd)
    st = {"best": bound, "all": {}}

    def rec(done, free, span):
        if len(done) == len(ids):
            sched = sorted([j, done[j][0], done[j][1], done[j][2]] for j in done)
            if best_only:
                if st["best"] is None or span < st["best"]:
                    st["best"] = span
            else:
                st["all"][json.dumps([x[:3] for x in sched])] = sched
            return
        for j in ids:
            if j in done or any(p not in done for p in preds[j]):
                continue
            job = jd[j]
            lb = max([job["release"]] + [done[p][2] for p in preds[j]])
            for r in job["eligible"]:
                if r not in res:
                    continue
                s0, s1, blocks = res[r]
                t = _first_start(max(lb, free.get(r, 0)), job["hours"], s0, s1, blocks)
                if t is None:
                    continue
                e = t + job["hours"]
                if hard_due and j in due and e > due[j]:
                    continue
                if st["best"] is not None and (e >= st["best"] if best_only else e > st["best"]):
                    continue
                done[j] = (r, t, e)
                old = free.get(r)
                free[r] = e
                rec(done, free, max(span, e))
                del done[j]
                if old is None:
                    del free[r]
                else:
                    free[r] = old

    rec({}, {}, 0)
    return st


def _candidates(jobs, res, pairs, due, limit):
    """One representative schedule per makespan level (fewest due-hour overruns), smallest makespan first,
    up to the first level whose representative meets every due hour."""
    if not jobs:
        return []
    m = _search(jobs, res, pairs, due, None, True, True)["best"]
    if m is None:
        m = _search(jobs, res, pairs, due, None, True, False)["best"]
    if m is None:
        return []
    rows = []
    for sched in _search(jobs, res, pairs, due, m, False, False)["all"].values():
        over = sum(max(0, x[3] - due[x[0]]) for x in sched if x[0] in due)
        rows.append({"makespan": max(x[3] for x in sched), "overrun": over, "key": [x[:3] for x in sched],
                     "rows": sched})
    rows.sort(key=lambda c: (c["makespan"], c["overrun"], c["key"]))
    levels = []
    for c in rows:
        if levels and levels[-1]["makespan"] == c["makespan"]:
            continue
        levels.append(c)
        if c["overrun"] == 0:
            break
    return levels[:limit]


def build_integrator(prompt, skills, task, inbox, memory, tools, policy):
    plan = (_from(inbox, "planner") or [{}])[0]
    recs = []
    for p in _from(inbox, "retriever_a"):
        recs += p.get("records", [])
    recs = recs[: int(policy.get("max_job_rows", 30))]
    jobs = []
    for r in recs:
        if isinstance(r.get("job_id"), str) and _is_int(r.get("hours")) and r["hours"] > 0:
            jobs.append({"job_id": r["job_id"], "hours": r["hours"],
                         "release": r.get("release") if _is_int(r.get("release")) else 0,
                         "eligible": [x for x in r.get("eligible") or [] if isinstance(x, str)],
                         "after": r.get("after") or []})
    blocks = {}
    for v in memory.values():
        if isinstance(v, dict):
            blocks.update(v)
    res = {}
    for p in _from(inbox, "retriever_b"):
        for c in p.get("resources", []):
            if _is_int(c.get("shift_start")) and _is_int(c.get("shift_end")):
                bl = [b for b in blocks.get(c.get("resource_id")) or []
                      if isinstance(b, list) and len(b) == 2 and _is_int(b[0]) and _is_int(b[1])]
                res[c.get("resource_id")] = (c["shift_start"], c["shift_end"], bl)
    due = {d.get("job_id"): d.get("due") for d in plan.get("due_dates") or []
           if isinstance(d, dict) and _is_int(d.get("due"))}
    cands = _candidates(jobs, res, _pairs(plan, jobs), due, int(policy.get("max_candidates", 4)))
    lines = ["Candidate schedules (one per makespan level, smallest makespan first):"]
    for i, c in enumerate(cands):
        asg = [{"job_id": x[0], "resource_id": x[1], "start": x[2], "end": x[3]} for x in c["rows"]]
        lines.append("- " + json.dumps({"option_id": f"S{i + 1}", "makespan": c["makespan"], "assignments": asg}))
    if not cands:
        lines.append("(none: the data received do not admit any schedule)")
    return [_sys(prompt), {"role": "user", "content": "\n".join(lines)}]


def proposal_contract(payload):
    """Re-derive each option's makespan (latest end hour) from its assignments."""
    opts = []
    for o in payload.get("options", []):
        rows = [a for a in o.get("assignments") or [] if isinstance(a, dict)]
        ends = [a.get("end") for a in rows if _is_int(a.get("end"))]
        q = dict(o)
        if ends:
            q["makespan"] = max(ends)
        opts.append(q)
    return {"options": opts}


# ---------------------------------------------------------------------------------------------- verifier
def _option_span(o):
    rows = [a for a in o.get("assignments") or [] if isinstance(a, dict)]
    ends = [a.get("end") for a in rows if _is_int(a.get("end"))]
    return max(ends) if ends else None


def _problems(o, plan, task):
    out = []
    rows = [a for a in o.get("assignments") or [] if isinstance(a, dict)]
    ids = [a.get("job_id") for a in rows]
    missing = [j for j in task.get("job_ids") or [] if j not in ids]
    if missing:
        out.append("jobs not scheduled: " + ", ".join(missing))
    if len(ids) != len(set(ids)) or any(j not in (task.get("job_ids") or []) for j in ids):
        out.append("a job appears more than once or is not part of the request")
    start = {a.get("job_id"): a.get("start") for a in rows}
    end = {a.get("job_id"): a.get("end") for a in rows}
    for p in plan.get("precedence") or []:
        a, b = p.get("before"), p.get("after")
        if _is_int(end.get(a)) and _is_int(start.get(b)) and start[b] < end[a]:
            out.append(f"{b} starts before its predecessor {a} ends")
    for d in plan.get("due_dates") or []:
        j, due = d.get("job_id"), d.get("due")
        if _is_int(end.get(j)) and _is_int(due) and end[j] > due:
            out.append(f"{j} ends after its due hour {due}")
    return out


def build_verifier(prompt, skills, task, inbox, memory, tools, policy):
    plan = (_from(inbox, "planner") or [{}])[0]
    prop = (_from(inbox, "integrator") or [{}])[0]
    c = {k: plan.get(k) for k in ("brief_record_id", "precedence", "due_dates")}
    lines = [f"Plan constraints: {json.dumps(c)}", "", "Options (smallest makespan first):"]
    for o in prop.get("options", []):
        view = {"option_id": o.get("option_id"), "makespan": _option_span(o), "problems": _problems(o, plan, task),
                "assignments": o.get("assignments")}
        lines.append("- " + json.dumps(view))
    return [_sys(prompt), {"role": "user", "content": "\n".join(lines)}]


def _rowset(rows):
    out = []
    for a in rows or []:
        if isinstance(a, dict):
            out.append(json.dumps([a.get("job_id"), a.get("resource_id"), a.get("start"), a.get("end")]))
    return sorted(out)


def check_schedule(output, task, inbox):
    """Deterministic verification of the final schedule against the plan constraints and the option list."""
    plan = (_from(inbox, "planner") or [{}])[0]
    opts = (_from(inbox, "integrator") or [{}])[0].get("options", [])
    if not opts:
        return None
    chosen = next((o for o in opts if o.get("option_id") == output.get("option_id")), None)
    if chosen is None:
        return "option_id must be the id of one of the options"
    if _rowset(output.get("assignments")) != _rowset(chosen.get("assignments")):
        return f"assignments must be copied exactly from option {chosen.get('option_id')}"
    problems = _problems(chosen, plan, task)
    if problems:
        return f"option {chosen.get('option_id')} fails: " + "; ".join(problems)
    for o in opts:
        if o is chosen:
            break
        if not _problems(o, plan, task):
            return f"an earlier option passes all checks: {o.get('option_id')}"
    span = _option_span(chosen)
    if output.get("makespan") != span:
        return f"makespan must be {span} (the latest end hour of option {chosen.get('option_id')})"
    rid = plan.get("brief_record_id")
    if rid and rid not in (output.get("proof_ids") or []):
        return "proof_ids must include the brief_record_id"
    return None
