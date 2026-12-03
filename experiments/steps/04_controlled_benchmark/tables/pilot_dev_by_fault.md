| condition | faulty component | worlds | success [95% Wilson] | feasible | success when activation flag on | flag off |
|---|---|---:|---|---:|---:|---:|
| B0 · healthy | — | 12 | 0.833 [0.552, 0.953] | 0.833 | — | — |
| B0 · serialization_drop | edge retriever_a→integrator | 12 | 0.083 [0.015, 0.354] | 0.083 | 1/12 | — |
| B0 · wrong_field_mapping | agent retriever_b (tool adapter) | 12 | 0.000 [0.000, 0.243] | 0.583 | 0/1 | 0/11 |
| B0 · context_truncation | agent integrator (context policy) | 12 | 0.333 [0.138, 0.609] | 0.500 | 0/8 | 4/4 |
| B0 · missing_verification_predicate | agent verifier (predicate) | 12 | 0.417 [0.193, 0.680] | 0.417 | 0/7 | 5/5 |
| B1 · single agent (same tools) | — | 12 | 0.167 [0.047, 0.448] | 0.167 | — | — |
