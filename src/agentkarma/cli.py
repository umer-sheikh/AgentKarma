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

    for name, step in (("optimize", "07"), ("freeze", "07"), ("matrix", "07"), ("evaluate", "07"),
                       ("report", "15")):
        s = sub.add_parser(name)
        s.add_argument("rest", nargs=argparse.REMAINDER)
        s.set_defaults(func=_not_yet(step))
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
