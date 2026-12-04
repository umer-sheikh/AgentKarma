"""Budgeted optimization loop (manuscript §4.7, spec §6.4) with pluggable target selection.

Per episode:
  1. run the current network on the next dev batch (patched code always runs in the sandbox);
  2. evidence: critic votes on failing traces -> ledger (methods that use a critic);
  3. select a target (agentkarma: ledger priority; lowest_karma; random; or none for trace_only/raw_history,
     whose programmer chooses with full editable scope);
  4. Claude programmer -> typed patch -> static guard (rejections recorded as attempts);
  5. agentkarma only: probe pre-screen = matched suffix replay of the candidate on failing batch tasks
     (-> repair_uplift); non-positive effect -> reject before spending acceptance budget;
  6. acceptance: candidate vs parent on a fresh acceptance panel (paired, same seed); accept rule from the
     protocol; commit (new versions, incident-edge epoch reset) or roll back (attempt retained);
  7. log checkpoint + cumulative costs. Stops on budget exhaustion.
No locked/test data is reachable: the evaluator client is created without the locked split.
"""

from __future__ import annotations

import asyncio
import json
import random
import shutil
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from agentkarma.benchmarks.base import Benchmark
from agentkarma.credit.critic import Critic, build_input
from agentkarma.credit.diagnose import FEEDBACK_KEYS
from agentkarma.credit.ledger import Ledger
from agentkarma.evaluation.client import EvaluatorClient
from agentkarma.programming.guard import GuardViolation
from agentkarma.programming.programmer import Programmer, component_source
from agentkarma.programming.sandbox import SandboxedHarness
from agentkarma.programming.selection import priorities
from agentkarma.programming.versioning import PatchError, VersionStore, apply_patch
from agentkarma.providers.base import GenerationSettings, ModelProvider
from agentkarma.providers.usage import BudgetExceeded, LiveCallsDisabled
from agentkarma.runtime.registry import Workspace
from agentkarma.runtime.replay import ProbeHarness, ProbeOp
from agentkarma.runtime.scheduler import TaskRun
from agentkarma.runtime.session import run_task

METHODS = ("agentkarma", "lowest_karma", "random", "trace_only", "raw_history", "raw_history_ledger", "agentkarma_noprobe")
# methods that run the critic (ledger evidence); AK_SELECT methods select the target by ledger priority (D025)
CRITIC_METHODS = ("agentkarma", "agentkarma_noprobe", "lowest_karma", "raw_history_ledger")
AK_SELECT = ("agentkarma", "agentkarma_noprobe")


@dataclass
class AcceptRule:
    min_gain: float = 0.02
    lower_bound: float = -0.02  # paired 90% bootstrap lower bound of the gain
    max_regression: float = 0.05


@dataclass
class OptimizerConfig:
    method: str
    episodes: int = 3
    batch_size: int = 6
    max_critic_tasks: int = 4
    probe_tasks: int = 3
    accept_panel_size: int = 6
    seed: int = 11
    concurrency: int = 8
    raw_history_chars: int = 60_000
    accept: AcceptRule = field(default_factory=AcceptRule)
    family: str = ""


def _paired_lb(gains: list[float], seed: int, alpha: float = 0.10, n_boot: int = 10_000) -> float:
    g = np.asarray(gains, float)
    if len(g) == 0:
        return float("-inf")
    idx = np.random.default_rng(seed).integers(0, len(g), size=(n_boot, len(g)))
    return float(np.percentile(g[idx].mean(axis=1), 100 * alpha))


