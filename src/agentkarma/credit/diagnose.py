"""Run the critic over saved dev traces and record evidence in a ledger (agentkarma diagnose)."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from agentkarma.credit.critic import Critic, CriticInput, build_input, load_trace
from agentkarma.credit.ledger import Ledger
from agentkarma.runtime.registry import Workspace
from agentkarma.runtime.trace import PayloadStore
from agentkarma.utils import repo_root

# development feedback the critic may see: evaluator scores only (D020); no gold content, no cost_gap
FEEDBACK_KEYS = {"hotpotqa": ("em", "f1", "sp_em", "sp_f1", "joint_em", "joint_f1"),
                 "repairbench_inventory": ("success", "feasible", "valid_record", "proof_ok", "cost_correct")}


def collect_inputs(run_dir: Path, task_ids: list[str] | None = None, bench=None) -> tuple[list[CriticInput], Workspace, dict]:
    man = json.loads((run_dir / "run_manifest.json").read_text())
    rows = [json.loads(x) for x in (run_dir / "task_results.jsonl").read_text().splitlines()]
    if task_ids:
        rows = [r for r in rows if r["task_id"] in set(task_ids)]
    ws_dir = _workspace_for(man)
    ws = Workspace(ws_dir)
    if ws.network_version() != man["network_version"]:
        raise RuntimeError("workspace on disk differs from the run's network version; refusing to diagnose")
    store = PayloadStore(run_dir / "payloads")
    keys = FEEDBACK_KEYS[man["benchmark"]]
    family = man["benchmark"]
    out = []
    for r in rows:
        if not r.get("trace_ref"):
            continue
        events = load_trace(run_dir, r["task_id"])
        task_public = (store.get(events[0].payload_ref) or {}).get("public", {})
        outcome = {k: r["scores"][k] for k in keys if k in r["scores"]}
        out.append(build_input(events, store, ws, task_public, outcome, family))
    return out, ws, man


def _workspace_for(man: dict) -> Path:
    net = man["run_id"].split("__")[2]  # run ids embed the network label (variant-specific for repairbench)
    root = repo_root()
    if net.startswith("arb2_"):  # AgentRepairBench v2: arb2_<domain>_<variant>
        _, dom, vid = net.split("_", 2)
        return root / "data/repairbench/v2" / dom / "variants" / vid
    if net.startswith("inventory_v"):
        return root / "data/repairbench/inventory/variants" / net.split("_", 1)[1]
    if net == "inventory_single_agent":
        return root / "configs/networks/repairbench/single_agent"
    mapping = {"hotpotqa_five_agent": "configs/networks/hotpotqa/five_agent",
               "hotpotqa_single_agent": "configs/networks/hotpotqa/single_agent"}
    return root / mapping[net]


def estimate_tokens(ci: CriticInput, system_chars: int) -> int:
    return int((len(ci.text) + system_chars) / 3.2) + 300


def diagnose(run_dir: Path, critic: Critic, ledger: Ledger | None, out_jsonl: Path, task_ids: list[str] | None = None,
             concurrency: int = 4) -> list[dict]:
    inputs, ws, man = collect_inputs(run_dir, task_ids)
    versions = ws.component_versions()
    results = []

    def one(ci: CriticInput) -> dict:
        res = critic.review(ci)
        return {"run_id": man["run_id"], "task_id": ci.task_id, "family": ci.family, "outcome": ci.outcome,
                "input_chars": len(ci.text), **asdict(res)}

    with ThreadPoolExecutor(concurrency) as ex:
        results = list(ex.map(one, inputs))
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with open(out_jsonl, "a") as f:
        for r in results:
            f.write(json.dumps(r) + "\n")
    if ledger is not None:
        ledger.register_versions(versions, ws.network_version())
        for r in results:
            if r["status"] != "ok":
                continue
            ledger.record_critic_result(run_id=r["run_id"], task_id=r["task_id"], family=r["family"], votes=r["votes"],
                                        rejected=r["rejected"], critic_model=r["model_id"],
                                        prompt_version=r["prompt_version"], participants=versions)
            ledger.record_cost("critic", r["model_id"], r["usage"].get("input_tokens", 0), r["usage"].get("output_tokens", 0),
                               r["usd"], {"task_id": r["task_id"]})
    return results
