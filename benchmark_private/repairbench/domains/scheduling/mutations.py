"""PRIVATE: persistent executable mutations of the reference scheduling network (AgentRepairBench v2).

Each entry is a set of exact textual edits (each asserted to occur exactly once) to workspace files, with the
changed component(s), family, kind, activation flag (from world.activation_flags) and role. The resulting
workspaces contain no words that reveal the change. The reference patch (= original file contents) is
recorded by the builder.
"""

H = "harness.py"
Y = "network.yaml"
P_PLAN = "prompts/planner.md"
P_VER = "prompts/verifier.md"

_CAL_OLD = '''def calendar_contract(payload):
    return {"resources": [{k: c.get(k) for k in CAL_FIELDS} for c in payload.get("resources", [])]}
'''
_CAL_NEW = '''def calendar_contract(payload):
    rows = []
    for item in payload.get("resources", []):
        row = {}
        for key in CAL_FIELDS:
            row[key] = item.get(key)
        rows.append(row)
    return {"resources": rows}
'''

_DUE_CHECK = '''    for d in plan.get("due_dates") or []:
        j, due = d.get("job_id"), d.get("due")
        if _is_int(end.get(j)) and _is_int(due) and end[j] > due:
            out.append(f"{j} ends after its due hour {due}")
'''

_VER_OLD = ('  1. every committed job ends at or before its due hour (due_dates);\n'
            '  2. no job starts before each of its predecessors ends (precedence);\n'
            '  3. every job of the request appears exactly once.\n')
_VER_NEW = ('  1. no job starts before each of its predecessors ends (precedence);\n'
            '  2. every job of the request appears exactly once.\n')

_JOB_PREDS = '''    for j in jobs:
        for a in j.get("after") or []:
            if isinstance(a, str):
                out.add((a, j["job_id"]))
'''

