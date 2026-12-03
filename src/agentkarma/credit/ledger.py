"""Version-aware reputation ledger (SQLite, WAL).

Raw evidence (votes, probes, patch attempts, costs) is stored append-only with immutable IDs. Aggregates
are derived from an append-only `observations` table and can be rebuilt deterministically.

Key   = (component_id, version, epoch, family, category)
Channels (kept separate, never mixed):
  local_credit_provisional  critic-only signed credit (one observation per eligible task)
  local_credit_validated    critic credit for which a probe on the same task/component confirmed the effect
  repair_uplift             probe effect d (intervention minus matched no-op), incl. null/negative
  patch_uplift              persistent patch effect on fresh validation tasks, incl. rejected attempts
Exposure (participation in eligible tasks) is tracked separately and per independent task only.

Statistics per (key, channel) with lazy discounting per development episode:
  W = sum gamma^age * w,  S = sum gamma^age * w * z,  Q = sum gamma^age * w * z^2,
  W2 = sum (gamma^age * w)^2  (squared weights decay with gamma^2)
  mean = S / (W + kappa)   (shrinkage towards 0 with prior mass kappa)
  var  = Q/W - (S/W)^2 (weighted),  ESS = W^2 / W2
  uncertainty = sqrt((var + prior_var) / (ESS + kappa))
Unknown votes never become observations; they are counted for coverage only.
"""

from __future__ import annotations

