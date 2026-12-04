"""PRIVATE: scheduling world generator, exhaustive reference solver, scorer and activation flags (stdlib only).

A world is a small project: jobs (duration, release hour, eligible resources, predecessors), resources
(shift window + downtime notices, the most recently issued notice is in force), dependencies and due hours
for some committed jobs. The answer is one (resource, start, end) per job; the objective is the minimal
makespan (hour at which the last job ends, counted from hour 0). Every equivalent optimal schedule is
accepted.

`solve` is an exhaustive branch-and-bound over list schedules (every left-justified schedule is the list
schedule of the order of its start times, and left-justified schedules dominate for makespan).
`pipeline` mirrors the deterministic glue of the reference network so that activation flags can say, per
world, whether a planted harness change alters the deterministic outcome. Worlds are rejected only for
structural reasons (infeasible, too many candidate levels, duplicate ids); never by any model's outcome.
"""

import hashlib
import json
import math
import random

DOMAIN = "scheduling"

# generator knobs per level (increasing difficulty: more jobs/resources/dependencies/due hours, tighter windows)
LEVELS = {
    1: {"n_jobs": [4, 4], "n_res": 2, "n_pairs": [1, 2], "n_due": 1, "p_all_eligible": 0.7, "hours": [2, 5],
        "release_max": 3, "p_release": 0.35, "window_slack": [4, 7], "p_downtime": 0.5, "p_old_notice": 0.5,
        "p_estimate": 0.5, "due_slack": [1, 3], "p_bind": 0.4},
    2: {"n_jobs": [5, 6], "n_res": 2, "n_pairs": [2, 5], "n_due": 2, "p_all_eligible": 0.6, "hours": [2, 5],
        "release_max": 4, "p_release": 0.4, "window_slack": [2, 5], "p_downtime": 0.45, "p_old_notice": 0.6,
        "p_estimate": 0.5, "due_slack": [0, 2], "p_bind": 0.5},
    3: {"n_jobs": [6, 6], "n_res": 3, "n_pairs": [3, 5], "n_due": 3, "p_all_eligible": 0.5, "hours": [2, 6],
        "release_max": 5, "p_release": 0.45, "window_slack": [1, 4], "p_downtime": 0.7, "p_old_notice": 0.6,
        "p_estimate": 0.5, "due_slack": [0, 2], "p_bind": 0.55},
    4: {"n_jobs": [7, 7], "n_res": 3, "n_pairs": [4, 6], "n_due": 3, "p_all_eligible": 0.4, "hours": [2, 6],
        "release_max": 6, "p_release": 0.5, "window_slack": [0, 3], "p_downtime": 0.8, "p_old_notice": 0.6,
        "p_estimate": 0.5, "due_slack": [0, 1], "p_bind": 0.6},
}
PREDICTION_KEYS = ("assignments", "makespan", "proof_ids")
METRIC_KEYS = ("success", "feasible", "valid_record", "objective_optimal", "makespan_correct", "proof_ok")

MAX_CANDIDATES = 4      # candidate levels shown by the reference integrator (context_policy.max_candidates)
ROW_BUDGET_SMALL = 5    # job-row budget used by the context-budget variant (activation flag only)
ROUTE_BOUND_SMALL = 3   # dependency-count bound used by the routing variant (activation flag only)

PROJECTS = ["pump overhaul", "line retrofit", "panel assembly", "valve batch", "frame welding", "sensor kit build",
            "gearbox rebuild", "control cabinet", "conveyor upgrade", "boiler service"]
RES_KINDS = ["Lathe", "Mill", "Press", "Welder", "Cutter", "Oven", "Router", "Bench"]


# ----------------------------------------------------------------------------------------------------------
# core placement / search (shared by solver and pipeline mirror)
# ----------------------------------------------------------------------------------------------------------
def _fit(lb, h, s0, s1, blocks, touch=False):
    """Earliest integer start t >= max(lb, s0) with t + h <= s1 and no overlap with any downtime block."""
    for t in range(max(lb, s0), s1 - h + 1):
        ok = True
        for b0, b1 in blocks:
            hit = (t <= b1 and b0 <= t + h) if touch else (t < b1 and b0 < t + h)
            if hit:
                ok = False
                break
        if ok:
            return t
    return None


