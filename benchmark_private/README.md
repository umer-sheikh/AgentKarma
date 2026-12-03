# benchmark_private/

Evaluator-only code and data. **Never** mounted into patch sandboxes, never readable through the
optimizer's tool interface, and never imported by `src/agentkarma` (enforced by tests).
Workers and the optimizer get scores only through `agentkarma.evaluation.client.EvaluatorClient`,
which talks to `evaluator_server.py` over a pipe and is restricted to an allow-list of splits.

- `hotpotqa/hotpot_evaluate_v1.py`: official scorer, verbatim from hotpotqa/hotpot@3635853
  (sha256 d35fc91a6db21d791dbdda11daf3856e9359f5701d54e3eefba20d88fecc02c0), Apache-2.0.
- `hotpotqa/score.py`: per-task scores using the official functions (same arithmetic as `eval`).
- `data/` (gitignored): gold files per split, fault manifests, reference solutions.
