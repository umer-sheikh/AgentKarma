"""Budgeted repair prioritisation (manuscript §4.5).

P(a) = F_a * max(0, mu_a + beta*sigma_a) * (1 + eta*L_a) / max(c_a, c_min)
  F_a     smoothed recurrence of negative evidence per eligible task: (neg + a0) / (n + a0 + b0)
  mu_a    expected persistent repair benefit. Prior N(mu0, sigma0^2) (cold start; never a fabricated causal
          estimate), updated by a normal-normal posterior with the uplift observations of the first channel that
          has any (patch_uplift, else repair_uplift), observation noise obs_sd (D025). A tried-and-failed
          component therefore becomes LESS optimistic than an untried one (before D025 the raw channel mean and
          its wide uncertainty replaced the prior, which re-selected a failed target).
  sigma_a posterior sd of mu_a
  L_a     downstream influence proxy: fraction of agents reachable from the component (incl. itself)
  c_a     predicted repair-attempt cost (D025): (1 - probe_share) + probe_share * live_fraction, where the
          component-independent part is the acceptance panel (and programmer call) and only the probe replays
          scale with the fraction of agents that must run live. Before D025 c_a was the live fraction alone,
          which made the terminal agent ~3x cheaper than upstream components and biased selection toward the
          place where errors surface (pilot finding, step 08).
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
    obs_sd: float = 0.5        # sd of one uplift observation (pilot probe deltas are in [-1, 1], mostly 0/±0.5)
    probe_share: float = 1 / 3  # probe worker calls / (probe + panel) per attempt: 2*probe_tasks vs 2*panel (pilot 6 vs 12)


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
            m, _u, n = _combine(rows, ch)
            if n:
                prec = 1 / cfg.sigma0 ** 2 + n / cfg.obs_sd ** 2
                mu = (cfg.mu0 / cfg.sigma0 ** 2 + n * m / cfg.obs_sd ** 2) / prec
                sigma = prec ** -0.5
                source = f"{ch}(n={n})+prior"
                break
        live = affected_agents(spec, [cid])
        root = cid.split(":", 1)[1].split("->")[-1]
        L = (len(nx.descendants(g, root)) + 1) / n_agents if root in g else 0.0
        c = max((1 - cfg.probe_share) + cfg.probe_share * len(live) / n_agents, cfg.c_min)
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