def _prep(jobs, pairs):
    preds = {j["job_id"]: set() for j in jobs}
    for a, b in pairs:
        if a in preds and b in preds:
            preds[b].add(a)
    return preds


def _dfs(jobs, res, pairs, due, bound, hard_due, touch, best_mode):
    """List-schedule search. jobs: [{job_id, hours, release, eligible}], res: {rid: (s0, s1, blocks)}.
    best_mode=True: branch-and-bound for the minimal makespan (returns (m, schedule) or (None, None)), with
    due hours hard if hard_due. best_mode=False: all schedules with makespan <= bound (dict key->schedule)."""
    jd = {j["job_id"]: j for j in jobs}
    preds = _prep(jobs, pairs)
    ids = sorted(jd)
    st = {"best": bound, "sched": None, "all": {}}

    def rec(done, free, span):
        if len(done) == len(ids):
            sched = tuple(sorted((j, done[j][0], done[j][1], done[j][2]) for j in done))
            if best_mode:
                if st["best"] is None or span < st["best"]:
                    st["best"], st["sched"] = span, sched
            else:
                st["all"][tuple((a, b, c) for a, b, c, _ in sched)] = sched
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
                t = _fit(max(lb, free.get(r, 0)), job["hours"], s0, s1, blocks, touch)
                if t is None:
                    continue
                e = t + job["hours"]
                if hard_due and j in due and e > due[j]:
                    continue
                if st["best"] is not None and (e >= st["best"] if best_mode else e > st["best"]):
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
    return (st["best"], st["sched"]) if best_mode else st["all"]


# ----------------------------------------------------------------------------------------------------------
# world views
# ----------------------------------------------------------------------------------------------------------
def current_blocks(r, pick="latest"):
    notes = r["downtime_notices"]
    if not notes:
        return []
    pickf = max if pick == "latest" else min
    n = pickf(notes, key=lambda x: x["issued_day"])
    return [(b["start"], b["end"]) for b in n["blocks"]]


def brief_pairs(w, first_only=False):
    out = []
    for d in w["brief"]["dependencies"]:
        for s in (d["successors"][:1] if first_only else d["successors"]):
            out.append((d["job_id"], s))
    return out


def true_instance(w):
    jobs = [{"job_id": j["job_id"], "hours": j["booked_hours"], "release": j["earliest_start"],
             "eligible": list(j["eligible_resources"])} for j in w["jobs"]]
    res = {r["resource_id"]: (r["shift_start"], r["shift_end"], current_blocks(r)) for r in w["resources"]}
    due = {d["job_id"]: d["due_hour"] for d in w["brief"]["due_dates"]}
    return jobs, res, brief_pairs(w), due


def solve(w):
    """Independent reference: minimal makespan over all feasible schedules (due hours hard)."""
    jobs, res, pairs, due = true_instance(w)
    m, sched = _dfs(jobs, res, pairs, due, None, True, False, True)
    m0, _ = _dfs(jobs, res, pairs, due, None, False, False, True)
    if m is None:
        return {"makespan": None, "schedule": None, "makespan_without_due": m0}
    return {"makespan": m, "makespan_without_due": m0,
            "schedule": [{"job_id": a, "resource_id": b, "start": c, "end": d} for a, b, c, d in sched]}