MUTATIONS = {
    "healthy": {"family": "healthy", "kind": "control", "role": "main", "components": [], "edits": [],
                "activation": None, "notes": "reference network"},
    # behaviour-preserving rewrite of the calendar edge contract (loop instead of comprehension)
    "sham_refactor": {
        "family": "sham_refactor", "kind": "sham", "role": "main", "components": ["edge:retriever_b->integrator"],
        "edits": [(H, _CAL_OLD, _CAL_NEW)], "activation": None,
        "notes": "calendar_contract rewritten with explicit loops; identical output"},
    # semantically equivalent rewording of one planner prompt phrase
    "sham_prompt": {
        "family": "sham_prompt", "kind": "sham", "role": "main", "components": ["agent:planner"],
        "edits": [(P_PLAN, "then hand the team a plan.", "then give the team a plan.")], "activation": None,
        "notes": "planner prompt: 'hand the team a plan' -> 'give the team a plan'"},
    # edge: the job contract stops serialising the earliest start, the integrator assumes hour 0
    "serialization_drop": {
        "family": "serialization_loss", "kind": "edge", "role": "main", "components": ["edge:retriever_a->integrator"],
        "edits": [(H, 'JOB_FIELDS = ["record_id", "job_id", "hours", "release", "eligible", "after"]',
                   'JOB_FIELDS = ["record_id", "job_id", "hours", "eligible", "after"]')],
        "activation": "release_binds",
        "notes": "JOB_FIELDS loses 'release'; candidate schedules start jobs before their earliest start"},
    # node: the job-card adapter maps the informational estimate instead of the booked hours
    "wrong_field_mapping": {
        "family": "wrong_field_mapping", "kind": "node", "role": "main", "components": ["agent:retriever_a"],
        "edits": [(H, '"hours": r.get("booked_hours")', '"hours": r.get("estimate_hours")')],
        "activation": "estimate_changes_outcome",
        "notes": "adapt_jobs maps estimate_hours to hours; durations differ for some jobs"},
    # node: the integrator's job-row budget is too small, later job cards never reach the glue
    "context_truncation": {
        "family": "context_truncation", "kind": "node", "role": "main", "components": ["agent:integrator"],
        "edits": [(Y, "context_policy: {max_job_rows: 30, max_candidates: 4}",
                   "context_policy: {max_job_rows: 5, max_candidates: 4}")],
        "activation": "jobs_beyond_row_budget",
        "notes": "max_job_rows 30 -> 5; candidate schedules miss jobs when a project has > 5 jobs"},
    # node: the downtime memory writer keeps the first-listed (oldest) notice instead of the latest one
    "stale_memory_selection": {
        "family": "stale_memory_selection", "kind": "node", "role": "main", "components": ["agent:retriever_b"],
        "edits": [(H, 'cur = max(notes, key=lambda n: n.get("issued_day") or 0)',
                   'cur = min(notes, key=lambda n: n.get("issued_day") or 0)')],
        "activation": "older_notice_changes_outcome",
        "notes": "remember_downtime keeps the earliest-issued notice instead of the latest (max -> min on issued_day)"},
    # node: the due-hour predicate is removed from the verifier's checks (code + prompt)
    "missing_verification_predicate": {
        "family": "missing_verification_predicate", "kind": "node", "role": "main",
        "components": ["agent:verifier_finalizer"],
        "edits": [(P_VER, _VER_OLD, _VER_NEW), (H, _DUE_CHECK, "")],
        "activation": "verifier_due_check_needed",
        "notes": "_problems no longer reports due-hour overruns; the smallest-makespan option is chosen even if late"},
    # edge: the routing condition of planner->integrator uses a bound that is too small
    "wrong_routing_condition": {
        "family": "wrong_routing_condition", "kind": "edge", "role": "main", "components": ["edge:planner->integrator"],
        "edits": [(H, "return len(pairs) <= 12 and", "return len(pairs) <= 3 and")],
        "activation": "plan_route_closed_matters",
        "notes": "plan_in_scope bound 12 -> 3: plans with > 3 dependencies never reach the integrator, which then "
                 "ranks candidates without due hours (dependencies still come from the job cards)"},
    # pair (producer edge contract + consumer verifier): makespan re-derived as (last end - first start) by the
    # proposal contract; the verifier stops re-deriving it and trusts the option's figure. Each alone is masked.
    "interacting_pair_a": {
        "family": "interacting_pair", "kind": "pair", "role": "main",
        "components": ["edge:integrator->verifier_finalizer", "agent:verifier_finalizer"],
        "edits": [(H, '            q["makespan"] = max(ends)\n',
                   '            q["makespan"] = max(ends) - min(a.get("start", 0) for a in rows)\n'),
                  (H, "    return max(ends) if ends else None\n\n\ndef _problems",
                   '    return o.get("makespan", max(ends) if ends else None)\n\n\ndef _problems')],
        "activation": "pair_a_joint",
        "notes": "producer: proposal_contract writes span (last end - first start) as makespan; consumer: "
                 "_option_span trusts the option's makespan. Producer alone is masked by the verifier's own "
                 "re-derivation; consumer alone sees correct figures. Joint: declared makespan is wrong whenever the "
                 "chosen schedule starts after hour 0. Each single repair restores success."},
    # pair (producer planner adapter + consumer integrator glue): the brief adapter keeps only the first successor
    # of each job; the integrator stops merging predecessors from the job cards. Each alone is masked.
    "interacting_pair_b": {
        "family": "interacting_pair", "kind": "pair", "role": "main",
        "components": ["agent:planner", "agent:integrator"],
        "edits": [(H, 'for s in d.get("successors", []):', 'for s in d.get("successors", [])[:1]:'),
                  (H, _JOB_PREDS, "")],
        "activation": "pair_b_joint",
        "notes": "producer: adapt_brief keeps one successor per job (plan loses dependencies); consumer: _pairs "
                 "ignores job-card predecessors. Producer alone: the integrator still has every dependency from the "
                 "job cards; consumer alone: the plan still has every dependency. Joint: candidate schedules may "
                 "break a lost dependency and the verifier (plan-based) does not see it."},
    # node with two valid repair locations: the downtime memory is written under a key the integrator does not read
    "multi_repair": {
        "family": "memory_key_mismatch", "kind": "node", "role": "main", "components": ["agent:retriever_b"],
        "edits": [(Y, "memory: {write: {downtime: remember_downtime}}", "memory: {write: {outages: remember_downtime}}")],
        "activation": "downtime_binds",
        "notes": "retriever_b writes memory key 'outages' but the integrator reads 'downtime', so the glue sees no "
                 "downtime. Valid repairs: (1) retriever_b writes key 'downtime' again (network.yaml, agent "
                 "retriever_b); (2) the integrator reads key 'outages' (network.yaml memory.read of agent integrator; "
                 "build_integrator merges every memory key it reads, so no code change is needed)."},
    # held-out: boundary comparison in the downtime overlap test (touching intervals counted as overlapping)
    "heldout_boundary": {
        "family": "boundary_comparison", "kind": "node", "role": "heldout", "components": ["agent:integrator"],
        "edits": [(H, "if t < b[1] and b[0] < t + h:", "if t <= b[1] and b[0] <= t + h:")],
        "activation": "touching_block_matters",
        "notes": "_fits treats a job that ends exactly when downtime begins (or starts exactly when it ends) as "
                 "overlapping, so schedules are pushed later than necessary"},
    # held-out: wrong sort key when picking each makespan level's representative (ignores due-hour overrun)
    "heldout_ordering": {
        "family": "sort_key", "kind": "node", "role": "heldout", "components": ["agent:integrator"],
        "edits": [(H, 'rows.sort(key=lambda c: (c["makespan"], c["overrun"], c["key"]))',
                   'rows.sort(key=lambda c: (c["makespan"], c["key"]))')],
        "activation": "overrun_rank_matters",
        "notes": "_candidates ranks schedules of equal makespan by assignment key only, so the representative of "
                 "the optimal level can be a late schedule and the on-time optimum is never offered"},
}

VARIANTS = ["healthy", "sham_refactor", "sham_prompt", "serialization_drop", "wrong_field_mapping",
            "context_truncation", "stale_memory_selection", "missing_verification_predicate",
            "wrong_routing_condition", "interacting_pair_a", "interacting_pair_b", "multi_repair",
            "heldout_boundary", "heldout_ordering"]


def apply(ws_dir, name):
    """Apply mutation `name` to a copied workspace dir; return the reference patch (original file contents)."""
    from pathlib import Path

    ref = {}
    for rel, old, new in MUTATIONS[name]["edits"]:
        p = Path(ws_dir) / rel
        text = p.read_text()
        if text.count(old) != 1:
            raise AssertionError(f"mutation {name}: pattern must occur exactly once in {rel}: {old[:60]!r}")
        ref.setdefault(rel, text)
        p.write_text(text.replace(old, new))
    return ref
