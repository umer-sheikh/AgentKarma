| fault family | traces | Hit@1 | Hit@3 | MRR | mean critic credit on true component | traces with a strong negative vote (≤ −0.5) | task success |
|---|---:|---:|---:|---:|---:|---:|---:|
| serialization_loss | 3 | 3/3 | 3/3 | 1.000 | -0.80 | 3/3 | 0/3 |
| wrong_field_mapping | 3 | 0/3 | 0/3 | 0.181 | +0.27 | 3/3 | 0/3 |
| context_truncation | 3 | 1/3 | 2/3 | 0.511 | +0.00 | 1/3 | 2/3 |
| missing_verification_predicate | 3 | 0/3 | 0/3 | 0.159 | +0.53 | 0/3 | 3/3 |
| healthy | 3 | — | — | — | — | 0/3 | 3/3 |
| ALL faulty | 12 | 4/12 | 5/12 | 0.463 | -0.00 | 7/12 | 5/12 |

Opus 5.5 vs blinded Sonnet 5.5 on 8 shared RepairBench traces: top-1 component agreement 3/8; sign agreement on commonly voted components 38/42; Spearman rho of signed credit 0.774 (n=42 component votes).