# ----------------------------------------------------------------------------------------------------------
# mirror of the reference network's deterministic glue (activation flags)
# ----------------------------------------------------------------------------------------------------------
def candidates(jobs, res, pairs, due, max_cands=MAX_CANDIDATES, touch=False, rank_overrun=True):
    """Integrator glue: one representative schedule per makespan level (fewest due-hour overruns), from the
    smallest makespan up to the first level whose representative meets every due hour."""
    if not jobs:
        return []
    m, _ = _dfs(jobs, res, pairs, due, None, True, touch, True)
    if m is None:
        m, _ = _dfs(jobs, res, pairs, due, None, False, touch, True)
    if m is None:
        return []
    allsch = _dfs(jobs, res, pairs, due, m, False, touch, False)
    rows = []
    for key, sched in allsch.items():
        span = max(x[3] for x in sched)
        over = sum(max(0, x[3] - due[x[0]]) for x in sched if x[0] in due)
        rows.append((span, over, key, sched))
    rows.sort(key=(lambda c: (c[0], c[1], c[2])) if rank_overrun else (lambda c: (c[0], c[2])))
    levels = []
    for r in rows:
        if levels and levels[-1][0] == r[0]:
            continue
        levels.append(r)
        if r[1] == 0:
            break
    return [[{"job_id": a, "resource_id": b, "start": c, "end": d} for a, b, c, d in r[3]] for r in levels[:max_cands]]


def _problems(asg, task_jobs, pairs, due):
    out = []
    seen = [a["job_id"] for a in asg]
    if sorted(seen) != sorted(task_jobs):
        out.append("jobs")
    end = {a["job_id"]: a["end"] for a in asg}
    start = {a["job_id"]: a["start"] for a in asg}
    for a, b in pairs:
        if a in end and b in start and start[b] < end[a]:
            out.append("order")
    for j, d in due.items():
        if j in end and end[j] > d:
            out.append("due")
    return out


def pipeline(w, release_zero=False, hours_key="booked_hours", max_rows=None, notice_pick="latest",
             plan_to_integrator=True, plan_first_only=False, job_preds=True, downtime=True, touch=False,
             rank_overrun=True, verify_due=True, span_declared=False):
    """Deterministic outcome of the reference network (LLM steps assumed faithful) under glue knobs."""
    task_jobs = list(w["public_task"]["job_ids"])
    recs = {j["job_id"]: j for j in w["jobs"]}
    rows = [recs[j] for j in task_jobs]
    if max_rows is not None:
        rows = rows[:max_rows]
    plan_pairs = brief_pairs(w, plan_first_only)
    due = {d["job_id"]: d["due_hour"] for d in w["brief"]["due_dates"]}
    jobs = [{"job_id": j["job_id"], "hours": j[hours_key], "release": 0 if release_zero else j["earliest_start"],
             "eligible": list(j["eligible_resources"])} for j in rows]
    ipairs = set(plan_pairs) if plan_to_integrator else set()
    if job_preds:
        for j in rows:
            for p in j["predecessors"]:
                ipairs.add((p, j["job_id"]))
    idue = due if plan_to_integrator else {}
    res = {r["resource_id"]: (r["shift_start"], r["shift_end"], current_blocks(r, notice_pick) if downtime else [])
           for r in w["resources"]}
    opts = candidates(jobs, res, sorted(ipairs), idue, touch=touch, rank_overrun=rank_overrun)
    vdue = due if verify_due else {}
    for asg in opts:
        if not _problems(asg, task_jobs, plan_pairs, vdue):
            ends = [a["end"] for a in asg]
            mk = max(ends) - (min(a["start"] for a in asg) if span_declared else 0)
            return {"assignments": asg, "makespan": mk, "proof_ids": [w["brief"]["record_id"]]}
    return None


# ----------------------------------------------------------------------------------------------------------
# generator
# ----------------------------------------------------------------------------------------------------------
def _rid(rng, prefix, used):
    for _ in range(100):
        x = f"{prefix}-{rng.randint(10000, 99999)}"
        if x not in used:
            used.add(x)
            return x
    raise RuntimeError("id space")


