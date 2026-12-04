"""Run a network workspace on a benchmark split; save traces, per-task results, official metrics.

Output: artifacts/runs/<run_id>/
  run_manifest.json  config digest, status (incomplete/complete), git, model, split hash
  task_results.jsonl one row per task (spec §10 fields + per-metric breakdown)
  predictions.json   official prediction format
  traces/<task>.events.jsonl, payloads/   full observable trace
  metrics.csv        official aggregate metrics + bootstrap CIs
Resume: re-running with the same config digest skips tasks already in task_results.jsonl;
a different digest refuses to write into the same run dir.
"""

from __future__ import annotations

import asyncio
import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from agentkarma.benchmarks.base import Benchmark
from agentkarma.doctor import git_info
from agentkarma.evaluation.client import EvaluatorClient
from agentkarma.evaluation.statistics import bootstrap_ci
from agentkarma.providers.base import GenerationSettings, ModelProvider
from agentkarma.runtime.graph import validate_trace
from agentkarma.runtime.registry import Workspace
from agentkarma.runtime.session import run_task
from agentkarma.runtime.trace import PayloadStore
from agentkarma.utils import repo_root, sha256_obj

HOTPOT_KEYS = ("em", "f1", "sp_em", "sp_f1", "joint_em", "joint_f1")


def code_digest() -> str:
    """Hash of the code that determines execution behaviour (runtime, providers, benchmark adapters/tools).
    Part of the run digest so that a behaviour change never silently resumes an older run."""
    root = repo_root() / "src/agentkarma"
    files = sorted(p for d in ("runtime", "providers", "benchmarks") for p in (root / d).rglob("*.py"))
    return sha256_obj({str(p.relative_to(root)): p.read_text() for p in files})


def config_digest(ws: Workspace, settings: GenerationSettings, model_id: str, split_ids_hash: str, seed: int) -> str:
    return sha256_obj({"network_version": ws.network_version(), "settings": settings.model_dump(), "model": model_id,
                       "split": split_ids_hash, "seed": seed, "code": code_digest()})[7:19]


def make_run_id(experiment: str, method: str, network: str, split: str, seed: int, digest: str) -> str:
    return f"{experiment}__{method}__{network}__{split}__s{seed}__{digest}"


