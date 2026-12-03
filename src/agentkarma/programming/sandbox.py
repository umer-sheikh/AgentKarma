"""Namespace sandbox for model-written harness code (decision D006).

`SandboxedHarness` copies a workspace into a fresh directory and serves its harness functions from a
subprocess started under `unshare -rnm` (user + network + mount namespaces):
  - no network (fresh empty net namespace);
  - tmpfs mounted over private paths (repo root, the home Downloads tree, ~/.ssh, ~/.claude,
    ~/.config, ~/.cache, the /l user dir), so labels, secrets, other projects and models are invisible;
  - empty environment (no credentials), HOME set to the sandbox dir;
  - rlimits: address space, CPU seconds, open files; per-call wall-clock timeout on the client side.
It speaks the same call(fn, *args) interface as InProcessHarness. Static guards (guard.py) are
defense in depth; this process boundary is the isolation.
"""

from __future__ import annotations

import json
import os
import resource
import select
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from agentkarma.runtime.registry import HarnessExecutor, Workspace
from agentkarma.utils import repo_root

SANDBOX_ROOT = Path(tempfile.gettempdir()) / f"ak_sandbox_{os.getuid()}"


def hidden_paths() -> list[str]:
    home = Path.home()
    cands = [repo_root(), home / "Downloads", home / ".ssh", home / ".claude", home / ".config", home / ".cache",
             home / ".netrc", Path("/l/users") / os.environ.get("USER", "")]
    paths = sorted({str(p.resolve()) for p in cands if p.exists() and p.is_dir()})
    # drop paths already hidden by a hidden parent (mounting over the parent removes the child mount point)
    return [p for p in paths if not any(p != q and p.startswith(q.rstrip("/") + "/") for q in paths)]


def _limits(mem_bytes: int, cpu_s: int):
    def f():
        resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
        resource.setrlimit(resource.RLIMIT_FSIZE, (10_000_000, 10_000_000))
    return f


class SandboxError(RuntimeError):
    pass


class SandboxedHarness(HarnessExecutor):
    def __init__(self, ws: Workspace, *, call_timeout_s: float = 10.0, mem_mb: int = 1024, cpu_s: int = 120):
        SANDBOX_ROOT.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(prefix="ws_", dir=SANDBOX_ROOT))
        self.ws_dir = self.dir / "ws"
        shutil.copytree(ws.root, self.ws_dir, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(Path(__file__).with_name("harness_server.py"), self.dir / "harness_server.py")
        mounts = " && ".join(f"mount -t tmpfs -o size=1m none {shlex.quote(p)}" for p in hidden_paths())
        inner = f"{mounts} && exec {shlex.quote(os.path.realpath(sys.executable))} -I -B {shlex.quote(str(self.dir / 'harness_server.py'))} " \
                f"{shlex.quote(str(self.ws_dir))}"
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.dir), "PYTHONNOUSERSITE": "1", "LANG": "C.UTF-8"}
        self.timeout = call_timeout_s
        self.proc = subprocess.Popen(["unshare", "-rnm", "sh", "-c", inner], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, env=env, cwd=str(self.dir),
                                     preexec_fn=_limits(mem_mb * 1024 * 1024, cpu_s), bufsize=1)
        first = self._read()
        if not first.get("ok"):
            self.close()
            raise SandboxError(f"sandbox failed to load harness: {first.get('error')}")

    def _read(self) -> dict:
        assert self.proc.stdout
        r, _, _ = select.select([self.proc.stdout], [], [], self.timeout)
        if not r:
            self.close()
            raise SandboxError(f"sandbox call timed out after {self.timeout}s")
        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read()[-500:] if self.proc.stderr else ""
            raise SandboxError(f"sandbox process exited: {err}")
        return json.loads(line)

    def has(self, fn: str) -> bool:
        return bool(self._call("__has__", [fn]))

    def _call(self, fn: str, args: list) -> Any:
        if self.proc.poll() is not None:
            raise SandboxError("sandbox process is not running")
        assert self.proc.stdin
        self.proc.stdin.write(json.dumps({"fn": fn, "args": args}) + "\n")
        self.proc.stdin.flush()
        resp = self._read()
        if not resp.get("ok"):
            raise RuntimeError(resp.get("error"))
        return resp["result"]

    def call(self, fn: str, *args: Any) -> Any:
        return self._call(fn, json.loads(json.dumps(list(args))))

    def close(self) -> None:
        if getattr(self, "proc", None) and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=5)
        shutil.rmtree(getattr(self, "dir", ""), ignore_errors=True)

    def __del__(self) -> None:  # pragma: no cover - best effort cleanup
        try:
            self.close()
        except Exception:  # noqa: BLE001
            pass
