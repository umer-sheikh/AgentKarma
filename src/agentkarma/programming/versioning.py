"""Atomic patch application, content-addressed versions and rollback."""

from __future__ import annotations

import ast
import hashlib
import json
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from agentkarma.programming.guard import (
    GuardViolation,
    check_harness_source,
    check_network,
    check_path,
    check_text,
)
from agentkarma.programming.patch_schema import (
    AddFile,
    AddFunction,
    PatchManifest,
    ReplaceFunction,
    ReplaceText,
    SetAgentField,
    SetEdgeField,
)
from agentkarma.runtime.registry import Workspace
from agentkarma.utils import repo_root


class PatchError(ValueError):
    pass


def file_sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _replace_function(src: str, name: str, new_src: str) -> str:
    tree = ast.parse(src)
    new_tree = ast.parse(new_src)
    if len(new_tree.body) != 1 or not isinstance(new_tree.body[0], ast.FunctionDef) or new_tree.body[0].name != name:
        raise PatchError(f"replacement for {name} must be exactly one function named {name}")
    node = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name), None)
    if node is None:
        raise PatchError(f"function {name} not found")
    lines = src.splitlines(keepends=True)
    start = (node.decorator_list[0].lineno if node.decorator_list else node.lineno) - 1
    return "".join(lines[:start]) + new_src.rstrip("\n") + "\n" + "".join(lines[node.end_lineno:])


@dataclass
class Candidate:
    patch: PatchManifest
    parent: Workspace
    dir: Path
    workspace: Workspace
    changed_components: list[str]
    files_changed: list[str]
    tmp: Path = field(repr=False, default=None)  # type: ignore[assignment]

    def cleanup(self) -> None:
        if self.tmp:
            shutil.rmtree(self.tmp, ignore_errors=True)


def apply_patch(parent: Workspace, patch: PatchManifest) -> Candidate:
    """Copy the parent workspace, apply all ops atomically, run static guards, validate the network.
    Raises PatchError / GuardViolation without touching the parent."""
    if patch.parent_version != parent.network_version():
        raise PatchError("patch parent_version does not match the current network version")
    for rel, h in patch.expected_old_hashes.items():
        check_path(rel)
        p = parent.root / rel
        if not p.exists() or file_sha(p) != h:
            raise PatchError(f"expected parent hash mismatch for {rel}")
    tmp = Path(tempfile.mkdtemp(prefix="ak_cand_"))
    d = tmp / "ws"
    shutil.copytree(parent.root, d, ignore=shutil.ignore_patterns("__pycache__"))
    touched: set[str] = set()
    try:
        net = yaml.safe_load((d / "network.yaml").read_text())
        net_changed = False
        for op in patch.ops:
            if isinstance(op, ReplaceText):
                check_path(op.file)
                p = d / op.file
                text = p.read_text()
                if text.count(op.old) != 1:
                    raise PatchError(f"replace_text: 'old' must occur exactly once in {op.file}")
                p.write_text(text.replace(op.old, op.new))
                touched.add(op.file)
            elif isinstance(op, ReplaceFunction):
                p = d / "harness.py"
                p.write_text(_replace_function(p.read_text(), op.function, op.source))
                touched.add("harness.py")
            elif isinstance(op, AddFunction):
                p = d / "harness.py"
                t = ast.parse(op.source)
                if len(t.body) != 1 or not isinstance(t.body[0], ast.FunctionDef):
                    raise PatchError("add_function must contain exactly one function")
                existing = {n.name for n in ast.parse(p.read_text()).body if isinstance(n, ast.FunctionDef)}
                if t.body[0].name in existing:
                    raise PatchError(f"add_function would shadow {t.body[0].name}")
                p.write_text(p.read_text().rstrip("\n") + "\n\n\n" + op.source.rstrip("\n") + "\n")
                touched.add("harness.py")
            elif isinstance(op, SetAgentField):
                ag = next((a for a in net["agents"] if a["id"] == op.agent), None)
                if ag is None:
                    raise PatchError(f"unknown agent {op.agent}")
                ag[op.field] = op.value
                net_changed = True
            elif isinstance(op, SetEdgeField):
                s, r = op.edge.split("->")
                ed = next((e for e in net["edges"] if e["sender"] == s and e["recipient"] == r), None)
                if ed is None:
                    raise PatchError(f"unknown edge {op.edge}")
                ed[op.field] = op.value
                net_changed = True
            elif isinstance(op, AddFile):
                check_path(op.file)
                if not op.file.startswith("skills/"):
                    raise PatchError("add_file may only create skills/*.md")
                (d / op.file).parent.mkdir(parents=True, exist_ok=True)
                (d / op.file).write_text(op.content)
                touched.add(op.file)
        if net_changed:
            (d / "network.yaml").write_text(yaml.safe_dump(net, sort_keys=False))
            touched.add("network.yaml")
        # guards on the resulting files
        check_harness_source((d / "harness.py").read_text())
        check_network((parent.root / "network.yaml").read_text(), (d / "network.yaml").read_text())
        for rel in touched:
            check_path(rel)
            if rel.endswith(".md") or rel == "harness.py":
                check_text(rel, (d / rel).read_text())
        ws = Workspace(d)
        for a in ws.spec.agents:
            for sk in a.skills:
                check_path(sk)
                ws.prompt(sk)
    except (PatchError, GuardViolation, ValueError, KeyError, SyntaxError) as e:
        shutil.rmtree(tmp, ignore_errors=True)
        if isinstance(e, (PatchError, GuardViolation)):
            raise
        raise PatchError(f"{type(e).__name__}: {e}") from None
    pv, cv = parent.component_versions(), ws.component_versions()
    changed = sorted(k for k in set(pv) | set(cv) if pv.get(k) != cv.get(k))
    return Candidate(patch=patch, parent=parent, dir=d, workspace=ws, changed_components=changed,
                     files_changed=sorted(touched), tmp=tmp)


