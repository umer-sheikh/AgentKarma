"""Step 02 experiment: replay fidelity and stochastic no-op variance on real HotpotQA pilot tasks.

For N pilot tasks (fixed seed sample), run the static five-agent network once (original), then:
  A) full-record replay (no live agents): must reproduce the trace exactly with zero model calls;
  B) no-op replays from 3 snapshot points, K repetitions each with seeds base+k:
       P_verifier  live={verifier_finalizer}
       P_reasoner  live={reasoner, verifier_finalizer}
       P_planner   live=all agents (full rerun)
  C) same-seed repeat: P_reasoner with seed base twice -> is vLLM bitwise repeatable here?
Scores come from the independent evaluator (pilot split). Nothing here uses Claude.
"""

import argparse
import asyncio
import json
import random
import time
from pathlib import Path

from agentkarma.benchmarks.hotpotqa.adapter import HotpotQA
from agentkarma.evaluation.client import EvaluatorClient
from agentkarma.providers.base import GenerationSettings
from agentkarma.providers.vllm import VLLMProvider
from agentkarma.runtime.registry import Workspace
from agentkarma.runtime.replay import replay
from agentkarma.runtime.session import run_task
from agentkarma.runtime.trace import PayloadStore
from agentkarma.utils import repo_root

POINTS = {"P_verifier": {"verifier_finalizer"}, "P_reasoner": {"reasoner", "verifier_finalizer"},
          "P_planner": {"planner", "retriever_a", "retriever_b", "reasoner", "verifier_finalizer"}}


async def do_task(tid, bench, ws, prov, settings, ev, K, base_seed, sem, out_rows):
    async with sem:
        task = bench.load_public_task("pilot", tid)
        store = PayloadStore()
        orig = await run_task(ws, prov, task, run_id="s02_original", settings=settings.model_copy(update={"seed": 11}),
                              store=store)

        def sc(final):
            s = ev.score("hotpotqa", "pilot", tid, bench.to_prediction(task, final))
            return s["joint_f1"], s["em"]

        o_jf1, o_em = await asyncio.to_thread(sc, orig.final_output)
        base = {"task_id": tid, "orig_joint_f1": o_jf1, "orig_em": o_em, "orig_answer": (orig.final_output or {}).get("answer"),
                "n_events": len(orig.trace.events)}
        rr = await replay(orig, ws, task, prov, live_agents=set(), settings=settings.model_copy(update={"seed": 11}))
        out_rows.append({**base, "condition": "full_record", "k": 0, "seed": 11, "live": [],
                         "identical": rr.first_divergence == len(orig.trace.events) and rr.prefix_identical,
                         "prefix_hash_equal": rr.run.trace.prefix_hash() == orig.trace.prefix_hash(),
                         **rr.provider_stats})
        for name, live in POINTS.items():
            for k in range(K):
                seed = base_seed + k
                r = await replay(orig, ws, task, prov, live_agents=live, settings=settings.model_copy(update={"seed": seed}))
                jf1, em = await asyncio.to_thread(sc, r.run.final_output)
                out_rows.append({**base, "condition": name, "k": k, "seed": seed, "live": sorted(live),
                                 "joint_f1": jf1, "em": em, "answer": (r.run.final_output or {}).get("answer"),
                                 "answer_changed": (r.run.final_output or {}).get("answer") != base["orig_answer"],
                                 "first_divergence": r.first_divergence, "prefix_identical": r.prefix_identical,
                                 "status": r.run.status, **r.provider_stats})
        # same-seed repeatability (two live replays with identical seed and inputs)
        outs = []
        for rep in range(2):
            r = await replay(orig, ws, task, prov, live_agents=POINTS["P_reasoner"],
                             settings=settings.model_copy(update={"seed": base_seed}))
            outs.append(json.dumps(r.run.final_output, sort_keys=True))
            out_rows.append({**base, "condition": "same_seed_repeat", "k": rep, "seed": base_seed,
                             "live": sorted(POINTS["P_reasoner"]), "final_json": outs[-1], **r.provider_stats})


async def main_async(a):
    bench = HotpotQA()
    ids = sorted(bench.list_tasks("pilot"))
    random.Random(a.sample_seed).shuffle(ids)
    ids = sorted(ids[: a.n])
    ws = Workspace(repo_root() / "configs/networks/hotpotqa/five_agent")
    prov = VLLMProvider(a.base_url, "qwen3-8b")
    settings = GenerationSettings(temperature=0.2, top_p=0.8, max_output_tokens=768)
    rows: list[dict] = []
    sem = asyncio.Semaphore(a.concurrency)
    t0 = time.perf_counter()
    with EvaluatorClient(("pilot",)) as ev:
        await asyncio.gather(*(do_task(t, bench, ws, prov, settings, ev, a.k, a.base_seed, sem, rows) for t in ids))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "noop_variance.jsonl", "w") as f:
        for r in sorted(rows, key=lambda r: (r["task_id"], r["condition"], r["k"])):
            f.write(json.dumps(r) + "\n")
    (out / "noop_variance_meta.json").write_text(json.dumps(
        {"task_ids": ids, "n": a.n, "K": a.k, "base_seed": a.base_seed, "sample_seed": a.sample_seed,
         "points": {k: sorted(v) for k, v in POINTS.items()}, "wall_s": round(time.perf_counter() - t0, 1),
         "settings": settings.model_dump(), "network": "configs/networks/hotpotqa/five_agent",
         "network_version": ws.network_version()}, indent=1))
    print(f"done {len(rows)} rows in {time.perf_counter() - t0:.1f}s -> {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--base-seed", type=int, default=1000)
    ap.add_argument("--sample-seed", type=int, default=2)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--out", default="experiments/steps/02_trace_replay/data")
    asyncio.run(main_async(ap.parse_args()))
