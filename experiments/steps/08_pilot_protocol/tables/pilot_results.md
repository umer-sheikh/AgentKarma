| benchmark | fault family | method | outcomes per episode | accepted | first change hits fault | final = healthy | frozen eval (split, n) | static | Claude $ | worker runs |
|---|---|---|---|---:|---|---|---|---|---:|---:|
| repairbench | serialization_loss | agentkarma | accepted|accepted|no_failures_in_batch | 2 | True | False | 0.917 (locked, 12) | 0.000 | 0.588 | 30 |
| repairbench | serialization_loss | raw_history | accepted|rejected|no_failures_in_batch | 1 | True | False | 0.833 (locked, 12) | 0.000 | 0.254 | 30 |
| repairbench | serialization_loss | lowest_karma | accepted|rejected|no_failures_in_batch | 1 | True | False | 0.833 (locked, 12) | 0.000 | 0.463 | 30 |
| repairbench | serialization_loss | random | rejected|rejected|rejected | 0 | False | False | 0.000 (locked, 12) | 0.000 | 0.171 | 36 |
| repairbench | wrong_field_mapping | agentkarma | probe_rejected|probe_rejected|probe_rejected | 0 | False | False | 0.000 (locked, 12) | 0.000 | 1.417 | 12 |
| repairbench | wrong_field_mapping | raw_history | accepted|accepted|no_failures_in_batch | 2 | True | False | 0.917 (locked, 12) | 0.000 | 0.301 | 30 |
| repairbench | wrong_field_mapping | lowest_karma | rejected|accepted|no_failures_in_batch | 1 | False | False | 0.833 (locked, 12) | 0.000 | 0.908 | 30 |
| repairbench | wrong_field_mapping | random | rejected|rejected|rejected | 0 | False | False | 0.000 (locked, 12) | 0.000 | 0.165 | 36 |
| repairbench | context_truncation | agentkarma | probe_rejected|probe_rejected|probe_rejected | 0 | False | False | 0.333 (locked, 12) | 0.333 | 1.021 | 12 |
| repairbench | context_truncation | raw_history | rejected|rejected|rejected | 0 | True | False | 0.333 (locked, 12) | 0.333 | 0.460 | 36 |
| repairbench | context_truncation | lowest_karma | rejected|rejected|rejected | 0 | True | False | 0.333 (locked, 12) | 0.333 | 0.915 | 24 |
| repairbench | context_truncation | random | rejected|rejected|rejected | 0 | False | False | 0.333 (locked, 12) | 0.333 | 0.174 | 36 |
| repairbench | missing_verification_predicate | agentkarma | accepted|accepted|probe_rejected | 2 | True | False | 0.917 (locked, 12) | 0.583 | 0.437 | 30 |
| repairbench | missing_verification_predicate | raw_history | accepted|rejected|rejected | 1 | True | False | 0.833 (locked, 12) | 0.583 | 0.414 | 36 |
| repairbench | missing_verification_predicate | lowest_karma | accepted|accepted|no_failures_in_batch | 2 | True | False | 0.917 (locked, 12) | 0.583 | 0.290 | 30 |
| repairbench | missing_verification_predicate | random | rejected|rejected|rejected | 0 | True | False | 0.583 (locked, 12) | 0.583 | 0.122 | 36 |
| repairbench | healthy | agentkarma | no_failures_in_batch|accepted|no_failures_in_batch | 1 | — | False | 0.917 (locked, 12) | 0.833 | 0.166 | 24 |
| hotpotqa | natural | agentkarma | probe_rejected|probe_rejected|probe_rejected | 0 | — | — | 0.427 (pilot, 50) | 0.427 | 1.069 | 18 |
| hotpotqa | natural | raw_history | rejected|rejected|rejected | 0 | — | — | 0.427 (pilot, 50) | 0.427 | 0.450 | 54 |
