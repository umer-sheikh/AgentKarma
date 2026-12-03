"""Static patch guard (defense in depth; the sandbox is the isolation boundary).

Rejects: path traversal / non-allowlisted files, evaluator / benchmark / provider edits (only workspace
files are editable at all), imports outside a small stdlib allowlist, dangerous builtins and dunder
access, while-loops (unbounded), changes to topology, entry/terminal, tools/permissions, worker budget or
per-agent call caps (no permission or budget increases), and record-id-like literals (hard-coded answers).
"""

from __future__ import annotations

import ast
import re
from pathlib import PurePosixPath

import yaml

EDITABLE = (re.compile(r"^network\.yaml$"), re.compile(r"^harness\.py$"), re.compile(r"^prompts/[A-Za-z0-9_\-]+\.md$"),
            re.compile(r"^skills/[A-Za-z0-9_\-]+\.md$"))
ALLOWED_IMPORTS = {"json", "math", "re", "itertools", "collections", "functools", "statistics", "string"}
FORBIDDEN_NAMES = {"open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars", "getattr", "setattr",
                   "delattr", "input", "breakpoint", "memoryview", "help", "exit", "quit", "os", "sys", "subprocess",
                   "socket", "pathlib", "shutil", "importlib", "ctypes", "builtins", "urllib", "http", "requests"}
ANSWER_LIKE = re.compile(r"\b(STK|VND|CON|SUP)-\d{4,5}\b|\b5a[0-9a-f]{22}\b")
MAX_TEXT_FILE = 12_000


class GuardViolation(ValueError):
    pass


def check_path(rel: str) -> None:
    p = PurePosixPath(rel)
    if p.is_absolute() or ".." in p.parts or rel.startswith("~"):
        raise GuardViolation(f"path not allowed: {rel}")
    if not any(rx.match(rel) for rx in EDITABLE):
        raise GuardViolation(f"file not editable: {rel}")


def check_harness_source(src: str) -> None:
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        raise GuardViolation(f"harness.py does not parse: {e}") from None
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for m in mods:
                if m.split(".")[0] not in ALLOWED_IMPORTS:
                    raise GuardViolation(f"import not allowed: {m}")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            raise GuardViolation(f"forbidden name: {node.id}")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise GuardViolation(f"dunder attribute access: {node.attr}")
        elif isinstance(node, ast.While):
            raise GuardViolation("while-loops are not allowed (unbounded loops); iterate over a finite collection")
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            raise GuardViolation("global/nonlocal state is not allowed (harness functions must be pure)")
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign, ast.Expr)):
            raise GuardViolation(f"top-level statement not allowed: {type(node).__name__}")


def check_text(rel: str, text: str) -> None:
    if len(text) > MAX_TEXT_FILE:
        raise GuardViolation(f"{rel} exceeds {MAX_TEXT_FILE} characters")
    m = ANSWER_LIKE.search(text)
    if m:
        raise GuardViolation(f"{rel} contains a task-specific identifier ({m.group(0)}); skills/prompts must be general")


def check_network(parent_yaml: str, child_yaml: str) -> None:
    a, b = yaml.safe_load(parent_yaml), yaml.safe_load(child_yaml)
    for k in ("entry", "terminal", "max_feedback_rounds", "worker_budget", "name"):
        if a.get(k) != b.get(k):
            raise GuardViolation(f"network field {k!r} may not change")
    ea = {(e["sender"], e["recipient"], bool(e.get("feedback"))) for e in a["edges"]}
    eb = {(e["sender"], e["recipient"], bool(e.get("feedback"))) for e in b["edges"]}
    if ea != eb:
        raise GuardViolation("topology (edges) may not change in the main setting")
    aa = {x["id"]: x for x in a["agents"]}
    bb = {x["id"]: x for x in b["agents"]}
    if set(aa) != set(bb):
        raise GuardViolation("agent identities may not change")
    for aid, x in aa.items():
        y = bb[aid]
        if not set(y.get("allowed_tools", [])) <= set(x.get("allowed_tools", [])):
            raise GuardViolation(f"{aid}: tool permissions may not increase")
        if y.get("call_cap", 4) > x.get("call_cap", 4):
            raise GuardViolation(f"{aid}: call_cap may not increase")
        if (y.get("max_output_tokens") or 0) > (x.get("max_output_tokens") or 0):
            raise GuardViolation(f"{aid}: max_output_tokens may not increase")
        for k in ("role", "prompt_file", "output_schema", "guided_json"):
            if x.get(k) != y.get(k):
                raise GuardViolation(f"{aid}: field {k!r} may not change")
