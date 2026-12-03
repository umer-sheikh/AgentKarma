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

    for name, step in (("prepare", "03"), ("run", "03"), ("diagnose", "05"),
                       ("optimize", "07"), ("freeze", "07"), ("matrix", "07"), ("evaluate", "07"),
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
