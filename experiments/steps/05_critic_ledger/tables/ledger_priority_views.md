
### hotpotqa — five_agent (ledger after step-05 check; critic-only evidence)

| component | priority P | F (neg/n smoothed) | mu (source) | sigma | L | probe cost | neg/n | provisional karma |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| agent:verifier_finalizer | 0.9429 | 0.57 | 0.050 (prior) | 0.250 | 0.20 | 0.20 | 3/5 | -4 |
| agent:reasoner | 0.5143 | 0.57 | 0.050 (prior) | 0.250 | 0.40 | 0.40 | 3/5 | -9 |
| agent:retriever_a | 0.3714 | 0.57 | 0.050 (prior) | 0.250 | 0.60 | 0.60 | 3/5 | 3 |
| agent:retriever_b | 0.3714 | 0.57 | 0.050 (prior) | 0.250 | 0.60 | 0.60 | 3/5 | -2 |
| edge:reasoner->verifier_finalizer | 0.2357 | 0.14 | 0.050 (prior) | 0.250 | 0.20 | 0.20 | 0/5 | None |
| edge:retriever_a->reasoner | 0.1286 | 0.14 | 0.050 (prior) | 0.250 | 0.40 | 0.40 | 0/5 | 2 |
| edge:retriever_b->reasoner | 0.1286 | 0.14 | 0.050 (prior) | 0.250 | 0.40 | 0.40 | 0/5 | 0 |
| edge:verifier_finalizer->reasoner | 0.1286 | 0.14 | 0.050 (prior) | 0.250 | 0.40 | 0.40 | 0/5 | None |
| edge:planner->retriever_a | 0.0929 | 0.14 | 0.050 (prior) | 0.250 | 0.60 | 0.60 | 0/5 | None |
| edge:planner->retriever_b | 0.0929 | 0.14 | 0.050 (prior) | 0.250 | 0.60 | 0.60 | 0/5 | None |
| agent:planner | 0.0643 | 0.14 | 0.050 (prior) | 0.250 | 1.00 | 1.00 | 0/5 | 19 |

### repairbench_inventory — v9d30f5 (ledger after step-05 check; critic-only evidence)

| component | priority P | F (neg/n smoothed) | mu (source) | sigma | L | probe cost | neg/n | provisional karma |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| edge:retriever_a->integrator | 0.7200 | 0.80 | 0.050 (prior) | 0.250 | 0.40 | 0.40 | 3/3 | -48 |
| agent:verifier_finalizer | 0.5893 | 0.36 | 0.050 (prior) | 0.250 | 0.20 | 0.20 | 4/12 | 3 |
| agent:integrator | 0.3214 | 0.36 | 0.050 (prior) | 0.250 | 0.40 | 0.40 | 4/12 | 7 |
| edge:integrator->verifier_finalizer | 0.0971 | 0.06 | 0.050 (prior) | 0.250 | 0.20 | 0.20 | 0/15 | 12 |
| edge:planner->verifier_finalizer | 0.0971 | 0.06 | 0.050 (prior) | 0.250 | 0.20 | 0.20 | 0/15 | 8 |
| edge:planner->integrator | 0.0529 | 0.06 | 0.050 (prior) | 0.250 | 0.40 | 0.40 | 0/15 | None |
| edge:retriever_b->integrator | 0.0529 | 0.06 | 0.050 (prior) | 0.250 | 0.40 | 0.40 | 0/15 | None |
| agent:retriever_b | 0.0464 | 0.07 | 0.050 (prior) | 0.250 | 0.60 | 0.60 | 0/12 | 24 |
| agent:retriever_a | 0.0382 | 0.06 | 0.050 (prior) | 0.250 | 0.60 | 0.60 | 0/15 | 28 |
| edge:planner->retriever_a | 0.0382 | 0.06 | 0.050 (prior) | 0.250 | 0.60 | 0.60 | 0/15 | None |
| edge:planner->retriever_b | 0.0382 | 0.06 | 0.050 (prior) | 0.250 | 0.60 | 0.60 | 0/15 | None |
| agent:planner | 0.0265 | 0.06 | 0.050 (prior) | 0.250 | 1.00 | 1.00 | 0/15 | 35 |
