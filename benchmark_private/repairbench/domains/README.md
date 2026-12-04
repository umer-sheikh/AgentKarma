# AgentRepairBench v2 domain contract (PRIVATE)

Each domain `<d>` lives in `benchmark_private/repairbench/domains/<d>/`:

| file | contents |
|---|---|
| `world.py` | **stdlib only, self-contained** (loaded by the evaluator via `importlib`, `python -I`). Must define: `DOMAIN`, `LEVELS` (dict level -> generator knobs, levels 1..4, increasing difficulty), `PREDICTION_KEYS` (keys of the terminal agent's output passed to the scorer), `METRIC_KEYS` (first = `"success"`, the primary 0/1 metric), `gen_world(seed, world_id, level) -> dict` (full private world, deterministic in `seed`, includes `public_task` = request text + ids only), `public_world(w) -> dict` (tool environment + `public_task`; no optimal answers), `world_hash(w) -> str` (content hash used to assert split disjointness), `solve(w)` (independent reference solution), `score(pred, w) -> dict` (keys = METRIC_KEYS, floats), `activation_flags(w) -> dict` (structural, per world; names referenced by mutations). |
| `mutations.py` | `MUTATIONS` (name -> {family, kind, components, edits[(file, old, new)], activation, role, notes}) and `VARIANTS` (ordered list of 14 names). Same format as the inventory pilot (`benchmark_private/repairbench/mutations.py`). `kind` in {control, sham, node, edge, pair}; `role` in {main, heldout}. |
| `reference_network/` | healthy workspace: `network.yaml`, `harness.py`, `prompts/*.md` (+ optional `skills/`). |

Public tools for the domain: `src/agentkarma/benchmarks/repairbench/tools_<d>.py` exposing `registry() -> ToolRegistry`
(read-only functions over the tool environment `state = public_world(w)` minus `public_task`).

Build: `python -I benchmark_private/repairbench/build_v2.py --domain <d> [--phase cal|final] [--level N]`.