class Optimizer:
    def __init__(self, cfg: OptimizerConfig, bench: Benchmark, live_dir: Path, worker: ModelProvider,
                 worker_settings: GenerationSettings, stream: list[tuple[str, str]], panel: list[tuple[str, str]],
                 ledger: Ledger, out_dir: Path, critic: Critic | None, programmer: Programmer, guard=None,
                 evaluator: Any = None):
        assert cfg.method in METHODS
        self.cfg, self.bench, self.live_dir, self.worker = cfg, bench, live_dir, worker
        self.settings = worker_settings.model_copy(update={"seed": cfg.seed})
        self.stream, self.panel = stream, panel  # lists of (split, task_id); never contains "locked"
        assert all(s != "locked" for s, _ in stream + panel), "optimizer may not touch the locked split"
        self.ledger, self.out, self.critic, self.programmer, self.guard = ledger, out_dir, critic, programmer, guard
        self.rng = random.Random(cfg.seed)
        self.store = VersionStore(out_dir / "versions")
        self.out.mkdir(parents=True, exist_ok=True)
        self.history: list[dict] = []  # raw history for raw_history (traces digests, scores, attempts)
        self.costs = {"worker_task_runs": 0, "worker_input_tokens": 0, "worker_output_tokens": 0, "claude_usd": 0.0,
                      "claude_input_tokens": 0, "claude_output_tokens": 0, "probe_replays": 0}
        self.ev = evaluator or EvaluatorClient()  # default allow-list: no locked split
        self._panel_cache: dict[tuple[str, str], dict] = {}
        self.fb_keys = FEEDBACK_KEYS.get(bench.name, tuple(getattr(bench, "metric_keys", ())))
        self._panel_cursor = 0

    # ----------------------------------------------------------------- execution helpers
    async def _run_one(self, ws: Workspace, split: str, tid: str) -> tuple[TaskRun, float]:
        task = self.bench.load_public_task(split, tid)
        tsf = self.bench.tool_state_factory(task) or (lambda: None)
        h = SandboxedHarness(ws)
        try:
            r = await run_task(ws, self.worker, task, run_id=f"opt-{self.cfg.method}", settings=self.settings,
                               tools=self.bench.tool_registry(), tool_state=tsf(), harness=h)
        finally:
            h.close()
        sc = (await asyncio.to_thread(self.ev.score, self.bench.name, split, tid, self.bench.to_prediction(task, r.final_output)))
        self.costs["worker_task_runs"] += 1
        self.costs["worker_input_tokens"] += r.worker_usage.get("input_tokens", 0)
        self.costs["worker_output_tokens"] += r.worker_usage.get("output_tokens", 0)
        return r, sc

    async def _run_many(self, ws: Workspace, items: list[tuple[str, str]]) -> list[tuple[TaskRun, dict]]:
        sem = asyncio.Semaphore(self.cfg.concurrency)

        async def go(it):
            async with sem:
                return await self._run_one(ws, *it)
        return await asyncio.gather(*(go(it) for it in items))

    def _primary(self, sc: dict) -> float:
        return float(sc[getattr(self.bench, "primary_metric", "joint_f1")])

    def _charge_claude(self, usage: dict, usd: float) -> None:
        self.costs["claude_usd"] += usd
        self.costs["claude_input_tokens"] += usage.get("input_tokens", 0) + usage.get("cache_read_input_tokens", 0) + \
            usage.get("cache_creation_input_tokens", 0)
        self.costs["claude_output_tokens"] += usage.get("output_tokens", 0)

    # ----------------------------------------------------------------- evidence & selection
    def _evidence(self, ws: Workspace, batch: list[tuple[str, str]], runs: list[tuple[TaskRun, dict]]) -> list[dict]:
        versions = ws.component_versions()
        self.ledger.register_versions(versions, ws.network_version())
        failing = [(it, r, sc) for it, (r, sc) in zip(batch, runs, strict=True) if self._primary(sc) < 1.0]
        results = []
        if self.critic is not None and self.cfg.method in CRITIC_METHODS:
            for (split, tid), r, sc in failing[: self.cfg.max_critic_tasks]:
                task = self.bench.load_public_task(split, tid)
                outcome = {k: sc[k] for k in self.fb_keys if k in sc}
                ci = build_input(r.trace.events, r.trace.store, ws, task.public, outcome, self.cfg.family)
                res = self.critic.review(ci)
                self._charge_claude(res.usage, res.usd)
                results.append({"task_id": tid, **asdict(res)})
                if res.status == "ok":
                    self.ledger.record_critic_result(run_id=f"opt-{self.cfg.method}", task_id=tid, family=self.cfg.family,
                                                     votes=res.votes, rejected=res.rejected, critic_model=res.model_id,
                                                     prompt_version=res.prompt_version, participants=versions)
        return results

    def _select(self, ws: Workspace) -> tuple[list[str] | None, dict]:
        versions = ws.component_versions()
        comps = sorted(versions)
        m = self.cfg.method
        if m in AK_SELECT:
            pr = priorities(self.ledger, ws.spec, versions, self.cfg.family)
            return [pr[0]["component_id"]], {"rule": "ledger_priority", "top": pr[:3]}
        if m == "lowest_karma":
            view = [r for r in priorities(self.ledger, ws.spec, versions, self.cfg.family) if r["provisional_mean"] is not None]
            if not view:
                c = self.rng.choice(comps)
                return [c], {"rule": "lowest_karma(no evidence -> random)", "choice": c}
            low = min(view, key=lambda r: (r["provisional_mean"], r["component_id"]))
            return [low["component_id"]], {"rule": "lowest_karma", "karma": low["provisional_mean"]}
        if m == "random":
            c = self.rng.choice(comps)
            return [c], {"rule": "uniform_random", "choice": c}
        return None, {"rule": "programmer_chooses (full scope)"}

    def _packet(self, ws: Workspace, targets: list[str] | None, batch_digests: list[str], critic_results: list[dict]) -> str:
        parts = []
        if targets:
            for t in targets:
                parts.append(f"TARGET COMPONENT SOURCE:\n{json.dumps(component_source(ws, t), indent=1)}")
            if self.cfg.method in AK_SELECT:
                pr = [r for r in priorities(self.ledger, ws.spec, ws.component_versions(), self.cfg.family) if r["component_id"] in targets]
                parts.append(f"LEDGER (target):\n{json.dumps(pr, indent=1, default=str)}")
            ev = [v for cr in critic_results for v in cr.get("votes", []) if v["component_id"] in (targets or [])]
            if ev:
                parts.append("CRITIC EVIDENCE ON TARGET (this episode):\n" + "\n".join(
                    f"- credit {v['signed_credit']:+.2f} [{v['category']}/{v['role']}] {v['evidence']} | probe: {v['proposed_probe']}"
                    for v in ev[:8]))
            parts.append("ONE FAILING TRACE (digest):\n" + (batch_digests[0][:7000] if batch_digests else "(none)"))
        else:
            srcs = {c: component_source(ws, c) for c in sorted(ws.component_versions())}
            parts.append(f"ALL EDITABLE COMPONENTS:\n{json.dumps(srcs)[:30000]}")
            if self.cfg.method == "trace_only":
                parts.append("FAILING TRACES (current batch):\n" + "\n\n".join(d[:7000] for d in batch_digests[:3]))
            else:  # raw_history(_ledger): newest-first history of traces, scores and attempts, capped
                hist = json.dumps(list(reversed(self.history)))[: self.cfg.raw_history_chars]
                parts.append("RAW HISTORY (newest first: episode traces, scores, previous patch attempts):\n" + hist)
                if self.cfg.method == "raw_history_ledger":  # B4+L: same raw history plus the full reputation ledger
                    pr = priorities(self.ledger, ws.spec, ws.component_versions(), self.cfg.family)
                    parts.append("REPUTATION LEDGER (all components, ranked by repair priority; version-aware critic "
                                 "evidence and previous attempt outcomes):\n" + json.dumps(pr, indent=1, default=str)[:12000])
        return "\n\n".join(parts)

    # ----------------------------------------------------------------- acceptance
    async def _panel_scores(self, ws: Workspace, items: list[tuple[str, str]]) -> dict[tuple[str, str], float]:
        key = ws.network_version()
        todo = [it for it in items if (key, it) not in self._panel_cache]
        for it, (_, sc) in zip(todo, await self._run_many(ws, todo), strict=True):
            self._panel_cache[(key, it)] = sc
        return {it: self._primary(self._panel_cache[(key, it)]) for it in items}

    def _next_panel(self) -> list[tuple[str, str]]:
        n = min(self.cfg.accept_panel_size, len(self.panel))
        items = [self.panel[(self._panel_cursor + i) % len(self.panel)] for i in range(n)]
        self._panel_cursor = (self._panel_cursor + n) % len(self.panel)
        return items

    # ----------------------------------------------------------------- main loop
    async def run(self) -> dict:
        log = []
        t0 = time.time()
        cursor = 0
        status = "completed"
        for ep in range(self.cfg.episodes):
            if cursor >= len(self.stream):
                status = "stream_exhausted"
                break
            self.ledger.advance_episode()
            ws = Workspace(self.live_dir)
            # snapshot parent identity now: after a commit, ws.root holds the child and would report child versions
            self._parent = (ws.network_version(), ws.component_versions())
            batch = self.stream[cursor: cursor + self.cfg.batch_size]
            cursor += len(batch)
            runs = await self._run_many(ws, batch)
            batch_scores = [self._primary(sc) for _, sc in runs]
            digests = []
            for (split, tid), (r, sc) in zip(batch, runs, strict=True):
                if self._primary(sc) < 1.0:
                    task = self.bench.load_public_task(split, tid)
                    outcome = {k: sc[k] for k in self.fb_keys if k in sc}
                    digests.append(build_input(r.trace.events, r.trace.store, ws, task.public, outcome, self.cfg.family).text)
            self.history.append({"episode": ep, "network_version": ws.network_version()[:19], "batch_scores": batch_scores,
                                 "failing_trace_digests": [d[:5000] for d in digests[:3]]})
            row: dict[str, Any] = {"episode": ep, "parent_version": ws.network_version(), "batch_mean": float(np.mean(batch_scores)),
                                   "n_batch": len(batch)}
            try:
                crit = self._evidence(ws, batch, runs)
                row["critic_reviews"] = len(crit)
                targets, sel = self._select(ws)
                row.update({"targets": targets, "selection": sel})
                if not digests:
                    row["outcome"] = "no_failures_in_batch"
                    log.append(row)
                    self._checkpoint(log)
                    continue
                packet = self._packet(ws, targets, digests, crit)
                pid = f"patch-{ep}-{uuid.uuid4().hex[:6]}"
                pr = self.programmer.propose(ws, packet, pid, allowed_targets=None)
                self._charge_claude(pr.usage, pr.usd)
                row.update({"programmer_status": pr.status, "diagnosis": pr.diagnosis[:500]})
                if pr.patch is None:
                    row["outcome"] = "programmer_invalid"
                    self._attempt(ws, targets or [], "invalid", None, None, pr.error or "", "", row)
                    log.append(row)
                    self._checkpoint(log)
                    continue
                try:
                    cand = apply_patch(ws, pr.patch)
                except (PatchError, GuardViolation) as e:
                    row["outcome"] = "guard_rejected"
                    row["reason"] = str(e)[:300]
                    self._attempt(ws, pr.patch.targets, "guard_rejected", None, None, str(e)[:300], pr.patch.content_hash(), row,
                                  patch=pr.patch)
                    log.append(row)
                    self._checkpoint(log)
                    continue
                row.update({"changed_components": cand.changed_components, "patch_hash": pr.patch.content_hash(),
                            "patch_ops": [o.model_dump() for o in pr.patch.ops]})
                # probe pre-screen (agentkarma mechanism)
                if self.cfg.method == "agentkarma":  # not agentkarma_noprobe (ablation)
                    d = await self._probe(ws, cand, batch, runs)
                    row["probe_mean_delta"] = d
                    if d is not None and d <= 0:
                        row["outcome"] = "probe_rejected"
                        self.store.archive(cand, "probe_rejected", {"episode": ep, "probe_mean_delta": d})
                        self._attempt(ws, cand.changed_components, "probe_rejected", d, None, "non-positive matched probe effect",
                                      pr.patch.content_hash(), row, patch=pr.patch)
                        cand.cleanup()
                        log.append(row)
                        self._checkpoint(log)
                        continue
                panel = self._next_panel()
                before = await self._panel_scores(ws, panel)
                after = await self._panel_scores(cand.workspace, panel)
                gains = [after[it] - before[it] for it in panel]
                succ_before = [it for it in panel if before[it] >= 1.0]
                regression = (sum(after[it] < 1.0 for it in succ_before) / len(succ_before)) if succ_before else 0.0
                gain = float(np.mean(gains))
                lb = _paired_lb(gains, self.cfg.seed + ep)
                acc = gain >= self.cfg.accept.min_gain and lb >= self.cfg.accept.lower_bound and regression <= self.cfg.accept.max_regression
                row.update({"panel": [t for _, t in panel], "panel_before": float(np.mean(list(before.values()))),
                            "panel_after": float(np.mean(list(after.values()))), "gain": gain, "gain_lb90": lb,
                            "regression": regression, "accepted": acc})
                if acc:
                    old_versions = ws.component_versions()
                    self.store.commit(cand, self.live_dir, {"episode": ep, "gain": gain})
                    new_ws = Workspace(self.live_dir)
                    nv = new_ws.component_versions()
                    self.ledger.register_versions(nv, new_ws.network_version())
                    patched_agents = {c.split(":", 1)[1] for c in cand.changed_components if c.startswith("agent:")}
                    incident = [e.id for e in new_ws.spec.edges if (e.sender in patched_agents or e.recipient in patched_agents)
                                and old_versions.get(e.id) == nv.get(e.id)]
                    if incident:
                        self.ledger.reset(incident, nv, reason=f"incident to patched agents {sorted(patched_agents)}")
                    row["outcome"] = "accepted"
                    self._attempt(ws, cand.changed_components, "accepted", gain, regression, "accept rule passed",
                                  pr.patch.content_hash(), row, patch=pr.patch)
                else:
                    self.store.archive(cand, "rejected", {"episode": ep, "gain": gain, "lb": lb, "regression": regression})
                    row["outcome"] = "rejected"
                    self._attempt(ws, cand.changed_components, "rejected", gain, regression, "accept rule failed",
                                  pr.patch.content_hash(), row, patch=pr.patch)
                cand.cleanup()
            except (BudgetExceeded, LiveCallsDisabled) as e:
                row["outcome"] = "budget_stop"
                row["reason"] = str(e)[:300]
                log.append(row)
                status = "budget_exhausted"
                self._checkpoint(log)
                break
            self.history[-1]["attempt"] = {k: row.get(k) for k in ("targets", "diagnosis", "patch_ops", "outcome", "gain")}
            log.append(row)
            self._checkpoint(log)
        final = Workspace(self.live_dir)
        summary = {"status": status, "episodes_run": len(log), "final_version": final.network_version(),
                   "costs": self.costs, "wall_s": round(time.time() - t0, 1), "method": self.cfg.method}
        (self.out / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
        self.ev.close()
        return summary

    async def _probe(self, ws: Workspace, cand, batch, runs) -> float | None:
        files = {rel: (cand.dir / rel).read_text() for rel in cand.files_changed}
        op = ProbeOp(name=cand.patch.patch_id, files=files, components=cand.changed_components)
        deltas = []
        failing = [(it, r) for it, (r, sc) in zip(batch, runs, strict=True) if self._primary(sc) < 1.0][: self.cfg.probe_tasks]
        versions = ws.component_versions()
        for (split, tid), r in failing:
            task = self.bench.load_public_task(split, tid)

            def score(final, task=task, split=split, tid=tid):
                return self._primary(self.ev.score(self.bench.name, split, tid, self.bench.to_prediction(task, final)))

            ph = ProbeHarness(original=r, workspace=ws, task=task, provider=self.worker, settings=self.settings, score_fn=score,
                              tool_state_factory=self.bench.tool_state_factory(task), base_seed=self.cfg.seed * 100,
                              tools=self.bench.tool_registry())
            recs = await ph.probe(op, repetitions=1)
            self.costs["probe_replays"] += len(recs)
            for rec in recs:
                self.ledger.record_probe(rec.model_dump(), self.cfg.family, "patch_probe", {**versions, **{
                    c: versions.get(c, "") for c in rec.component_ids}})
            d = self.ledger.close_probe(recs[0].probe_id, {**versions, **cand.workspace.component_versions(),
                                                           **{c: versions.get(c, cand.workspace.component_versions().get(c, ""))
                                                              for c in cand.changed_components}}, "patch_probe", self.cfg.family)
            if d is not None:
                deltas.append(d)
        return float(np.mean(deltas)) if deltas else None

    def _attempt(self, ws, targets, outcome, uplift, regression, reason, chash, row, patch=None) -> None:
        parent_version, versions = self._parent
        tg = [t for t in targets if t in versions]
        self.ledger.record_patch_attempt(targets=tg, operator=(patch.operator if patch else "unknown"), family=self.cfg.family,
                                         uplift=uplift, healthy_regression=regression, outcome=outcome, reason=reason,
                                         parent_version=parent_version, candidate_hash=chash, versions=versions,
                                         body={"episode": row.get("episode"), "ops": [o.model_dump() for o in patch.ops] if patch else []})
        with open(self.out / "patch_attempts.jsonl", "a") as f:
            f.write(json.dumps({"attempt_episode": row.get("episode"), "parent": parent_version, "targets": targets,
                                "operator": patch.operator if patch else None, "outcome": outcome, "uplift": uplift,
                                "healthy_regression": regression, "reason": reason, "candidate_hash": chash,
                                "ops": [o.model_dump() for o in patch.ops] if patch else None,
                                "cost_so_far": dict(self.costs)}, default=str) + "\n")

    def _checkpoint(self, log: list[dict]) -> None:
        with open(self.out / "episodes.jsonl", "w") as f:
            for r in log:
                f.write(json.dumps({**r, "cumulative_costs": dict(self.costs)}, default=str) + "\n")


def prepare_live_dir(src: Path, out_dir: Path) -> Path:
    live = out_dir / "live_ws"
    if live.exists():
        shutil.rmtree(live)
    shutil.copytree(src, live, ignore=shutil.ignore_patterns("__pycache__"))
    return live
