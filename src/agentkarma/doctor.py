"""Environment inspection for reproducibility manifests (`agentkarma doctor`).

Never prints or stores secret values: only presence flags for credentials.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from agentkarma.utils import repo_root

SECRET_ENV = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "HF_TOKEN")


def _run(cmd: list[str], timeout: int = 30) -> dict:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return {"cmd": " ".join(cmd), "rc": p.returncode, "stdout": p.stdout.strip(), "stderr": p.stderr.strip()[-500:]}
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"cmd": " ".join(cmd), "rc": None, "error": f"{type(e).__name__}: {e}"}


def gpu_info() -> dict:
    q = _run([
        "nvidia-smi",
        "--query-gpu=index,name,memory.total,memory.used,driver_version,compute_cap",
        "--format=csv,noheader,nounits",
    ])
    gpus = []
    if q.get("rc") == 0:
        for line in q["stdout"].splitlines():
            idx, name, tot, used, drv, cc = [x.strip() for x in line.split(",")]
            gpus.append({"index": int(idx), "name": name, "memory_total_mib": int(tot),
                         "memory_used_mib": int(used), "driver": drv, "compute_capability": cc})
    procs = _run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader"])
    return {
        "gpus": gpus,
        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
        "running_compute_apps": procs.get("stdout", ""),
        "slurm": {k: os.environ.get(k) for k in ("SLURM_JOB_ID", "SLURM_JOB_NODELIST", "SLURM_GPUS_ON_NODE",
                                                 "SLURM_CPUS_ON_NODE", "SLURM_MEM_PER_NODE")},
    }


def host_info() -> dict:
    mem_kb = 0
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                mem_kb = int(line.split()[1])
    except OSError:
        pass
    os_release = {}
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                os_release[k] = v.strip('"')
    except OSError:
        pass
    disks = {}
    for p in (str(repo_root()), "/l/users/" + os.environ.get("USER", ""), "/tmp"):
        try:
            du = shutil.disk_usage(p)
            disks[p] = {"total_gb": round(du.total / 1e9, 1), "free_gb": round(du.free / 1e9, 1)}
        except OSError:
            disks[p] = None
    lfs = _run(["lfs", "quota", "-u", os.environ.get("USER", ""), "/l"])
    return {
        "hostname": socket.gethostname(),
        "os": os_release.get("PRETTY_NAME", platform.platform()),
        "kernel": platform.release(),
        "cpu_count_os": os.cpu_count(),
        "cpu_affinity": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
        "mem_total_gb": round(mem_kb / 1e6, 1),
        "disks": disks,
        "l_quota_raw": lfs.get("stdout", lfs.get("error")),
    }


def python_info() -> dict:
    pkgs = {}
    for name in ("torch", "vllm", "transformers", "anthropic", "openai", "pydantic", "networkx", "numpy",
                 "scipy", "pandas", "pyarrow", "matplotlib", "datasets", "huggingface_hub", "pytest", "ruff"):
        try:
            m = importlib.import_module(name)
            pkgs[name] = getattr(m, "__version__", "unknown")
        except Exception as e:  # noqa: BLE001 - doctor must never crash on a broken optional dep
            pkgs[name] = f"unavailable ({type(e).__name__})"
    cuda = {}
    try:
        import torch

        cuda = {"torch_cuda": torch.version.cuda, "cuda_available": torch.cuda.is_available(),
                "device_count": torch.cuda.device_count()}
    except Exception as e:  # noqa: BLE001
        cuda = {"error": type(e).__name__}
    return {"executable": sys.executable, "version": sys.version.split()[0], "packages": pkgs, "cuda": cuda}


def sandbox_info() -> dict:
    """Check the patch-sandbox primitive: user+net+mount namespaces via `unshare -rnm`."""
    probe = (
        "import socket\n"
        "s=socket.socket(); s.settimeout(2)\n"
        "try:\n s.connect(('1.1.1.1',80)); print('NET_OPEN')\n"
        "except OSError: print('NET_BLOCKED')\n"
    )
    r = _run(["unshare", "-rnm", sys.executable, "-I", "-c", probe], timeout=20)
    podman = _run(["podman", "info", "--format", "{{.Host.OCIRuntime.Name}}"], timeout=20)
    return {
        "unshare_rnm": r.get("stdout", r.get("error")),
        "network_blocked": r.get("stdout") == "NET_BLOCKED",
        "podman_usable": podman.get("rc") == 0,
        "podman_error": (podman.get("stderr") or podman.get("error") or "")[-200:],
    }


def git_info() -> dict:
    root = repo_root()
    head = _run(["git", "-C", str(root), "rev-parse", "HEAD"])
    diff = _run(["git", "-C", str(root), "diff", "HEAD"])
    status = _run(["git", "-C", str(root), "status", "--porcelain"])
    return {
        "commit": head.get("stdout") if head.get("rc") == 0 else None,
        "dirty": bool(status.get("stdout")),
        "dirty_diff_sha256": hashlib.sha256(diff.get("stdout", "").encode()).hexdigest()
        if head.get("rc") == 0 else None,
    }


def lock_hash() -> str | None:
    p = repo_root() / "requirements.lock"
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def credentials_presence() -> dict:
    from agentkarma.utils import load_env

    env = load_env()
    return {k: ("present" if env.get(k) else "absent") for k in SECRET_ENV}


def run_doctor() -> dict:
    from agentkarma.utils import load_env

    env = load_env()
    return {
        "kind": "doctor",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "host": host_info(),
        "gpu": gpu_info(),
        "python": python_info(),
        "sandbox": sandbox_info(),
        "git": git_info(),
        "requirements_lock_sha256": lock_hash(),
        "credentials": credentials_presence(),
        "budget_controls": {
            "ALLOW_REAL_CLAUDE": env.get("ALLOW_REAL_CLAUDE", "0"),
            "OPT_MAX_USD": env.get("OPT_MAX_USD", "0"),
            "global_cap_usd_config": _global_cap(),
        },
        "worker_config": {k: env.get(k) for k in ("QWEN_MODEL", "QWEN_REVISION", "QWEN_BASE_URL",
                                                  "WORKER_MAX_CONTEXT", "WORKER_MAX_OUTPUT",
                                                  "WORKER_TEMPERATURE")},
    }


def _global_cap() -> float | None:
    try:
        from agentkarma.providers.usage import load_budget_config

        return load_budget_config().global_cap_usd
    except Exception:  # noqa: BLE001
        return None


def write_manifest(out: Path) -> dict:
    data = run_doctor()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2, sort_keys=True))
    return data
