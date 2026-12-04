import asyncio
import importlib.util
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

from agentkarma.benchmarks.repairbench import tools_scheduling as T
from agentkarma.providers.mock import MockProvider
from agentkarma.runtime.registry import Workspace
from agentkarma.runtime.schemas import TaskContext
from agentkarma.runtime.session import run_task

D = Path("benchmark_private/repairbench/domains/scheduling")


def load(n, p):
    spec = importlib.util.spec_from_file_location(n, p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


W = load("W", D / "world.py")
M = load("M", D / "mutations.py")


def _results(msgs):
    return [
        json.loads(m["content"][len("TOOL_RESULT ") :])
        for m in msgs
        if m["role"] == "user" and m["content"].startswith("TOOL_RESULT ")
    ]


def responder(agent, msgs, i):
    user0 = msgs[1]["content"]
    res = _results(msgs)
    if agent == "planner":
        if not res:
            return {"action": "tool", "tool": "get_project_brief", "args": {}}
        r = res[-1]
        jids = json.loads(user0.split("Job ids: ")[1].split("\n")[0])
        rids = json.loads(user0.split("Resource ids: ")[1].split("\n")[0])
        return {
            "action": "final",
            "output": {
                "brief_record_id": r["record_id"],
                "job_ids": jids,
                "resource_ids": rids,
                "precedence": r["precedence"],
                "due_dates": r["due_dates"],
            },
        }
    if agent == "retriever_a":
        if not res:
            return {
                "action": "tool",
                "tool": "read_job_specs",
                "args": {"job_ids": json.loads(user0.split(": ", 1)[1])},
            }
        return {"action": "final", "output": {"records": res[-1]["records"]}}
    if agent == "retriever_b":
        ids = json.loads(user0.split(": ", 1)[1])
        if len(res) < len(ids):
            return {
                "action": "tool",
                "tool": "read_resource_calendar",
                "args": {"resource_id": ids[len(res)]},
            }
        out = [
            {k: r[k] for k in ("record_id", "resource_id", "shift_start", "shift_end", "downtime_notices")}
            for r in res
        ]
        return {"action": "final", "output": {"resources": out}}
    if agent == "integrator":
        opts = [json.loads(ln[2:]) for ln in user0.splitlines() if ln.startswith("- {")]
        return {"options": opts}
    if agent == "verifier_finalizer":
        c = json.loads(user0.split("Plan constraints: ")[1].split("\n")[0])
        opts = [json.loads(ln[2:]) for ln in user0.splitlines() if ln.startswith("- {")]
        for o in opts:
            if not o["problems"]:
                return {
                    "option_id": o["option_id"],
                    "assignments": o["assignments"],
                    "makespan": o["makespan"],
                    "proof_ids": [c.get("brief_record_id")],
                    "note": "ok",
                }
        o = opts[0] if opts else {"option_id": "none", "assignments": [], "makespan": 0}
        return {
            "option_id": o["option_id"],
            "assignments": o["assignments"],
            "makespan": o["makespan"] or 0,
            "proof_ids": [],
            "note": "none",
        }
    raise RuntimeError(agent)


def ws_for(name, root):
    d = Path(root) / name
    if not d.exists():
        shutil.copytree(D / "reference_network", d)
        M.apply(d, name)
    return Workspace(d)


async def run_one(ws, w):
    task = TaskContext(
        task_id="t__" + w["world_id"],
        benchmark="arb2_scheduling",
        public=w["public_task"],
        group_id=w["world_id"],
    )
    env = {k: v for k, v in W.public_world(w).items() if k != "public_task"}
    r = await run_task(
        ws,
        MockProvider(responder=responder),
        task,
        tools=T.registry(),
        tool_state=json.loads(json.dumps(env)),
    )
    pred = {k: (r.final_output or {}).get(k) for k in W.PREDICTION_KEYS}
    return W.score(pred, w)["success"], r


if __name__ == "__main__":
    level = int(sys.argv[1])
    base = int(sys.argv[2])
    n = int(sys.argv[3])
    root = tempfile.mkdtemp()
    worlds = [W.gen_world(base + i, f"w{i}", level) for i in range(n)]
    flags = [W.activation_flags(w) for w in worlds]
    tot_bad = 0
    for name in M.VARIANTS:
        ws = ws_for(name, root)
        act = M.MUTATIONS[name]["activation"]
        succ = []
        t0 = time.time()
        for w in worlds:
            s, _ = asyncio.run(run_one(ws, w))
            succ.append(s)
        exp = [0.0 if (act and f[act]) else 1.0 for f in flags]
        bad = [i for i in range(n) if succ[i] != exp[i]]
        tot_bad += len(bad)
        print(
            f"{name:32s} succ={sum(succ):.0f}/{n} flag_on={sum(1 for f in flags if act and f[act])} mismatches={bad} t={time.time() - t0:.1f}s"
        )
    print("TOTAL mismatches", tot_bad)
