| snapshot point | live agents | within-task SD of joint F1, mean [95% CI] | pooled SD | answer-change rate vs original [95% CI] | tasks with any variation | live calls / replay |
|---|---|---|---:|---|---:|---:|
| P_verifier | verifier_finalizer | 0.000 [0.000, 0.000] | 0.000 | 0.000 [0.000, 0.000] | 0/20 | 1.00 |
| P_reasoner | reasoner, verifier_finalizer | 0.007 [0.000, 0.020] | 0.029 | 0.000 [0.000, 0.000] | 1/20 | 2.00 |
| P_planner | planner, reasoner, retriever_a, retriever_b, verifier_finalizer | 0.045 [0.012, 0.085] | 0.095 | 0.160 [0.040, 0.300] | 5/20 | 5.00 |
