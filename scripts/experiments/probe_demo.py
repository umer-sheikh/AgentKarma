"""Step 06 experiment: matched single and pair probes with the real worker on RepairBench dev worlds.

Ops are engineer-written, feasible (no answers), and mirror diagnoses proposed by the step-05 critic.
All workspaces (incl. patched candidates) run their harness in the namespace sandbox.
"""

import argparse
import asyncio
import csv
import json
import time
from pathlib import Path

from agentkarma.benchmarks.repairbench.adapter import RepairBenchInventory
from agentkarma.credit.ledger import Ledger
from agentkarma.evaluation.client import EvaluatorClient
from agentkarma.evaluation.statistics import bootstrap_ci
from agentkarma.programming.sandbox import SandboxedHarness
from agentkarma.providers.base import GenerationSettings
from agentkarma.providers.vllm import VLLMProvider
from agentkarma.runtime.registry import Workspace
from agentkarma.runtime.replay import ProbeHarness, ProbeOp, interaction_contrasts
from agentkarma.runtime.session import run_task

SER, TRUNC = "v9d30f5", "vccd73f"


def ops_for(ws: Workspace):
    h = (ws.root / "harness.py").read_text()
    integ = (ws.root / "prompts/integrator.md").read_text()
    A = ProbeOp(name="restore_pack_size_on_stock_contract", components=["edge:retriever_a->integrator"], files={
        "harness.py": h.replace('STOCK_FIELDS = ["record_id", "supplier_id", "product_id", "available_packs"]',
                                'STOCK_FIELDS = ["record_id", "supplier_id", "product_id", "available_packs", "pack_size"]')})
    B = ProbeOp(name="neutral_integrator_wording", components=["agent:integrator"], files={
        "prompts/integrator.md": integ.replace("You are the INTEGRATOR.", "You are the INTEGRATOR agent.")})
    return A, B


def trunc_op(ws: Workspace):
    y = (ws.root / "network.yaml").read_text()
    return ProbeOp(name="raise_integrator_row_budget", components=["agent:integrator"],
                   files={"network.yaml": y.replace("context_policy: {max_stock_rows: 3}", "context_policy: {max_stock_rows: 40}")})


