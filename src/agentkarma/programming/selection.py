"""Budgeted repair prioritisation (manuscript §4.5).

P(a) = F_a * max(0, mu_a + beta*sigma_a) * (1 + eta*L_a) / max(c_a, c_min)
  F_a     smoothed recurrence of negative evidence per eligible task: (neg + a0) / (n + a0 + b0)
  mu_a    expected persistent repair benefit: patch_uplift mean if any, else repair_uplift (shrunk), else a
          fixed common prior mu0 (cold start; never a fabricated causal estimate); evidence source logged
  sigma_a uncertainty of the chosen mu source (prior sigma0 at cold start)
  L_a     downstream influence proxy: fraction of agents reachable from the component (incl. itself)
  c_a     predicted probe cost: fraction of agents that must run live to probe the component
This is a heuristic ranking, not a regret-optimal policy.
"""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx

from agentkarma.credit.ledger import Ledger
from agentkarma.runtime.registry import NetworkSpec
from agentkarma.runtime.replay import affected_agents


@dataclass
class PriorityConfig:
    beta: float = 1.0
    eta: float = 0.5
    mu0: float = 0.05
    sigma0: float = 0.25
    a0: float = 1.0
    b0: float = 1.0
    c_min: float = 0.2


def _combine(rows: list[dict], ch: str) -> tuple[float | None, float | None, int]:
    n = sum(r[f"{ch}_n"] for r in rows)
    if n == 0:
        return None, None, 0
    mean = sum((r[f"{ch}_mean"] or 0) * r[f"{ch}_n"] for r in rows) / n
    unc = min(r[f"{ch}_unc"] for r in rows if r[f"{ch}_n"])
    return mean, unc, n


def priorities(ledger: Ledger, spec: NetworkSpec, versions: dict[str, str], family: str,
               cfg: PriorityConfig | None = None) -> list[dict]:
    cfg = cfg or PriorityConfig()
    view = ledger.current_view(versions, family)
    n_agents = len(spec.agents)
    g = spec.graph()
    out = []
    for cid in sorted(versions):
        rows = [r for r in view if r["component_id"] == cid]
        n_tasks = rows[0]["exposure_n_tasks"] if rows else 0
        n_neg = rows[0]["exposure_n_negative"] if rows else 0
        F = (n_neg + cfg.a0) / (n_tasks + cfg.a0 + cfg.b0)
        source = "prior"
        mu, sigma = cfg.mu0, cfg.sigma0
        for ch in ("patch_uplift", "repair_uplift"):
            m, u, n = _combine(rows, ch)
            if n:
                mu, sigma, source = m, u, f"{ch}(n={n})"
                break
        live = affected_agents(spec, [cid])
        root = cid.split(":", 1)[1].split("->")[-1]
        L = (len(nx.descendants(g, root)) + 1) / n_agents if root in g else 0.0
        c = max(len(live) / n_agents, cfg.c_min)
        P = F * max(0.0, mu + cfg.beta * sigma) * (1 + cfg.eta * L) / c
        prov_m, _, prov_n = _combine(rows, "local_credit_provisional")
        out.append({"component_id": cid, "version": versions[cid][:19], "priority": P, "F": F, "mu": mu, "sigma": sigma,
                    "mu_source": source, "L": L, "cost": c, "n_tasks": n_tasks, "n_negative": n_neg,
                    "provisional_mean": prov_m, "provisional_n": prov_n,
                    "display_karma": round(100 * prov_m) if prov_m is not None else None})
    # ties (common under the cold-start prior) are broken by stronger harm evidence (more negative provisional
    # mean), then by id; magnitude is only a tie-breaker, not a multiplier (no double counting of harm) - D024
    return sorted(out, key=lambda r: (-round(r["priority"], 12),
                                      r["provisional_mean"] if r["provisional_mean"] is not None else 0.0,
                                      r["component_id"]))
