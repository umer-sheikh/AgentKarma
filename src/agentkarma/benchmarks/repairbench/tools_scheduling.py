"""Scheduling domain (AgentRepairBench v2): deterministic, read-only tools over a generated world.

The world is the task *environment* (not a label). It reaches agents only through these tools and is
never placed in `task.public` (which holds only the request text and the job / resource id lists).
Information is split across tools: the project brief (dependencies, due hours), the job cards
(durations, earliest starts, eligible resources, predecessors) and the resource calendars (shift
windows, downtime notices). Optimal schedules are computed only by the private evaluator.
"""

from __future__ import annotations

import copy

from agentkarma.runtime.tools import Tool, ToolError, ToolRegistry


def get_project_brief(state: dict) -> dict:
    b = state["brief"]
    return {"record_id": b["record_id"], "project": b["project"],
            "dependencies": copy.deepcopy(b["dependencies"]),
            "due_dates": copy.deepcopy(b["due_dates"]),
            "rules": "a job listed as a successor may start only after its predecessor job has ended; "
                     "committed jobs (due_dates) must end at or before their due_hour; times are integer hours"}


def read_job_specs(state: dict, job_ids: list) -> dict:
    by_id = {j["job_id"]: j for j in state["jobs"]}
    bad = [j for j in job_ids if j not in by_id]
    if bad:
        raise ToolError(f"unknown job_id(s) {bad!r}")
    return {"records": [copy.deepcopy(by_id[j]) for j in job_ids],
            "note": "a job occupies its resource for exactly booked_hours; estimate_hours is the original "
                    "planning estimate (informational only)"}


def read_resource_calendar(state: dict, resource_id: str) -> dict:
    r = next((r for r in state["resources"] if r["resource_id"] == resource_id), None)
    if r is None:
        raise ToolError(f"unknown resource_id {resource_id!r}")
    return {"record_id": r["record_id"], "resource_id": r["resource_id"], "name": r["name"],
            "shift_start": r["shift_start"], "shift_end": r["shift_end"],
            "downtime_notices": copy.deepcopy(r["downtime_notices"]),
            "note": "jobs must lie inside [shift_start, shift_end]; the most recently issued downtime notice "
                    "replaces all earlier notices; a downtime block [start, end) blocks the resource"}


def registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(Tool("get_project_brief", "Project brief: job dependencies (predecessor -> successors) and due hours "
                      "of committed jobs.", {"type": "object", "properties": {}, "additionalProperties": False},
                      get_project_brief))
    reg.register(Tool("read_job_specs", "Job cards for a list of job ids: booked hours, earliest start, eligible "
                      "resources and predecessors.",
                      {"type": "object", "properties": {"job_ids": {"type": "array", "items": {"type": "string"},
                                                                    "minItems": 1}},
                       "required": ["job_ids"], "additionalProperties": False}, read_job_specs))
    reg.register(Tool("read_resource_calendar", "Calendar of one resource: shift window and downtime notices.",
                      {"type": "object", "properties": {"resource_id": {"type": "string"}},
                       "required": ["resource_id"], "additionalProperties": False}, read_resource_calendar))
    return reg