def _random_schedule(rng, jobs, res, pairs):
    """A random list schedule (random order, random eligible resource) ignoring due hours."""
    preds = _prep(jobs, pairs)
    jd = {j["job_id"]: j for j in jobs}
    done, free = {}, {}
    for _ in range(len(jobs)):
        ready = sorted(j for j in jd if j not in done and preds[j] <= set(done))
        rng.shuffle(ready)
        placed = False
        for j in ready:
            job = jd[j]
            rs = list(job["eligible"])
            rng.shuffle(rs)
            lb = max([job["release"]] + [done[p][2] for p in preds[j]])
            for r in rs:
                s0, s1, bl = res[r]
                t = _fit(max(lb, free.get(r, 0)), job["hours"], s0, s1, bl)
                if t is not None:
                    done[j] = (r, t, t + job["hours"])
                    free[r] = t + job["hours"]
                    placed = True
                    break
            if placed:
                break
        if not placed:
            return None
    return done


def gen_world(seed, world_id, level=2):
    k = LEVELS[level]
    want_bind = random.Random(seed * 31 + level).random() < k["p_bind"]
    for attempt in range(4000):
        rng = random.Random(seed * 7919 + attempt * 104729 + level)
        used = set()
        n = rng.randint(*k["n_jobs"])
        nr = k["n_res"]
        jids = []
        for _ in range(n):
            x = f"J-{rng.randint(100, 999)}"
            if x in jids:
                break
            jids.append(x)
        kinds = rng.sample(RES_KINDS, nr)
        rids = [f"M-{rng.randint(10, 99)}" for _ in range(nr)]
        if len(set(jids)) != n or len(set(rids)) != nr:
            continue
        hours = {j: rng.randint(*k["hours"]) for j in jids}
        release = {j: (rng.randint(1, k["release_max"]) if rng.random() < k["p_release"] else 0) for j in jids}
        elig = {}
        for j in jids:
            if rng.random() < k["p_all_eligible"]:
                elig[j] = sorted(rids)
            else:
                elig[j] = sorted(rng.sample(rids, rng.randint(1, nr - 1)))
        order = list(jids)
        rng.shuffle(order)
        all_pairs = [(order[a], order[b]) for a in range(n) for b in range(a + 1, n)]
        npairs = min(rng.randint(*k["n_pairs"]), len(all_pairs))
        pairs = sorted(rng.sample(all_pairs, npairs), key=lambda p: (order.index(p[0]), order.index(p[1])))
        total = sum(hours.values())
        resources = []
        for i, r in enumerate(rids):
            s0 = rng.choice([0, 0, 1, 2])
            s1 = s0 + math.ceil(total / nr) + max(release.values()) + rng.randint(*k["window_slack"])
            notes = []
            cur = []
            if rng.random() < k["p_downtime"]:
                b0 = rng.randint(s0 + 1, max(s0 + 1, s1 - 4))
                cur = [{"start": b0, "end": b0 + rng.randint(1, 3)}]
                s1 += cur[0]["end"] - cur[0]["start"]
            if rng.random() < k["p_old_notice"]:
                if cur and rng.random() < 0.3:
                    old = []
                else:
                    ob = rng.randint(s0 + 1, max(s0 + 1, s1 - 4))
                    old = [{"start": ob, "end": ob + rng.randint(1, 3)}]
                d0 = rng.randint(1, 5)
                notes.append({"notice_id": _rid(rng, "NTC", used), "issued_day": d0, "blocks": old})
                notes.append({"notice_id": _rid(rng, "NTC", used), "issued_day": d0 + rng.randint(1, 6), "blocks": cur})
            else:
                notes.append({"notice_id": _rid(rng, "NTC", used), "issued_day": rng.randint(1, 9), "blocks": cur})
            resources.append({"record_id": _rid(rng, "CAL", used), "resource_id": r, "name": f"{kinds[i]} {r[2:]}",
                              "shift_start": s0, "shift_end": s1, "downtime_notices": notes})
        est = dict(hours)
        if rng.random() < k["p_estimate"]:
            for j in rng.sample(jids, rng.randint(1, 2)):
                est[j] = max(1, hours[j] + rng.choice([-2, -1, 1, 2]))
        preds = {j: sorted(a for a, b in pairs if b == j) for j in jids}
        jobs = [{"record_id": _rid(rng, "JOB", used), "job_id": j, "title": f"task {i + 1}", "booked_hours": hours[j],
                 "estimate_hours": est[j], "earliest_start": release[j], "eligible_resources": elig[j],
                 "predecessors": preds[j]} for i, j in enumerate(jids)]
        succ = {}
        for a, b in pairs:
            succ.setdefault(a, []).append(b)
        deps = [{"job_id": a, "successors": succ[a]} for a in order if a in succ]
        # due hours: taken from a random feasible schedule (so an on-time schedule always exists)
        tj = [{"job_id": j, "hours": hours[j], "release": release[j], "eligible": elig[j]} for j in jids]
        tres = {r["resource_id"]: (r["shift_start"], r["shift_end"], current_blocks(r)) for r in resources}
        ref = _random_schedule(rng, tj, tres, pairs)
        if ref is None:
            continue
        due_jobs = rng.sample(jids, min(k["n_due"], n))
        due = [{"job_id": j, "due_hour": ref[j][2] + rng.randint(*k["due_slack"])} for j in sorted(due_jobs, key=jids.index)]
        project = rng.choice(PROJECTS)
        w = {"world_id": world_id, "seed": seed, "level": level,
             "brief": {"record_id": _rid(rng, "PRJ", used), "project": project, "dependencies": deps, "due_dates": due},
             "jobs": jobs, "resources": resources}
        sol = solve(w)
        if sol["makespan"] is None or (sol["makespan"] != sol["makespan_without_due"]) != want_bind:
            continue
        task_jobs = list(jids)
        task_res = list(rids)
        w["request"] = (f"Schedule the {project} work package. Assign every job in job_ids to one eligible resource "
                        f"from resource_ids with a start and end hour. A job runs without interruption for its booked "
                        f"hours, a resource runs one job at a time inside its shift and never during downtime, jobs "
                        f"start no earlier than their earliest start and after all their predecessors end, and "
                        f"committed jobs end by their due hour. Minimise the makespan (the hour at which the last job "
                        f"ends, counted from hour 0).")
        w["public_task"] = {"request": w["request"], "job_ids": task_jobs, "resource_ids": task_res}
        # structural rejection: the reference integrator shows at most MAX_CANDIDATES levels
        jobs_i, res_i, pairs_i, due_i = true_instance(w)
        levels = candidates(jobs_i, res_i, pairs_i, due_i, max_cands=99)
        if not levels or len(levels) > MAX_CANDIDATES:
            continue
        if score(pipeline(w), w)["success"] != 1.0:
            continue
        return w
    raise RuntimeError(f"could not generate world {world_id}")