async def run_split(*, bench: Benchmark, split: str, workspace_dir: Path, provider: ModelProvider,
                    settings: GenerationSettings, method: str, experiment: str, seed: int, concurrency: int,
                    evaluator: EvaluatorClient, task_ids: list[str] | None = None,
                    runs_root: Path | None = None, save_traces: bool = True, network_label: str | None = None,
                    harness_factory=None) -> dict:
    ws = Workspace(workspace_dir)
    primary = getattr(bench, "primary_metric", "joint_f1")
    metric_keys = getattr(bench, "metric_keys", HOTPOT_KEYS)
    success_key = "joint_em" if primary == "joint_f1" else primary
    ids = task_ids or bench.list_tasks(split)
    split_hash = sha256_obj(sorted(ids))
    content = getattr(bench, "split_content_hash", None)
    if content is not None:  # world content enters the run identity: regenerated worlds never resume old runs
        split_hash = sha256_obj({"ids": split_hash, "content": content(split)})
    settings = settings.model_copy(update={"seed": seed})
    digest = config_digest(ws, settings, provider.model_id, split_hash, seed)
    run_id = make_run_id(experiment, method, network_label or ws.spec.name, split, seed, digest)
    out = (runs_root or repo_root() / "artifacts/runs") / run_id
    out.mkdir(parents=True, exist_ok=True)
    man_p = out / "run_manifest.json"
    if man_p.exists():
        old = json.loads(man_p.read_text())
        if old["config_digest"] != digest:
            raise RuntimeError(f"run dir {out} has a different config digest; refusing to mix")
    manifest = {"run_id": run_id, "experiment": experiment, "method": method, "benchmark": bench.name, "split": split,
                "seed": seed, "config_digest": digest, "network": network_label or ws.spec.name, "network_version": ws.network_version(),
                "component_versions": ws.component_versions(), "worker_model": provider.model_id, "code_digest": code_digest(),
                "settings": settings.model_dump(), "n_tasks": len(ids), "split_ids_sha256": split_hash,
                "git": git_info(), "started_utc": datetime.now(timezone.utc).isoformat(), "status": "incomplete",
                "claude_used": False}
    man_p.write_text(json.dumps(manifest, indent=1))
    res_p = out / "task_results.jsonl"
    done = {}
    if res_p.exists():
        for line in res_p.read_text().splitlines():
            r = json.loads(line)
            done[r["task_id"]] = r
    sem = asyncio.Semaphore(concurrency)
    store = PayloadStore(out / "payloads" if save_traces else None)
    edges = [e.id for e in ws.spec.edges if not e.feedback]
    lock = asyncio.Lock()

    async def one(tid: str) -> dict:
        async with sem:
            task = bench.load_public_task(split, tid)
            t0 = time.perf_counter()
            status, err = "ok", None
            h = harness_factory(ws) if harness_factory else None
            try:
                r = await run_task(ws, provider, task, run_id=run_id, settings=settings,
                                   tools=bench.tool_registry(), store=store, harness=h,
                                   tool_state=(bench.tool_state_factory(task) or (lambda: None))())
                final, wu = r.final_output, r.worker_usage
                status = r.status
                v = validate_trace(r.trace.events, edges)
                trace_ref = None
                if save_traces:
                    trace_ref = f"traces/{tid}.events.jsonl"
                    r.trace.to_jsonl(out / trace_ref)
                n_tool = sum(e.kind == "tool_call" for e in r.trace.events)
                tstats = v.stats | {"trace_valid": v.ok}
            except Exception as e:  # noqa: BLE001 - infrastructure failures are recorded, not hidden
                final, wu, trace_ref, n_tool, tstats = None, {}, None, 0, {}
                status, err = "infra_error", f"{type(e).__name__}: {e}"
            finally:
                if h is not None:
                    h.close()
            pred = bench.to_prediction(task, final)
            scores = await asyncio.to_thread(evaluator.score, bench.name, split, tid, pred)
            row = {"run_id": run_id, "method": method, "benchmark": bench.name, "split": split, "task_id": tid,
                   "group_id": task.group_id, "variant_id": None, "seed": seed, "checkpoint": ws.network_version(),
                   "initial_score": None, "score": scores[primary], "success": scores[success_key] == 1.0,
                   "error_type": err if status == "infra_error" else (None if status == "ok" else status),
                   "worker_input_tokens": wu.get("input_tokens", 0), "worker_output_tokens": wu.get("output_tokens", 0),
                   "worker_calls": wu.get("calls", 0), "critic_input_tokens": 0, "critic_output_tokens": 0,
                   "tool_calls": n_tool, "latency_ms": round((time.perf_counter() - t0) * 1000, 1), "status": status,
                   "trace_ref": trace_ref, "prediction": pred, "scores": scores, "trace_stats": tstats}
            async with lock:
                with open(res_p, "a") as f:
                    f.write(json.dumps(row) + "\n")
            return row

    t0 = time.perf_counter()
    todo = [t for t in ids if t not in done]
    new = await asyncio.gather(*(one(t) for t in todo))
    wall = time.perf_counter() - t0
    rows = [done.get(t) or next(r for r in new if r["task_id"] == t) for t in ids]
    if primary == "joint_f1":
        preds = {"answer": {r["task_id"]: r["prediction"]["answer"] for r in rows},
                 "sp": {r["task_id"]: r["prediction"]["sp"] for r in rows}}
    else:
        preds = {r["task_id"]: r["prediction"] for r in rows}
    (out / "predictions.json").write_text(json.dumps(preds))
    official = await asyncio.to_thread(evaluator.official_eval, bench.name, split, preds, ids)
    metrics = []
    for k in metric_keys:
        mean, lo, hi = bootstrap_ci([r["scores"][k] for r in rows], seed=seed)
        assert abs(mean - official[k]) < 1e-9, f"per-task mean {k} != official"
        metrics.append({"metric": k, "value": official[k], "unit": "fraction", "numerator": round(official[k] * len(ids), 6),
                        "denominator": len(ids), "ci_low": lo, "ci_high": hi, "method": method, "seed": seed,
                        "split": split, "config_hash": digest, "run_id": run_id})
    for k, unit in (("worker_input_tokens", "tokens"), ("worker_output_tokens", "tokens"), ("worker_calls", "calls"),
                    ("latency_ms", "ms")):
        vals = [r[k] for r in rows]
        mean, lo, hi = bootstrap_ci(vals, seed=seed)
        metrics.append({"metric": f"mean_{k}", "value": mean, "unit": unit, "numerator": sum(vals),
                        "denominator": len(vals), "ci_low": lo, "ci_high": hi, "method": method, "seed": seed,
                        "split": split, "config_hash": digest, "run_id": run_id})
    n_err = sum(r["status"] != "ok" for r in rows)
    metrics.append({"metric": "non_ok_task_rate", "value": n_err / len(rows), "unit": "fraction", "numerator": n_err,
                    "denominator": len(rows), "ci_low": None, "ci_high": None, "method": method, "seed": seed,
                    "split": split, "config_hash": digest, "run_id": run_id})
    with open(out / "metrics.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(metrics[0].keys()))
        w.writeheader()
        w.writerows(metrics)
    manifest.update({"status": "complete", "finished_utc": datetime.now(timezone.utc).isoformat(),
                     "wall_s_this_invocation": round(wall, 1), "resumed_tasks": len(done), "official": official,
                     "evaluator_requests": evaluator.n_requests})
    man_p.write_text(json.dumps(manifest, indent=1))
    return {"run_id": run_id, "out": str(out), "official": official, "wall_s": wall, "n": len(ids), "non_ok": n_err}