async def main_async(a):
    rb = RepairBenchInventory()
    prov = VLLMProvider(a.base_url, "qwen3-8b")
    settings = GenerationSettings(temperature=0.2, top_p=0.8, max_output_tokens=768)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    recs, meta = [], {"worlds": a.worlds, "K": a.k, "started": time.time()}
    led = Ledger(a.ledger)
    sem = asyncio.Semaphore(a.concurrency)
    with EvaluatorClient(("dev",)) as ev:

        async def one(vid, kind, w):
            async with sem:
                ws = Workspace(rb.workspace_for(vid))
                versions = ws.component_versions()
                tid = f"{vid}__dev_w{w:03d}"
                task = rb.load_public_task("dev", tid)
                tsf = rb.tool_state_factory(task)
                h0 = SandboxedHarness(ws)
                try:
                    orig = await run_task(ws, prov, task, run_id="s06_probe_orig", settings=settings.model_copy(update={"seed": 11}),
                                          tools=rb.tool_registry(), tool_state=tsf(), harness=h0)
                finally:
                    h0.close()

                def score(final, task=task, tid=tid):
                    return ev.score(rb.name, "dev", tid, rb.to_prediction(task, final))["success"]

                ph = ProbeHarness(original=orig, workspace=ws, task=task, provider=prov, settings=settings, score_fn=score,
                                  tool_state_factory=tsf, base_seed=2000, tools=rb.tool_registry())
                if kind == "pair":
                    A, B = ops_for(ws)
                    rs = await ph.pair_probe(A, B, repetitions=a.k)
                    op_names = {"A": A.name, "B": B.name, "AB": f"{A.name}+{B.name}", "0": "noop"}
                else:
                    op = trunc_op(ws)
                    rs = await ph.probe(op, repetitions=a.k)
                    op_names = {"intervention": op.name, "noop": "noop"}
                o_score = await asyncio.to_thread(score, orig.final_output)
                out_rows = []
                for r in rs:
                    d = r.model_dump()
                    d.update({"variant": vid, "world": f"dev_w{w:03d}", "kind": kind, "op_name": op_names[r.condition],
                              "original_score": o_score})
                    out_rows.append(d)
                print(vid, tid, kind, "orig", o_score, [(r.condition, r.score) for r in rs], flush=True)
                return vid, versions, out_rows

        results = await asyncio.gather(*(one(vid, kind, w) for vid, kind in ((SER, "pair"), (TRUNC, "single"))
                                         for w in range(a.worlds)))
    for _vid, versions, rows_ in results:
        for d in rows_:
            recs.append(d)
            led.record_probe(d, rb.name, "probe", versions)
        for pid in {d["probe_id"] for d in rows_}:
            led.close_probe(pid, versions, "probe", rb.name)
    with open(out / "probe_records.jsonl", "w") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")
    # paired effects per op (cluster = world)
    rows = []
    for (vid, cond), _grp in sorted({(r["variant"], r["condition"]): None for r in recs}.items()):
        rs = [r for r in recs if r["variant"] == vid and r["condition"] == cond]
        sc = [r["score"] for r in rs]
        m, lo, hi = bootstrap_ci(sc, clusters=[r["world"] for r in rs])
        ds = [r["delta"] for r in rs if r["delta"] is not None]
        dm, dlo, dhi = bootstrap_ci(ds, clusters=[r["world"] for r in rs if r["delta"] is not None]) if ds else (None, None, None)
        rows.append({"variant_kind": "serialization_fault" if vid == SER else "truncation_fault", "condition": cond,
                     "op": rs[0]["op_name"], "n_replays": len(rs), "mean_success": m, "ci_low": lo, "ci_high": hi,
                     "mean_delta_vs_matched_noop": dm, "delta_ci_low": dlo, "delta_ci_high": dhi,
                     "live_calls": sum(r["cost_live_calls"] for r in rs),
                     "live_tokens": sum(r["cost_input_tokens"] + r["cost_output_tokens"] for r in rs),
                     "replayed_calls": sum(r["replayed_calls"] for r in rs), "prefix_identical": all(r["prefix_identical"] for r in rs),
                     "hash_mismatch_calls": sum(r["hash_mismatch_calls"] for r in rs)})
    with open(out / "probe_effects.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    J = interaction_contrasts([__import__("agentkarma.runtime.replay", fromlist=["ProbeRecord"]).ProbeRecord(
        **{k: v for k, v in r.items() if k in __import__("agentkarma.runtime.replay", fromlist=["ProbeRecord"]).ProbeRecord.model_fields})
        for r in recs if r["kind"] == "pair"])
    with open(out / "interaction.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["task_id", "probe_id", "replicate", "R0", "RA", "RB", "RAB", "J", "patch_A", "patch_B"])
        w.writeheader()
        pid2task = {r["probe_id"]: r["task_id"] for r in recs}
        for j in J:
            w.writerow({**j, "task_id": pid2task[j["probe_id"]], "patch_A": "restore_pack_size_on_stock_contract",
                        "patch_B": "neutral_integrator_wording"})
    jm, jlo, jhi = bootstrap_ci([j["J"] for j in J], clusters=[pid2task[j["probe_id"]] for j in J])
    meta.update({"wall_s": round(time.time() - meta.pop("started"), 1), "J_mean": jm, "J_ci": [jlo, jhi], "n_J": len(J)})
    (out / "probe_meta.json").write_text(json.dumps(meta, indent=1))
    print("\n".join(f"{r['variant_kind']:20s} {r['condition']:12s} {r['op']:45s} success={r['mean_success']:.3f} "
                    f"d={r['mean_delta_vs_matched_noop']} live_calls={r['live_calls']}" for r in rows))
    print("J", meta["J_mean"], meta["J_ci"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--worlds", type=int, default=4)
    ap.add_argument("--k", type=int, default=2)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--ledger", default="artifacts/ledgers/step06_probes.sqlite")
    ap.add_argument("--out", default="experiments/steps/06_probe_patch/data")
    asyncio.run(main_async(ap.parse_args()))