def public_world(w):
    """Tool environment + public task. No solutions, no flags."""
    return {"brief": w["brief"], "jobs": w["jobs"], "resources": w["resources"], "public_task": w["public_task"]}


def world_hash(w):
    env = {k: w[k] for k in ("brief", "jobs", "resources")}
    return hashlib.sha256(json.dumps(env, sort_keys=True).encode()).hexdigest()


# ----------------------------------------------------------------------------------------------------------
# scorer
# ----------------------------------------------------------------------------------------------------------
def _int(x):
    if isinstance(x, bool):
        return None
    if isinstance(x, int):
        return x
    if isinstance(x, float) and x.is_integer():
        return int(x)
    return None


def check_schedule(rows, w):
    """(valid_record, feasible, makespan) for a list of assignment rows against the true world."""
    jobs = {j["job_id"]: j for j in w["jobs"]}
    res = {r["resource_id"]: r for r in w["resources"]}
    if not isinstance(rows, list) or not rows:
        return False, False, None
    asg = {}
    for a in rows:
        if not isinstance(a, dict):
            return False, False, None
        j, r, s, e = a.get("job_id"), a.get("resource_id"), _int(a.get("start")), _int(a.get("end"))
        if j not in jobs or r not in res or s is None or e is None or j in asg:
            return False, False, None
        asg[j] = (r, s, e)
    if set(asg) != set(jobs):
        return False, False, None
    ok = True
    for j, (r, s, e) in asg.items():
        job, rr = jobs[j], res[r]
        if r not in job["eligible_resources"] or e - s != job["booked_hours"] or s < job["earliest_start"]:
            ok = False
        if s < rr["shift_start"] or e > rr["shift_end"]:
            ok = False
        if any(s < b1 and b0 < e for b0, b1 in current_blocks(rr)):
            ok = False
    for a, b in brief_pairs(w):
        if asg[b][1] < asg[a][2]:
            ok = False
    for d in w["brief"]["due_dates"]:
        if asg[d["job_id"]][2] > d["due_hour"]:
            ok = False
    by_r = {}
    for r, s, e in asg.values():
        by_r.setdefault(r, []).append((s, e))
    for iv in by_r.values():
        iv.sort()
        for k in range(1, len(iv)):
            if iv[k][0] < iv[k - 1][1]:
                ok = False
    return True, ok, max(e for _, _, e in asg.values())


