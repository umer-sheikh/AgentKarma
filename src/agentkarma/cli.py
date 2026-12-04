"""AgentKarma command-line interface.

Subcommands are added step by step; unimplemented ones exit with a clear message
instead of pretending to work.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _cmd_doctor(args: argparse.Namespace) -> int:
    from agentkarma.doctor import write_manifest

    data = write_manifest(Path(args.out))
    g = data["gpu"]["gpus"]
    print(f"doctor: {len(g)} GPU(s): " + ", ".join(f"{x['name']} {x['memory_total_mib']}MiB" for x in g))
    print(f"doctor: python {data['python']['version']}, vllm {data['python']['packages'].get('vllm')}, "
          f"torch {data['python']['packages'].get('torch')}, cuda_available={data['python']['cuda'].get('cuda_available')}")
    print(f"doctor: sandbox network_blocked={data['sandbox']['network_blocked']} podman_usable={data['sandbox']['podman_usable']}")
    print(f"doctor: credentials {data['credentials']}")
    print(f"doctor: budget controls {data['budget_controls']}")
    print(f"doctor: wrote {args.out}")
    return 0


def _cmd_budget(args: argparse.Namespace) -> int:
    from agentkarma.providers.usage import CostGuard

    g = CostGuard(stage=args.stage, run_id=args.run_id or "adhoc")
    print(json.dumps(g.summary(), indent=2))
    return 0


def _cmd_smoke(args: argparse.Namespace) -> int:
    from datetime import datetime, timezone

    from agentkarma.smoke import run_network_smoke, run_smoke, write_metrics
    from agentkarma.utils import load_env

    env = load_env()
    base_url = args.base_url or env.get("QWEN_BASE_URL", "http://127.0.0.1:8000/v1")
    out = Path(args.out)
    run_id = "s01_smoke_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    res = run_smoke(out, base_url, args.model)
    net = run_network_smoke(out, base_url, args.model)
    write_metrics(out, res["metrics"], run_id)
    for m in res["metrics"]:
        print(f"{m['metric']:34s} {m['value']!s:>10} {m['unit']:9s} {m['condition']}")
    for r in net:
        print(f"network {r['task_id']}: status={r['status']} final={r['final_output']} usage={r['worker_usage']}")
    print(f"smoke run_id={run_id} -> {out}")
    return 0


def _cmd_prepare(args: argparse.Namespace) -> int:
    if args.benchmark == "repairbench":
        import subprocess

        from agentkarma.utils import repo_root

        script = repo_root() / "benchmark_private/repairbench/build.py"  # private generator, run out of process
        return subprocess.call([sys.executable, "-I", str(script)])
    if args.benchmark != "hotpotqa":
        print(f"prepare: benchmark {args.benchmark} not implemented yet", file=sys.stderr)
        return 2
    from agentkarma.benchmarks.hotpotqa.prepare import default_paths, prepare

    p = default_paths()
    m = prepare(p["src"], p["public"], p["private"], p["manifest"], (p["src"] / "HF_REVISION").read_text().strip())
    for k, v in m["splits"].items():
        print(f"{k:7s} n={v['n']:4d} by_type={v['by_type']} ids={v['ids_sha256'][:23]}")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    import asyncio

    from agentkarma.evaluation.client import EvaluatorClient
    from agentkarma.evaluation.runner import run_split
    from agentkarma.providers.base import GenerationSettings
    from agentkarma.providers.vllm import VLLMProvider
    from agentkarma.utils import load_env, repo_root

    if args.split == "locked":
        print("run: the locked split is only scored by `agentkarma evaluate` after freeze", file=sys.stderr)
        return 2
    env = load_env()
    prov = VLLMProvider(args.base_url or env.get("QWEN_BASE_URL", "http://127.0.0.1:8000/v1"), args.model)
    settings = GenerationSettings(temperature=float(env.get("WORKER_TEMPERATURE", 0.2)), top_p=0.8,
                                  max_output_tokens=int(env.get("WORKER_MAX_OUTPUT", 768)))
    if args.benchmark == "repairbench":
        from agentkarma.benchmarks.repairbench.adapter import RepairBenchInventory

        rb = RepairBenchInventory()
        variants = [args.variant] if args.variant else rb.variants()
        with EvaluatorClient() as ev:
            for vid in variants:
                ws = rb.workspace_for(vid) if args.method == "static" else repo_root() / "configs/networks/repairbench/single_agent"
                ids = rb.list_tasks(args.split, vid)[: args.limit] if args.limit else rb.list_tasks(args.split, vid)
                res = asyncio.run(run_split(bench=rb, split=args.split, workspace_dir=ws, provider=prov,
                                            settings=settings, method=args.method, experiment=args.experiment,
                                            seed=args.seed, concurrency=args.concurrency, evaluator=ev, task_ids=ids,
                                            network_label=f"inventory_{vid}"))
                o = res["official"]
                print(f"{vid}: run_id={res['run_id']} n={res['n']} non_ok={res['non_ok']} wall={res['wall_s']:.1f}s "
                      + " ".join(f"{k}={o[k]:.3f}" for k in rb.metric_keys))
        return 0
    if args.benchmark != "hotpotqa":
        print(f"run: benchmark {args.benchmark} not implemented yet", file=sys.stderr)
        return 2
    from agentkarma.benchmarks.hotpotqa.adapter import HotpotQA

    networks = {"static": "five_agent", "single": "single_agent"}
    net = args.network or networks[args.method]
    ws = repo_root() / "configs/networks" / args.benchmark / net
    bench = HotpotQA()
    ids = bench.list_tasks(args.split)[: args.limit] if args.limit else None
    with EvaluatorClient() as ev:
        res = asyncio.run(run_split(bench=bench, split=args.split, workspace_dir=ws, provider=prov, settings=settings,
                                    method=args.method, experiment=args.experiment, seed=args.seed,
                                    concurrency=args.concurrency, evaluator=ev, task_ids=ids))
    o = res["official"]
    print(f"run_id={res['run_id']} n={res['n']} non_ok={res['non_ok']} wall={res['wall_s']:.1f}s")
    print("  " + " ".join(f"{k}={o[k]:.4f}" for k in ("em", "f1", "sp_em", "sp_f1", "joint_em", "joint_f1")))
    print(f"  -> {res['out']}")
    return 0


def _cmd_diagnose(args: argparse.Namespace) -> int:
    import yaml

    from agentkarma.credit.critic import PROMPT_PATH, Critic
    from agentkarma.credit.diagnose import collect_inputs, diagnose, estimate_tokens
    from agentkarma.credit.ledger import Ledger
    from agentkarma.providers.base import GenerationSettings
    from agentkarma.providers.usage import CostGuard, load_pricing
    from agentkarma.utils import repo_root

    run_dir = repo_root() / "artifacts/runs" / args.run_id
    tids = args.task_ids.split(",") if args.task_ids else None
    inputs, ws, man = collect_inputs(run_dir, tids)
    if args.limit:
        inputs = inputs[: args.limit]
        tids = [c.task_id for c in inputs]
    cfg = yaml.safe_load((repo_root() / "configs/models/critic.yaml").read_text())[args.critic]
    sys_chars = len(PROMPT_PATH.read_text())
    est_in = sum(estimate_tokens(c, sys_chars) for c in inputs)
    price = load_pricing()[cfg["model_id"]]
    worst = (est_in * price.cache_write + len(inputs) * 2 * cfg["max_output_tokens"] * price.output) / 1e6
    print(f"diagnose: {len(inputs)} traces from {args.run_id}; critic={cfg['model_id']} effort={cfg['effort']}")
    print(f"  estimated input tokens {est_in:,} (mean {est_in // max(1, len(inputs)):,}/trace); "
          f"worst-case USD (incl. one retry each, max output) = ${worst:.2f}")
    if args.dry_run:
        return 0
    from agentkarma.providers.anthropic import AnthropicProvider

    guard = CostGuard(stage=args.stage, run_id=f"diagnose:{args.run_id}:{args.tag}")
    prov = AnthropicProvider(cfg["model_id"], guard, purpose=f"critic:{args.critic}")
    settings = GenerationSettings(max_output_tokens=cfg["max_output_tokens"], effort=cfg["effort"], temperature=None,
                                  timeout_s=cfg["timeout_s"])
    critic = Critic(prov, settings)
    ledger = Ledger(repo_root() / args.ledger) if args.ledger else None
    out = repo_root() / args.out
    res = diagnose(run_dir, critic, ledger, out, task_ids=tids, concurrency=args.concurrency)
    ok = sum(r["status"] == "ok" for r in res)
    nv = sum(len(r["votes"]) for r in res)
    nr = sum(len(r["rejected"]) for r in res)
    usd = sum(r["usd"] for r in res)
    print(f"  ok {ok}/{len(res)}; valid votes {nv}; rejected votes {nr}; spent ${usd:.4f} -> {out}")
    print(json.dumps(guard.summary()))
    return 0


def _cmd_ledger(args: argparse.Namespace) -> int:
    from agentkarma.credit.ledger import Ledger
    from agentkarma.programming.selection import priorities
    from agentkarma.runtime.registry import Workspace
    from agentkarma.utils import repo_root

    led = Ledger(repo_root() / args.ledger)
    ws = Workspace(repo_root() / args.workspace)
    rows = priorities(led, ws.spec, ws.component_versions(), args.family)
    print(f"{'component':34s} {'P':>7s} {'F':>5s} {'mu':>6s} {'sigma':>6s} {'src':16s} {'L':>4s} {'cost':>4s} "
          f"{'neg/n':>6s} {'karma':>6s}")
    for r in rows:
        print(f"{r['component_id']:34s} {r['priority']:7.4f} {r['F']:5.2f} {r['mu']:6.3f} {r['sigma']:6.3f} "
              f"{r['mu_source']:16s} {r['L']:4.2f} {r['cost']:4.2f} {r['n_negative']:>2d}/{r['n_tasks']:<3d} "
              f"{str(r['display_karma']):>6s}")
    print(json.dumps(led.coverage()))
    return 0


def _opt_plan(cfg: dict, method: str) -> dict:
    o = cfg["optimizer"]
    critic = method in ("agentkarma", "agentkarma_noprobe", "lowest_karma", "raw_history_ledger")
    worker = o["episodes"] * (o["batch_size"] + (2 * o["probe_tasks"] if method == "agentkarma" else 0) + 2 * o["accept_panel_size"])
    calls_c = o["episodes"] * (2 * o["max_critic_tasks"] if critic else 0)
    calls_p = o["episodes"] * 2
    usd = calls_c * cfg["cost_model_usd"]["critic_call"] + calls_p * cfg["cost_model_usd"]["programmer_call"]
    return {"max_worker_task_runs": worker, "max_critic_calls": calls_c, "max_programmer_calls": calls_p, "worst_case_usd": usd}


def _cmd_optimize(args: argparse.Namespace) -> int:
    import asyncio

    import yaml

    from agentkarma.credit.critic import Critic
    from agentkarma.credit.ledger import Ledger
    from agentkarma.programming.optimizer import AcceptRule, Optimizer, OptimizerConfig, prepare_live_dir
    from agentkarma.programming.programmer import Programmer
    from agentkarma.providers.base import GenerationSettings
    from agentkarma.providers.vllm import VLLMProvider
    from agentkarma.utils import load_env, repo_root

    cfg = yaml.safe_load((repo_root() / args.config).read_text())
    o = cfg["optimizer"]
    if args.episodes:
        o["episodes"] = args.episodes
    if args.batch_size:
        o["batch_size"] = args.batch_size
    plan = _opt_plan(cfg, args.method)
    if args.benchmark == "repairbench":
        from agentkarma.benchmarks.repairbench.adapter import RepairBenchInventory

        bench = RepairBenchInventory()
        src = bench.workspace_for(args.variant)
        stream = [("dev", t) for t in bench.list_tasks("dev", args.variant)]
        panel = [("accept", t) for t in bench.list_tasks("accept", args.variant)]
        label = f"inventory_{args.variant}"
    elif args.benchmark == "arb2":
        from agentkarma.benchmarks.repairbench.v2 import RepairBenchV2

        bench = RepairBenchV2(args.domain)
        src = bench.workspace_for(args.variant)
        stream = [("dev", t) for t in bench.list_tasks("dev", args.variant)]
        panel = [("accept", t) for t in bench.list_tasks("accept", args.variant)]
        label = f"arb2_{args.domain}_{args.variant}"
    else:
        from agentkarma.benchmarks.hotpotqa.adapter import HotpotQA

        bench = HotpotQA()
        src = repo_root() / "configs/networks/hotpotqa/five_agent"
        stream = [("opt", t) for t in bench.list_tasks("opt")]
        panel = [("accept", t) for t in bench.list_tasks("accept")]
        label = "hotpotqa_five_agent"
    run_id = f"opt__{args.method}__{label}__s{args.seed}__{args.tag}"
    print(f"optimize {run_id}: episodes={o['episodes']} batch={o['batch_size']} stream={len(stream)} panel={len(panel)}")
    print(f"  plan (upper bounds): {plan}")
    if args.dry_run:
        return 0
    env = load_env()
    out = repo_root() / "artifacts/optimization" / run_id
    if out.exists():
        print(f"refusing to overwrite existing optimization run {out}", file=sys.stderr)
        return 2
    out.mkdir(parents=True)
    (out / "config.json").write_text(json.dumps({"args": vars(args) | {"func": None}, "config": cfg, "plan": plan}, indent=1, default=str))
    live = prepare_live_dir(src, out)
    from agentkarma.providers.anthropic import AnthropicProvider
    from agentkarma.providers.usage import CostGuard

    guard = CostGuard(stage=args.stage, run_id=run_id)
    mc = yaml.safe_load((repo_root() / "configs/models/critic.yaml").read_text())
    critic = None
    from agentkarma.programming.optimizer import CRITIC_METHODS

    for role, mid in (cfg.get("models") or {}).items():  # experiment-level model override (e.g. main.yaml critic)
        mc[role]["model_id"] = mid
    if args.method in CRITIC_METHODS:
        c = mc["critic"]
        critic = Critic(AnthropicProvider(c["model_id"], guard, purpose="critic"),
                        GenerationSettings(max_output_tokens=c["max_output_tokens"], effort=c["effort"], temperature=None,
                                           timeout_s=c["timeout_s"]))
    p = mc["programmer"]
    prog = Programmer(AnthropicProvider(p["model_id"], guard, purpose="programmer"),
                      GenerationSettings(max_output_tokens=p["max_output_tokens"], effort=p["effort"], temperature=None,
                                         timeout_s=p["timeout_s"]))
    worker = VLLMProvider(args.base_url or env.get("QWEN_BASE_URL", "http://127.0.0.1:8000/v1"), "qwen3-8b")
    ocfg = OptimizerConfig(method=args.method, episodes=o["episodes"], batch_size=o["batch_size"],
                           max_critic_tasks=o["max_critic_tasks"], probe_tasks=o["probe_tasks"],
                           accept_panel_size=o["accept_panel_size"], seed=args.seed, concurrency=o["concurrency"],
                           raw_history_chars=o["raw_history_chars"], accept=AcceptRule(**cfg["accept_rule"]),
                           family=bench.name)
    opt = Optimizer(ocfg, bench, live, worker, GenerationSettings(temperature=0.2, top_p=0.8, max_output_tokens=768, timeout_s=300),
                    stream, panel, Ledger(out / "ledger.sqlite"), out, critic, prog)
    summary = asyncio.run(opt.run())
    print(json.dumps(summary, indent=1, default=str))
    print(json.dumps(guard.summary()))
    return 0


def _cmd_matrix(args: argparse.Namespace) -> int:
    import yaml

    from agentkarma.utils import repo_root

    cfg = yaml.safe_load((repo_root() / args.config).read_text())
    rows = []
    from agentkarma.benchmarks.repairbench.adapter import RepairBenchInventory

    n_var = len(RepairBenchInventory().variants()) - 1  # faulty variants (healthy is a control)
    for m in cfg["methods"]:
        p = _opt_plan(cfg, m)
        for bench, n in (("repairbench", n_var), ("hotpotqa", 1)):
            k = n * len(cfg["seeds"])
            rows.append({"method": m, "benchmark": bench, "runs": k, "worker_task_runs": p["max_worker_task_runs"] * k,
                         "claude_calls": (p["max_critic_calls"] + p["max_programmer_calls"]) * k,
                         "worst_case_usd": round(p["worst_case_usd"] * k, 2)})
    tot = {k: sum(r[k] for r in rows) for k in ("runs", "worker_task_runs", "claude_calls", "worst_case_usd")}
    print(f"{'method':14s} {'benchmark':12s} {'runs':>5s} {'worker runs':>12s} {'claude calls':>12s} {'worst USD':>10s}")
    for r in rows:
        print(f"{r['method']:14s} {r['benchmark']:12s} {r['runs']:5d} {r['worker_task_runs']:12d} {r['claude_calls']:12d} {r['worst_case_usd']:10.2f}")
    print(f"{'TOTAL':27s} {tot['runs']:5d} {tot['worker_task_runs']:12d} {tot['claude_calls']:12d} {tot['worst_case_usd']:10.2f}")
    return 0


def _cmd_freeze(args: argparse.Namespace) -> int:
    from agentkarma.evaluation.deploy import freeze
    from agentkarma.utils import repo_root

    d = repo_root() / "artifacts/optimization" / args.opt_run
    man = freeze(d / "live_ws", label=args.label or args.opt_run, source={"optimization_run": args.opt_run})
    print(json.dumps({k: man[k] for k in ("checkpoint_id", "network_version", "label", "frozen_utc")}, indent=1))
    return 0


def _cmd_evaluate(args: argparse.Namespace) -> int:
    import asyncio

    from agentkarma.evaluation.deploy import evaluate_checkpoint
    from agentkarma.providers.base import GenerationSettings
    from agentkarma.providers.vllm import VLLMProvider
    from agentkarma.utils import load_env

    if not args.no_critic:
        print("evaluate: frozen deployment requires --no-critic (Claude is never used at deployment)", file=sys.stderr)
        return 2
    env = load_env()
    if args.benchmark == "repairbench":
        from agentkarma.benchmarks.repairbench.adapter import RepairBenchInventory

        bench = RepairBenchInventory()
        ids = bench.list_tasks(args.split, args.variant)
    elif args.benchmark == "arb2":
        from agentkarma.benchmarks.repairbench.v2 import RepairBenchV2

        bench = RepairBenchV2(args.domain)
        ids = bench.list_tasks(args.split, args.variant)
    else:
        from agentkarma.benchmarks.hotpotqa.adapter import HotpotQA

        bench = HotpotQA()
        ids = None
    prov = VLLMProvider(args.base_url or env.get("QWEN_BASE_URL", "http://127.0.0.1:8000/v1"), "qwen3-8b")
    res = asyncio.run(evaluate_checkpoint(args.checkpoint, bench, args.split, prov,
                                          GenerationSettings(temperature=0.2, top_p=0.8, max_output_tokens=768, timeout_s=300),
                                          seed=args.seed, concurrency=args.concurrency, experiment=args.experiment,
                                          method=args.method, task_ids=ids))
    print(json.dumps({k: res[k] for k in ("run_id", "official", "n", "non_ok")}, indent=1))
    return 0


def _not_yet(step: str):
    def f(args: argparse.Namespace) -> int:
        print(f"agentkarma {args.command}: NOT IMPLEMENTED yet (planned in step {step})", file=sys.stderr)
        return 2

    return f


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="agentkarma")
    sub = p.add_subparsers(dest="command", required=True)

    d = sub.add_parser("doctor", help="inspect hardware/software/budget controls and write a manifest")
    d.add_argument("--out", default="experiments/steps/00_environment/manifest.json")
    d.set_defaults(func=_cmd_doctor)

    b = sub.add_parser("budget", help="show Claude spend vs caps from the cost ledger")
    b.add_argument("--stage", default="s00_07_smoke")
    b.add_argument("--run-id", default=None)
    b.set_defaults(func=_cmd_budget)

    sm = sub.add_parser("smoke", help="live worker smoke test (vLLM): latency, throughput, JSON validity")
    sm.add_argument("--provider", default="vllm", choices=["vllm"])
    sm.add_argument("--model", default="qwen3-8b")
    sm.add_argument("--base-url", default=None)
    sm.add_argument("--out", default="experiments/steps/01_runtime/smoke")
    sm.set_defaults(func=_cmd_smoke)

    pr = sub.add_parser("prepare", help="build public tasks, private gold and hashed split manifest")
    pr.add_argument("--benchmark", required=True)
    pr.add_argument("--config", default=None)
    pr.set_defaults(func=_cmd_prepare)

    ru = sub.add_parser("run", help="run a (non-optimized) network on a non-locked split")
    ru.add_argument("--method", required=True, choices=["static", "single"])
    ru.add_argument("--benchmark", required=True)
    ru.add_argument("--split", required=True)
    ru.add_argument("--seed", type=int, default=11)
    ru.add_argument("--network", default=None)
    ru.add_argument("--experiment", default="E0")
    ru.add_argument("--concurrency", type=int, default=8)
    ru.add_argument("--limit", type=int, default=None)
    ru.add_argument("--variant", default=None, help="repairbench: run one opaque variant id (default: all)")
    ru.add_argument("--model", default="qwen3-8b")
    ru.add_argument("--base-url", default=None)
    ru.add_argument("--config", default=None)
    ru.set_defaults(func=_cmd_run)

    dg = sub.add_parser("diagnose", help="run the offline critic over a saved dev run and record ledger evidence")
    dg.add_argument("--run-id", required=True)
    dg.add_argument("--task-ids", default=None)
    dg.add_argument("--limit", type=int, default=None)
    dg.add_argument("--critic", default="critic", choices=["critic", "second_critic"])
    dg.add_argument("--stage", default="s00_07_smoke")
    dg.add_argument("--ledger", default=None, help="ledger sqlite path relative to repo (omit: no ledger writes)")
    dg.add_argument("--out", default="artifacts/critic/critic_results.jsonl")
    dg.add_argument("--tag", default="adhoc")
    dg.add_argument("--concurrency", type=int, default=4)
    dg.add_argument("--dry-run", action="store_true")
    dg.set_defaults(func=_cmd_diagnose)

    lg = sub.add_parser("ledger", help="show the ledger sorted by repair priority")
    lg.add_argument("--ledger", required=True)
    lg.add_argument("--workspace", required=True)
    lg.add_argument("--family", required=True)
    lg.set_defaults(func=_cmd_ledger)

    op = sub.add_parser("optimize", help="run the budgeted repair loop (live Claude only with ALLOW_REAL_CLAUDE + OPT_MAX_USD)")
    op.add_argument("--method", required=True, choices=["agentkarma", "lowest_karma", "random", "trace_only", "raw_history",
                                                          "raw_history_ledger", "agentkarma_noprobe"])
    op.add_argument("--benchmark", required=True, choices=["repairbench", "hotpotqa", "arb2"])
    op.add_argument("--domain", default=None, help="arb2 domain: inventory | scheduling | records")
    op.add_argument("--variant", default=None)
    op.add_argument("--config", default="configs/experiments/pilot.yaml")
    op.add_argument("--seed", type=int, default=11)
    op.add_argument("--episodes", type=int, default=None)
    op.add_argument("--batch-size", type=int, default=None)
    op.add_argument("--stage", default="s00_07_smoke")
    op.add_argument("--tag", default="run")
    op.add_argument("--base-url", default=None)
    op.add_argument("--dry-run", action="store_true")
    op.set_defaults(func=_cmd_optimize)

    mx = sub.add_parser("matrix", help="print the dry-run experiment matrix with worst-case costs")
    mx.add_argument("--config", required=True)
    mx.add_argument("--dry-run", action="store_true")
    mx.set_defaults(func=_cmd_matrix)

    fr = sub.add_parser("freeze", help="freeze the final workspace of an optimization run as a checkpoint")
    fr.add_argument("--opt-run", required=True)
    fr.add_argument("--label", default=None)
    fr.set_defaults(func=_cmd_freeze)

    evp = sub.add_parser("evaluate", help="evaluate a frozen checkpoint without any critic (deployment)")
    evp.add_argument("--checkpoint", required=True)
    evp.add_argument("--benchmark", required=True, choices=["repairbench", "hotpotqa", "arb2"])
    evp.add_argument("--domain", default=None, help="arb2 domain: inventory | scheduling | records")
    evp.add_argument("--variant", default=None)
    evp.add_argument("--split", required=True)
    evp.add_argument("--no-critic", action="store_true")
    evp.add_argument("--seed", type=int, default=11)
    evp.add_argument("--concurrency", type=int, default=8)
    evp.add_argument("--experiment", default="E0")
    evp.add_argument("--method", default="frozen")
    evp.add_argument("--base-url", default=None)
    evp.set_defaults(func=_cmd_evaluate)

    for name, step in (("report", "15"),):
        s = sub.add_parser(name)
        s.add_argument("rest", nargs=argparse.REMAINDER)
        s.set_defaults(func=_not_yet(step))
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
