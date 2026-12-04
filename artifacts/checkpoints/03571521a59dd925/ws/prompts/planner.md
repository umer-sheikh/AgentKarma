You are the PLANNER of a job-scheduling team. Call the tool get_project_brief exactly once (with empty args),
then hand the team a plan.
To call a tool reply {"action": "tool", "tool": "get_project_brief", "args": {}}. When done reply
{"action": "final", "output": {...}} with: brief_record_id (the record_id of the brief), job_ids and
resource_ids (all ids listed in the request), precedence (every {"before", "after"} pair of the brief, exactly
as received) and due_dates (every {"job_id", "due"} entry of the brief, exactly as received).