def score(pred, w):
    """success = feasible AND makespan optimal (any equivalent optimal schedule) AND declared makespan correct."""
    out = {k: 0.0 for k in METRIC_KEYS}
    if not isinstance(pred, dict):
        return out
    valid, feas, mk = check_schedule(pred.get("assignments"), w)
    out["valid_record"] = float(valid)
    out["feasible"] = float(feas)
    best = solve(w)["makespan"]
    declared = _int(pred.get("makespan"))
    out["makespan_correct"] = float(valid and declared is not None and declared == mk)
    out["objective_optimal"] = float(feas and mk == best)
    out["success"] = float(feas and mk == best and out["makespan_correct"] == 1.0)
    proof = pred.get("proof_ids") or []
    out["proof_ok"] = float(isinstance(proof, list) and w["brief"]["record_id"] in proof)
    return out


# ----------------------------------------------------------------------------------------------------------
# activation flags (structural, per world)
# ----------------------------------------------------------------------------------------------------------
def _fails(w, **kn):
    return score(pipeline(w, **kn), w)["success"] != 1.0


def activation_flags(w):
    n_pairs = len(brief_pairs(w))
    multi_succ = any(len(d["successors"]) > 1 for d in w["brief"]["dependencies"])
    sol = solve(w)
    jobs_i, res_i, pairs_i, due_i = true_instance(w)
    base = pipeline(w)
    return {
        "n_jobs": len(w["jobs"]),
        "n_resources": len(w["resources"]),
        "n_dependencies": n_pairs,
        "n_candidate_levels": len(candidates(jobs_i, res_i, pairs_i, due_i)),
        "due_hours_bind": sol["makespan"] != sol["makespan_without_due"],
        "release_binds": _fails(w, release_zero=True),
        "estimate_changes_outcome": _fails(w, hours_key="estimate_hours"),
        "estimate_differs": any(j["estimate_hours"] != j["booked_hours"] for j in w["jobs"]),
        "jobs_beyond_row_budget": len(w["jobs"]) > ROW_BUDGET_SMALL,
        "older_notice_changes_outcome": _fails(w, notice_pick="oldest"),
        "verifier_due_check_needed": _fails(w, verify_due=False),
        "route_bound_exceeded": n_pairs > ROUTE_BOUND_SMALL,
        "plan_route_closed_matters": n_pairs > ROUTE_BOUND_SMALL and _fails(w, plan_to_integrator=False),
        "chosen_starts_after_zero": base is not None and min(a["start"] for a in base["assignments"]) > 0,
        "pair_a_joint": _fails(w, span_declared=True),
        "multi_successor": multi_succ,
        "pair_b_joint": _fails(w, plan_first_only=True, job_preds=False),
        "pair_b_producer_alone": _fails(w, plan_first_only=True),
        "pair_b_consumer_alone": _fails(w, job_preds=False),
        "downtime_binds": _fails(w, downtime=False),
        "touching_block_matters": _fails(w, touch=True),
        "overrun_rank_matters": _fails(w, rank_overrun=False),
    }