import json
import math
import sqlite3
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CHANNELS = ("local_credit_provisional", "local_credit_validated", "repair_uplift", "patch_uplift")

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (event_id TEXT PRIMARY KEY, ts REAL, kind TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS votes (vote_id TEXT PRIMARY KEY, ts REAL, run_id TEXT, task_id TEXT, family TEXT,
  episode INTEGER, component_id TEXT, version TEXT, category TEXT, role TEXT, signed_credit REAL, confidence REAL,
  unknown INTEGER, local_correctness INTEGER, event_ids TEXT, evidence TEXT, critic_model TEXT, prompt_version TEXT,
  valid INTEGER, reject_reason TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS probes (probe_record_id TEXT PRIMARY KEY, ts REAL, probe_id TEXT, task_id TEXT, family TEXT,
  episode INTEGER, replicate INTEGER, condition TEXT, baseline_score REAL, score REAL, delta REAL, cost_tokens INTEGER,
  component_ids TEXT, patch_hash TEXT, oracle INTEGER, body TEXT);
CREATE TABLE IF NOT EXISTS patch_attempts (attempt_id TEXT PRIMARY KEY, ts REAL, episode INTEGER, parent_version TEXT,
  targets TEXT, operator TEXT, family TEXT, uplift REAL, healthy_regression REAL, outcome TEXT, reason TEXT,
  candidate_hash TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS component_versions (component_id TEXT, version TEXT, epoch INTEGER, network_version TEXT,
  first_episode INTEGER, retired_episode INTEGER, reason TEXT, PRIMARY KEY (component_id, version, epoch));
CREATE TABLE IF NOT EXISTS observations (obs_id TEXT PRIMARY KEY, ts REAL, episode INTEGER, channel TEXT,
  component_id TEXT, version TEXT, epoch INTEGER, family TEXT, category TEXT, task_id TEXT, z REAL, w REAL,
  source TEXT);
CREATE TABLE IF NOT EXISTS exposure (component_id TEXT, version TEXT, epoch INTEGER, family TEXT, task_id TEXT,
  episode INTEGER, negative INTEGER, PRIMARY KEY (component_id, version, epoch, family, task_id));
CREATE TABLE IF NOT EXISTS ledger_snapshots (snapshot_id TEXT PRIMARY KEY, ts REAL, episode INTEGER, body TEXT);
CREATE TABLE IF NOT EXISTS cost_events (cost_id TEXT PRIMARY KEY, ts REAL, episode INTEGER, kind TEXT, model TEXT,
  input_tokens INTEGER, output_tokens INTEGER, usd REAL, body TEXT);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


@dataclass
class Stat:
    W: float = 0.0
    S: float = 0.0
    Q: float = 0.0
    W2: float = 0.0
    n_obs: int = 0
    last_episode: int = 0

    def decay_to(self, episode: int, gamma: float) -> None:
        age = episode - self.last_episode
        if age > 0:
            g = gamma ** age
            self.W *= g
            self.S *= g
            self.Q *= g
            self.W2 *= g * g
            self.last_episode = episode

    def add(self, z: float, w: float, episode: int, gamma: float) -> None:
        self.decay_to(episode, gamma)
        self.W += w
        self.S += w * z
        self.Q += w * z * z
        self.W2 += w * w
        self.n_obs += 1

    def summary(self, kappa: float, prior_var: float) -> dict[str, float]:
        mean = self.S / (self.W + kappa) if self.W + kappa > 0 else 0.0
        var = max(0.0, self.Q / self.W - (self.S / self.W) ** 2) if self.W > 0 else 0.0
        ess = (self.W ** 2 / self.W2) if self.W2 > 0 else 0.0
        unc = math.sqrt((var + prior_var) / (ess + kappa))
        return {"mean": mean, "raw_mean": (self.S / self.W) if self.W > 0 else None, "var": var, "ess": ess,
                "uncertainty": unc, "W": self.W, "n_obs": self.n_obs}


class Ledger:
    def __init__(self, path: Path | str, gamma: float = 0.95, kappa: float = 2.0, prior_var: float = 0.25):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path))
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.gamma, self.kappa, self.prior_var = gamma, kappa, prior_var
        for k, v in (("gamma", gamma), ("kappa", kappa), ("prior_var", prior_var)):
            self.db.execute("INSERT OR IGNORE INTO meta VALUES (?,?)", (k, json.dumps(v)))
        self.db.commit()

    # ------------------------------------------------------------------ episodes / versions
    @property
    def episode(self) -> int:
        r = self.db.execute("SELECT v FROM meta WHERE k='episode'").fetchone()
        return int(json.loads(r[0])) if r else 0

    def advance_episode(self) -> int:
        e = self.episode + 1
        self.db.execute("INSERT OR REPLACE INTO meta VALUES ('episode', ?)", (json.dumps(e),))
        self._log("advance_episode", {"episode": e})
        self.db.commit()
        return e

    def epoch(self, component_id: str, version: str) -> int:
        r = self.db.execute("SELECT MAX(epoch) FROM component_versions WHERE component_id=? AND version=?",
                            (component_id, version)).fetchone()
        return int(r[0]) if r and r[0] is not None else 0

    def register_versions(self, versions: dict[str, str], network_version: str) -> None:
        for cid, ver in versions.items():
            self.db.execute("INSERT OR IGNORE INTO component_versions VALUES (?,?,?,?,?,NULL,NULL)",
                            (cid, ver, self.epoch(cid, ver), network_version, self.episode))
        self.db.commit()

    def reset(self, component_ids: list[str], versions: dict[str, str], reason: str) -> None:
        """Retire the current (version, epoch) of components whose code did not change but whose context did
        (e.g. edges incident to a patched agent): a new epoch starts with empty statistics. Changed components
        get new version keys automatically. Old keys are kept for audit."""
        for cid in component_ids:
            ver = versions[cid]
            ep = self.epoch(cid, ver)
            self.db.execute("UPDATE component_versions SET retired_episode=?, reason=? WHERE component_id=? AND version=? "
                            "AND epoch=?", (self.episode, reason, cid, ver, ep))
            self.db.execute("INSERT INTO component_versions VALUES (?,?,?,?,?,NULL,NULL)",
                            (cid, ver, ep + 1, "", self.episode))
        self._log("reset", {"components": component_ids, "reason": reason})
        self.db.commit()

    # ------------------------------------------------------------------ raw evidence
    def _log(self, kind: str, body: dict) -> None:
        self.db.execute("INSERT INTO events VALUES (?,?,?,?)", (uuid.uuid4().hex, time.time(), kind, json.dumps(body)))

    def record_critic_result(self, *, run_id: str, task_id: str, family: str, votes: list[dict], rejected: list[dict],
                             critic_model: str, prompt_version: str, participants: dict[str, str]) -> list[str]:
        """Store raw votes; add one provisional observation per (component, category) per task; record exposure.

        participants: component_id -> version of every component that took part in this (eligible) task.
        """
        ep = self.episode
        ids = []
        for v, valid in [(x, 1) for x in votes] + [(x, 0) for x in rejected]:
            vid = uuid.uuid4().hex
            ids.append(vid)
            self.db.execute("INSERT INTO votes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                vid, time.time(), run_id, task_id, family, ep, v.get("component_id"), v.get("version"),
                v.get("category"), v.get("role"), v.get("signed_credit"), v.get("confidence"), int(bool(v.get("unknown"))),
                int(bool(v.get("local_correctness"))), json.dumps(v.get("event_ids", [])), v.get("evidence", ""),
                critic_model, prompt_version, valid, "; ".join(v.get("reasons", [])) or None, json.dumps(v)))
        # one observation per (component, category) per task: average of valid, known votes
        groups: dict[tuple[str, str, str], list[float]] = defaultdict(list)
        for v in votes:
            if v.get("unknown"):
                continue
            groups[(v["component_id"], v["version"], v["category"])].append(float(v["signed_credit"]))
        for (cid, ver, cat), zs in groups.items():
            self._observe("local_credit_provisional", cid, ver, family, cat, task_id, sum(zs) / len(zs), 1.0,
                          f"critic:{critic_model}")
        neg = {v["component_id"] for v in votes if not v.get("unknown") and v["signed_credit"] < 0}
        for cid, ver in participants.items():
            self.db.execute("INSERT OR IGNORE INTO exposure VALUES (?,?,?,?,?,?,?)",
                            (cid, ver, self.epoch(cid, ver), family, task_id, ep, int(cid in neg)))
        self.db.commit()
        return ids

    def record_probe(self, rec: dict, family: str, category: str, versions: dict[str, str]) -> None:
        """Store a probe record; matched intervention deltas become repair_uplift observations
        (one per task per component per probe: mean over replicates is added by `close_probe`)."""
        self.db.execute("INSERT INTO probes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            uuid.uuid4().hex, time.time(), rec["probe_id"], rec["task_id"], family, self.episode, rec["replicate"],
            rec["condition"], rec.get("baseline_score"), rec.get("score"), rec.get("delta"),
            int(rec.get("cost_input_tokens", 0)) + int(rec.get("cost_output_tokens", 0)), json.dumps(rec.get("component_ids", [])),
            rec.get("patch_hash"), int(bool(rec.get("oracle"))), json.dumps({"category": category, **rec})))
        self.db.commit()

    def close_probe(self, probe_id: str, versions: dict[str, str], category: str, family: str) -> float | None:
        rows = self.db.execute("SELECT task_id, delta, component_ids, oracle FROM probes WHERE probe_id=? AND "
                               "condition IN ('intervention','A','B','AB') AND delta IS NOT NULL", (probe_id,)).fetchall()
        if not rows or any(r[3] for r in rows):
            return None  # oracle probes are diagnostic only and never enter the ledger
        d = sum(r[1] for r in rows) / len(rows)
        z = max(-1.0, min(1.0, d))
        for cid in json.loads(rows[0][2]):
            self._observe("repair_uplift", cid, versions[cid], family, category, rows[0][0], z, 1.0, f"probe:{probe_id}")
            # a probe on the same task validates matching provisional credit direction
            self._validate_credit(cid, versions[cid], family, category, rows[0][0], d)
        self.db.commit()
        return d

    def _validate_credit(self, cid: str, ver: str, family: str, category: str, task_id: str, d: float) -> None:
        rows = self.db.execute("SELECT z FROM observations WHERE channel='local_credit_provisional' AND component_id=? "
                               "AND version=? AND family=? AND task_id=?", (cid, ver, family, task_id)).fetchall()
        for (z,) in rows:
            if z < 0 and d > 0:  # critic said harmful, repairing it helped: validated harm
                self._observe("local_credit_validated", cid, ver, family, category, task_id, z, 1.0, "probe-confirmed")

    def record_patch_attempt(self, *, targets: list[str], operator: str, family: str, uplift: float | None,
                             healthy_regression: float | None, outcome: str, reason: str, parent_version: str,
                             candidate_hash: str, versions: dict[str, str], body: dict | None = None) -> str:
        aid = uuid.uuid4().hex
        self.db.execute("INSERT INTO patch_attempts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            aid, time.time(), self.episode, parent_version, json.dumps(targets), operator, family, uplift,
            healthy_regression, outcome, reason, candidate_hash, json.dumps(body or {})))
        if uplift is not None:
            for cid in targets:
                self._observe("patch_uplift", cid, versions[cid], family, operator, f"patch:{aid}",
                              max(-1.0, min(1.0, uplift)), 1.0, f"patch:{outcome}")
        self.db.commit()
        return aid

    def record_cost(self, kind: str, model: str, input_tokens: int, output_tokens: int, usd: float, body: dict | None = None) -> None:
        self.db.execute("INSERT INTO cost_events VALUES (?,?,?,?,?,?,?,?,?)", (
            uuid.uuid4().hex, time.time(), self.episode, kind, model, input_tokens, output_tokens, usd, json.dumps(body or {})))
        self.db.commit()

    def _observe(self, channel: str, cid: str, ver: str, family: str, category: str, task_id: str, z: float, w: float,
                 source: str) -> None:
        assert channel in CHANNELS
        # one observation per task per key per channel: a later identical-task observation replaces nothing,
        # it is ignored (prevents inflation by repeated messages / replays of the same task)
        ep = self.epoch(cid, ver)
        dup = self.db.execute("SELECT 1 FROM observations WHERE channel=? AND component_id=? AND version=? AND epoch=? "
                              "AND family=? AND category=? AND task_id=?",
                              (channel, cid, ver, ep, family, category, task_id)).fetchone()
        if dup:
            return
        self.db.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            uuid.uuid4().hex, time.time(), self.episode, channel, cid, ver, ep, family, category, task_id, z, w, source))

    # ------------------------------------------------------------------ aggregation
    def stats(self, upto_episode: int | None = None) -> dict[tuple, dict[str, float]]:
        """Deterministic rebuild of all aggregates from the observations table (ordered by episode, obs id)."""
        upto = self.episode if upto_episode is None else upto_episode
        acc: dict[tuple, Stat] = {}
        for ch, cid, ver, ep, fam, cat, z, w, oe in self.db.execute(
                "SELECT channel, component_id, version, epoch, family, category, z, w, episode FROM observations "
                "WHERE episode<=? ORDER BY episode, task_id, obs_id", (upto,)):
            key = (cid, ver, ep, fam, cat, ch)
            acc.setdefault(key, Stat(last_episode=oe)).add(z, w, oe, self.gamma)
        out = {}
        for key, st in acc.items():
            st.decay_to(upto, self.gamma)
            out[key] = st.summary(self.kappa, self.prior_var)
        return out

    def exposure_counts(self, family: str | None = None) -> dict[tuple, dict[str, int]]:
        q = "SELECT component_id, version, epoch, family, COUNT(*), SUM(negative) FROM exposure"
        q += " WHERE family=? GROUP BY 1,2,3,4" if family else " GROUP BY 1,2,3,4"
        rows = self.db.execute(q, (family,) if family else ()).fetchall()
        return {(c, v, e, f): {"n_tasks": n, "n_negative": int(neg or 0)} for c, v, e, f, n, neg in rows}

    def coverage(self) -> dict[str, int]:
        r = self.db.execute("SELECT COUNT(*), SUM(unknown), SUM(valid=0) FROM votes").fetchone()
        return {"votes": r[0] or 0, "unknown": int(r[1] or 0), "rejected": int(r[2] or 0)}

    def current_view(self, versions: dict[str, str], family: str) -> list[dict[str, Any]]:
        """Per current component (at its current version and epoch): channel summaries + exposure."""
        st = self.stats()
        exp = self.exposure_counts(family)
        rows = []
        for cid, ver in sorted(versions.items()):
            ep = self.epoch(cid, ver)
            cats = sorted({k[4] for k in st if k[0] == cid and k[1] == ver and k[2] == ep and k[3] == family})
            for cat in cats or ["(none)"]:
                row = {"component_id": cid, "version": ver, "epoch": ep, "family": family, "category": cat,
                       **{f"exposure_{k}": v for k, v in exp.get((cid, ver, ep, family), {"n_tasks": 0, "n_negative": 0}).items()}}
                for ch in CHANNELS:
                    s = st.get((cid, ver, ep, family, cat, ch))
                    row[f"{ch}_mean"] = s["mean"] if s else None
                    row[f"{ch}_unc"] = s["uncertainty"] if s else None
                    row[f"{ch}_n"] = s["n_obs"] if s else 0
                p = row["local_credit_provisional_mean"]
                row["display_karma"] = round(100 * p) if p is not None else None
                rows.append(row)
        return rows

    def snapshot(self) -> str:
        sid = uuid.uuid4().hex
        body = {"episode": self.episode, "stats": {"|".join(map(str, k)): v for k, v in self.stats().items()}}
        self.db.execute("INSERT INTO ledger_snapshots VALUES (?,?,?,?)", (sid, time.time(), self.episode, json.dumps(body)))
        self.db.commit()
        return sid

    def timeseries_rows(self) -> list[dict]:
        rows = []
        for e in range(0, self.episode + 1):
            exp = {(c, v, ep, f): n for c, v, ep, f, n in self.db.execute(
                "SELECT component_id, version, epoch, family, COUNT(*) FROM exposure WHERE episode<=? GROUP BY 1,2,3,4", (e,))}
            for (cid, ver, ep, fam, cat, ch), s in sorted(self.stats(e).items()):
                rows.append({"episode": e, "component_id": cid, "version": ver, "epoch": ep, "family": fam,
                             "category": cat, "channel": ch, "mean": s["mean"], "uncertainty": s["uncertainty"],
                             "n_tasks": s["n_obs"], "exposure": exp.get((cid, ver, ep, fam), 0),
                             "display_karma": round(100 * s["mean"])})
        return rows

    def close(self) -> None:
        self.db.close()
