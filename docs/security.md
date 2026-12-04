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
  per-stage or global cap (`configs/budget.yaml`: $120 hard max, raised from $100 by the user on 2026-12-04). Actual usage is appended to
  `artifacts/cost_ledger.jsonl` (append-only, file-locked). Spend survives restarts because caps are
  recomputed from the ledger.

## Label isolation (implemented in step 03; enforced by tests)
- Public task records (question + permitted context) are the only thing workers and the optimizer see.
- Answers, supporting facts, hidden tests, fault manifests and reference patches live under
  `benchmark_private/` (data gitignored) and are read only by the evaluator process.
- Locked/test splits are not reachable from the optimizer: no test scorer in its tool list. The
  evaluation CLI never instantiates the Anthropic provider.

## Patch execution (implemented and tested in step 06)
- Model-written harness code is never imported into the host process. `programming/sandbox.py` copies the
  candidate workspace to `/tmp/ak_sandbox_<uid>/ws_*` and serves its functions from
  `harness_server.py` (stdlib only) over a JSON pipe, started with `unshare -rnm`. The namespace has:
  - **no network** (fresh net namespace);
  - **tmpfs over** the repo, `~/Downloads` (other projects' `.env` files), `~/.ssh`, `~/.claude`,
    `~/.config`, `~/.cache` and `/l/users/<user>` (models, data);
  - an empty environment (no credentials; HOME = sandbox dir);
  - RLIMIT_AS 1 GB, RLIMIT_CPU 120 s, 64 open files, 10 MB max file size;
  - a per-call wall-clock timeout (default 10 s) after which the process is killed.
- An adversarial test (`tests/unit/test_sandbox_patch.py`) runs a deliberately malicious harness with the
  guard bypassed. It cannot read `.env`, HotpotQA locked gold, `~/.ssh/id_rsa`, another project's `.env`
  or the model directory, cannot connect out, cannot write into the repo, sees no credential variables, and
  an infinite loop is killed by the timeout.
- All probe replays, optimizer runs and frozen-checkpoint evaluations use the sandboxed executor.
  `InProcessHarness` is reserved for engineer-written reference code and unit tests.
- The static guard (`programming/guard.py`) is defense in depth: editable-file allowlist, no path traversal,
  stdlib import allowlist, forbidden builtins/dunders/`while`/`global`, frozen topology, tools, budgets
  and call caps, and rejection of record-id-like literals (hard-coded answers).
- Podman/Docker were not usable on this node (decision D006).

## Deployment
- `evaluation/deploy.py` (`agentkarma evaluate --no-critic`) never imports the Anthropic provider or SDK
  (tested in a fresh interpreter) and asserts this before and after evaluation. Only this path may create
  an evaluator client with access to the locked split.