class VersionStore:
    """Content-addressed archive of network versions: artifacts/versions/<hash>/{ws/, version.json}.
    Accepted and rejected candidates are both archived (rejections are never erased)."""

    def __init__(self, root: Path | None = None):
        self.root = root or repo_root() / "artifacts/versions"
        self.root.mkdir(parents=True, exist_ok=True)

    def archive(self, cand: Candidate, status: str, info: dict) -> Path:
        h = cand.workspace.network_version().split(":")[1][:16]
        d = self.root / f"{h}"
        if not d.exists():
            shutil.copytree(cand.dir, d / "ws", ignore=shutil.ignore_patterns("__pycache__"))
        rec = {"network_version": cand.workspace.network_version(), "parent_version": cand.patch.parent_version,
               "patch": json.loads(cand.patch.model_dump_json()), "status": status, "changed_components": cand.changed_components,
               "files_changed": cand.files_changed, **info}
        with open(d / "history.jsonl", "a") as f:
            f.write(json.dumps(rec) + "\n")
        return d

    def commit(self, cand: Candidate, live_dir: Path, info: dict) -> Path:
        """Accept: archive and atomically replace the live workspace with the candidate (parent kept in archive)."""
        self.archive_parent(cand.parent)
        d = self.archive(cand, "accepted", info)
        staging = live_dir.with_name(live_dir.name + ".staging")
        shutil.rmtree(staging, ignore_errors=True)
        shutil.copytree(cand.dir, staging, ignore=shutil.ignore_patterns("__pycache__"))
        backup = live_dir.with_name(live_dir.name + ".prev")
        shutil.rmtree(backup, ignore_errors=True)
        live_dir.rename(backup)
        staging.rename(live_dir)
        shutil.rmtree(backup, ignore_errors=True)
        return d

    def archive_parent(self, ws: Workspace) -> Path:
        h = ws.network_version().split(":")[1][:16]
        d = self.root / h
        if not d.exists():
            shutil.copytree(ws.root, d / "ws", ignore=shutil.ignore_patterns("__pycache__"))
        return d

    def rollback(self, live_dir: Path, version: str) -> None:
        """Restore the exact archived workspace for `version` into live_dir (audit logs untouched)."""
        d = self.root / version.split(":")[1][:16] / "ws"
        if not d.exists():
            raise PatchError(f"version {version} not archived")
        staging = live_dir.with_name(live_dir.name + ".staging")
        shutil.rmtree(staging, ignore_errors=True)
        shutil.copytree(d, staging)
        shutil.rmtree(live_dir)
        staging.rename(live_dir)
