# Security, isolation and data-handling

## Secrets
- `ANTHROPIC_API_KEY` lives only in `.env` (gitignored, chmod 600). `.env.example` has no values.
- `scripts/check_secrets.sh` is installed as the git pre-commit hook. It refuses `.env` and anything
  matching an Anthropic key or `ANTHROPIC_API_KEY=<value>` in the staged diff.
- `agentkarma doctor` records credentials as `present/absent` only. Provider errors pass through
  `utils.redact`. The trace payload store redacts key-like strings before writing.
- The key is never passed to worker processes, the vLLM server, harness executors or patch sandboxes.

## Live API spend
- Live Claude calls are refused unless `ALLOW_REAL_CLAUDE=1` **and** a positive `OPT_MAX_USD`.
- `CostGuard` reserves a worst-case cost before each call and refuses if it would exceed the per-run,
  per-stage or global cap (`configs/budget.yaml`: $100 hard max). Actual usage is appended to
  `artifacts/cost_ledger.jsonl` (append-only, file-locked). Spend survives restarts because caps are
  recomputed from the ledger.

## Label isolation (implemented in step 03; enforced by tests)
- Public task records (question + permitted context) are the only thing workers and the optimizer see.
- Answers, supporting facts, hidden tests, fault manifests and reference patches live under
  `benchmark_private/` (data gitignored) and are read only by the evaluator process.
- Locked/test splits are not reachable from the optimizer: no test scorer in its tool list. The
  evaluation CLI never instantiates the Anthropic provider.

## Patch execution (implemented in step 06)
- Model-written harness code is never imported into the host process. Harness functions are invoked by
  name over a JSON pipe in a subprocess started with `unshare -rnm` (no network namespace interfaces,
  private mount namespace). The subprocess has:
  - tmpfs over `benchmark_private/`, `~/.ssh`, the repo root and other private paths;
  - the candidate workspace copied read-only;
  - empty environment (no credentials);
  - CPU/memory/time rlimits.
- Static guard (AST/allowlist) rejects path traversal, evaluator/benchmark/provider edits, network or
  subprocess imports, secret access and unbounded loops. It is defense-in-depth, not the isolation boundary.
- Podman/Docker were not usable on this node (decision D006).
