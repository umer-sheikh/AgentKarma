"""Credit rubric: failure categories, roles in a failure, signed-credit anchors, and the vote schema."""

from __future__ import annotations

CATEGORIES = [
    "missing_context",          # needed information never reached the component
    "retrieval_error",          # wrong/stale/incomplete retrieval or tool use
    "field_mapping",            # wrong field/unit/value mapping in an adapter or transformation
    "serialization",            # information lost or altered in transport along an edge
    "reasoning_error",          # wrong inference/computation from correct inputs
    "instruction_violation",    # role or output contract violated
    "verification_miss",        # a check that the component is responsible for was not done / wrong
    "routing_termination",      # wrong routing condition or premature/late termination
    "format_error",             # schema / formatting problem
    "none",                     # no failure attributable (use with positive or neutral credit)
]
ROLES = ["originator", "propagator", "corrector", "interface", "faithful", "unknown"]

ANCHORS = {
    -1.0: "clear harmful deviation that by itself explains the failure",
    -0.5: "partial harm / contributed to the failure",
    0.0: "neutral (use unknown=true when evidence is missing instead of 0)",
    0.5: "useful contribution",
    1.0: "clear critical contribution to success or to catching an error",
}

VOTE_SCHEMA = {
    "type": "object",
    "properties": {
        "task_id": {"type": "string"},
        "summary": {"type": "string"},
        "votes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "component_id": {"type": "string"},
                    "version": {"type": "string"},
                    "event_ids": {"type": "array", "items": {"type": "string"}},
                    "category": {"type": "string", "enum": CATEGORIES},
                    "role": {"type": "string", "enum": ROLES},
                    "signed_credit": {"type": "number"},
                    "local_correctness": {"type": "boolean"},
                    "confidence": {"type": "number"},
                    "unknown": {"type": "boolean"},
                    "evidence": {"type": "string"},
                    "role_violation": {"type": "string"},
                    "proposed_probe": {"type": "string"},
                    "alternatives": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["component_id", "version", "event_ids", "category", "role", "signed_credit",
                             "local_correctness", "confidence", "unknown", "evidence", "role_violation",
                             "proposed_probe", "alternatives"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["task_id", "summary", "votes"],
    "additionalProperties": False,
}
