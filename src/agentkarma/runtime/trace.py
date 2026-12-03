"""Temporal trace recorder: one JSON event per line plus a content-addressed payload store.

Event indices are assigned at *commit* time. The scheduler commits each agent's buffered events
in a fixed node order, so indices are independent of thread timing. That makes prefix hashes
reproducible (step 02).
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from agentkarma.runtime.schemas import TraceEvent
from agentkarma.utils import canonical_json, redact, sha256_text


class PayloadStore:
    """Content-addressed JSON blobs (contexts, raw model outputs, tool results)."""

    def __init__(self, root: Path | None = None, secrets: list[str] | None = None):
        self.root = root
        self.secrets = secrets or []
        self._mem: dict[str, Any] = {}

    def put(self, obj: Any) -> str:
        text = redact(canonical_json(obj), self.secrets)
        ref = "sha256:" + sha256_text(text)
        if ref not in self._mem:
            self._mem[ref] = json.loads(text)
            if self.root is not None:
                self.root.mkdir(parents=True, exist_ok=True)
                p = self.root / (ref.split(":", 1)[1] + ".json")
                if not p.exists():
                    p.write_text(text)
        return ref

    def get(self, ref: str) -> Any:
        if ref in self._mem:
            return self._mem[ref]
        if self.root is None:
            raise KeyError(ref)
        return json.loads((self.root / (ref.split(":", 1)[1] + ".json")).read_text())


class PendingEvent:
    """An event buffered by an agent before the scheduler commits it (gets an index/ID)."""

    def __init__(self, local_id: str, **fields: Any):
        self.local_id = local_id
        self.fields = fields
        self.event_id: str | None = None


class TraceRecorder:
    def __init__(self, run_id: str, task_id: str, network_version: str, store: PayloadStore,
                 sink: Path | None = None):
        self.run_id = run_id
        self.task_id = task_id
        self.network_version = network_version
        self.store = store
        self.sink = sink
        self.events: list[TraceEvent] = []
        self._lock = threading.Lock()
        self._local_map: dict[str, str] = {}

    def _next_id(self) -> tuple[int, str]:
        idx = len(self.events)
        return idx, f"{self.task_id}:e{idx}"

    def emit(self, kind: str, *, parents: list[str] | None = None, payload: Any = None, **fields: Any) -> TraceEvent:
        with self._lock:
            idx, eid = self._next_id()
            parent_ids = [self._local_map.get(p, p) for p in (parents or [])]
            ref = self.store.put(payload) if payload is not None else None
            ev = TraceEvent(run_id=self.run_id, task_id=self.task_id, event_id=eid, index=idx, kind=kind,
                            network_version=self.network_version, parent_ids=parent_ids, payload_ref=ref,
                            **fields)
            self.events.append(ev)
            if self.sink is not None:
                with open(self.sink, "a") as f:
                    f.write(ev.model_dump_json() + "\n")
            return ev

    def commit(self, pending: list[PendingEvent]) -> list[TraceEvent]:
        """Commit buffered events in order, resolving local parent IDs to global event IDs."""
        out = []
        for pe in pending:
            fields = dict(pe.fields)
            payload = fields.pop("payload", None)
            parents = fields.pop("parents", [])
            kind = fields.pop("kind")
            ev = self.emit(kind, parents=parents, payload=payload, **fields)
            self._local_map[pe.local_id] = ev.event_id
            pe.event_id = ev.event_id
            out.append(ev)
        return out

    def resolve(self, local_or_global: str) -> str:
        return self._local_map.get(local_or_global, local_or_global)

    def prefix_hash(self, upto: int | None = None) -> str:
        """Hash of events[0:upto], excluding timing/usage noise that is not part of the trajectory."""
        evs = self.events if upto is None else self.events[:upto]
        rows = []
        for ev in evs:
            d = ev.model_dump(exclude={"elapsed_ms", "run_id"})
            d["info"] = {k: v for k, v in d["info"].items() if k != "replayed"}  # audit-only marker
            rows.append(d)
        return "sha256:" + sha256_text(canonical_json(rows))

    def to_jsonl(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w") as f:
            for ev in self.events:
                f.write(ev.model_dump_json() + "\n")
