# Related work audit (step 00)

**Date:** 2026-12-04. **Method:** every paper and repo below was opened from its official
source during this session (PDF/HTML, PMLR/ACL/arXiv pages, GitHub). Nothing is described from
memory. Detailed per-paper notes (section numbers, repo licenses and commit hashes, feasibility):

- [`related_work_partA.md`](related_work_partA.md): BPD, ALIGN, AgentGrad, TRUCE, MASkills, GRSE, MAST
- [`related_work_partB.md`](related_work_partB.md): TRACE-MAS, DoVer, Meta-Harness, AEGIS, ADAS,
  SwarmAgentic, MARBLE, HotpotQA scorer

The two part files were compiled by research subagents. This synthesis was written after reading them.
Items listed as not verified are repeated at the end.

## 1. Citation corrections versus the manuscript draft

| Ref | Draft citation | Verified |
|---|---|---|
| [4] AgentGrad | 2026 preprint | arXiv 2609.08572 v3; arXiv comment: accepted to **NeurIPS 2026** |
| [6] MASkills | Findings EMNLP 2026 | confirmed; code link only in the PDF (MIT) |
| [7] GRSE | 2026 preprint | arXiv 2610.27227, no venue |
| [1] MAST | NeurIPS 2025 | NeurIPS 2025 **Datasets & Benchmarks** track (per PDF footer) |
| [11] AEGIS | "…Error Generation and Identification…" | current title "…Error Generation and **Attribution**…", **ICLR 2026** poster; code + HF dataset MIT |
| [15] Meta-Harness | 2026 | **COLM 2026** (project page BibTeX); MIT code `stanford-iris-lab/meta-harness` @ 4302350 |
| [14] SwarmAgentic | arXiv | EMNLP 2025; code URL printed in the paper 404s, actual repo `yaoz720/SwarmAgenticCode` |
| [8] TRACE-MAS | 2026 preprint | arXiv 2611.23362 (17 Nov 2026), **no code found** |
| [2],[3],[5] | ICML 2026 | confirmed (PMLR v306) |

## 2. Element-by-element overlap

AgentKarma elements: (1) full-trace reading; (2) signed node **and edge** credit; (3) matched
counterfactual replay with no-op control and pair probes; (4) versioned, uncertainty-aware,
longitudinal ledger keeping critic-only and intervention-validated evidence apart; (5) ledger-driven
repair-budget allocation; (6) typed persistent patches with a regression gate.

| Work | (1) | (2) | (3) | (4) | (5) | (6) |
|---|---|---|---|---|---|---|
| BPD (ICML'26) | partial | **strong-partial**: signed edge scores back-propagated to agents | none | none | none | none (isolation only) |
| AgentGrad (NeurIPS'26) | partial | partial (nodes) | **strong-partial**: real hint replays, last agent first; no no-op, no pairs | none (stateless rounds) | partial | partial (prompts, validation gate) |
| TRUCE (ICML'26) | strong | partial | none | weak (within-round support counts) | partial | partial (prompt rules) |
| MASkills (EMNLP-F'26) | strong | partial | none (critic-imagined) | **partial**: textual momentum, no versions/uncertainty | partial | **strong** (skills, held-out val, rollback) |
| GRSE (arXiv'26) | strong | partial: signed agent-skill utility, "handoff error" type | partial (contrast of 4 rollouts, observational) | none | partial | strong (skills) |
| TRACE-MAS (arXiv'26) | partial | partial (events incl. messages) | partial (latent-space, no replay) | none | none | **none**: current-run recovery only |
| DoVer (2025/26) | strong | partial | **strong replay**, no no-op control | none | none | none (manual) |
| Meta-Harness (COLM'26) | **strong**: raw traces of every candidate | none | none | partial: raw, uncalibrated history | partial (implicit) | **strong** (untyped code edits, Pareto frontier) |
| SwarmAgentic (EMNLP'25) | partial | partial (agent vs structure flaws) | none | partial (in-run) | partial | partial (rewrites) |
| AEGIS (ICLR'26) | partial | partial (agent + MAST mode labels) | data generation only | none | none | none |
| MAST, ADAS, ALIGN | weak/none | none | none | none (ALIGN "reputation" = in-game gossip) | none | partial (ADAS redesign) |

**Verdict:** no audited work establishes the combination of (4) and (5). That is a cross-task,
component- and version-keyed ledger with uncertainty, keeping intervention-validated evidence separate
from critic-only evidence, and used to allocate a persistent repair budget. Elements (1), (2), (3) and
(6) each have strong precedent and **must not be claimed as novel**.

## 3. Novelty risks and the revised hypothesis

**Risk 1 (largest): Meta-Harness and its own ablation.** Its Table 3 reports that compressing history
(scores + summaries) did not help, while raw traces did (median 34.9 vs 50.0, text classification).
Our central claim (a compressed, calibrated ledger allocates repairs better than raw-history
search) runs directly against this published evidence. Reviewers will ask why the ledger is not just
one more file in Meta-Harness's filesystem.

**Risk 2: assembly from parts.** AgentKarma could be read as AgentGrad replay localization +
MASkills momentum/validation + BPD edge propagation. If the ledger does not beat stateless per-round
intervention at the same replay budget, the contribution reduces to bookkeeping.

**Risk 3: the priority rule is a UCB-style heuristic.** Prior work on bandit/BO allocation over agent
components was **not** audited. To do before writing the paper; it does not change the experiments.

**Revised, narrower primary hypothesis (H1′), proposed for preregistration at step 08:**
> Under a fixed Claude-token and worker-execution budget, over sequential repair rounds on
> *persistent* faults (including interface/edge faults and faults injected mid-stream), choosing the
> repair target from a version-aware ledger that separates intervention-validated from critic-only
> credit gives (a) higher held-out success per unit of optimization budget and (b) fewer
> rejected or regressing patches than (i) raw-history full-harness search (Meta-Harness-style B4)
> with the **same** traces and spend, (ii) stateless per-round intervention (AgentGrad-style), and
> (iii) critic-only credit (provisional-only ablation).

**Companion hypothesis (H2, no prior work measures it):** critic-only credit is miscalibrated relative
to replay-measured repair uplift, and the miscalibration is largest for edge/interface faults.

**Experiment additions forced by this audit** (to be added to the step 08 preregistration):
1. **B4+L ablation:** Meta-Harness-style search that also receives the ledger as a read-only file. This
   separates the value of the ledger's *information* from ledger-*driven allocation*. If B4+L ≈ B11 > B4, the
   claim becomes "the ledger is a useful artifact", not "ledger-driven allocation".
2. **Equal-spend matching** of B4 vs B11 by Claude input/output tokens *and* number of evaluated
   candidates. Meta-Harness reads ~10 MTok per iteration in the paper, which is infeasible here, so B4 will
   run with a capped reading budget. This is disclosed as an adaptation.
3. **Drift/stale condition (E7)** moved closer to the core: version reset only matters under
   non-stationarity, which single-task Meta-Harness benchmarks do not test.
4. GRSE's planted-harmful-skill protocol is reused as a template for AgentRepairBench sham/harmful variants.

## 4. Baseline feasibility on our resources (1× RTX 5000 Ada 32 GB, Qwen3-8B, ≤$100 Claude)

| ID | Method | Plan | Fidelity label |
|---|---|---|---|
| B4 | Meta-Harness | Re-implement its loop over our workspace (filesystem of code + scores + traces, Claude proposer); MIT reference code consulted | **adapted** (capped reading, our proposer API instead of Claude Code CLI) |
| B5 | AgentGrad | Official code is a DSPy/GEPA fork and already reports Qwen3-8B; port its hint-replay localization onto our runtime | **adapted** |
| B7 | MASkills / GRSE | MASkills official (MIT); GRSE official config needs 2× 27–31B GPUs, so it moves to Qwen3-8B; the GRSE repo contains a MASkills baseline | **adapted** |
| B8 | BPD | Official code (MIT); edge-score propagation + our patcher; original isolation reported separately | **adapted** + official-isolation variant |
| B6 | TRUCE | Feasible on non-judge tracks only; deferred (strongly desirable, not core) | — |
| B10 | TRACE-MAS / DoVer | TRACE-MAS has no code; DoVer MIT code is for Magentic-One. Different regime (online recovery), reported separately if at all | — |

## 5. Benchmark feasibility

- **HotpotQA:** the official CMU URLs did **not** resolve from this cluster. Fallback is the HF mirror
  `hotpotqa/hotpot_qa` (distractor config, CC BY-SA 4.0), converted to official JSON format. The
  official `hotpot_evaluate_v1.py` (Apache-2.0, commit 3635853) is vendored verbatim and needs `ujson`.
- **MARBLE database:** a near-ideal topology (100 tasks × exactly 5 agents, rule-based recall after LLM
  label extraction, chance ≈ 0.5). It **requires Docker Compose** (PostgreSQL 17 + Prometheus +
  exporters). On this node Docker is a podman shim and podman cannot run (no OCI runtime: `crun` not
  found). → Expected **BLOCKED on this node**; to be confirmed in step 03, with a separate Docker host as
  the only path. HotpotQA + AgentRepairBench remain the minimum per spec.

## 6. Not verified (carried forward)

- TRACE-MAS: whether the abstract's "60.2%" agrees with the Sec. 6.3 figure "28.0 pts".
- DoVer: exact rules for validated / refuted.
- AEGIS: project website 404; tail of the v6 appendix not read.
- ADAS, SwarmAgentic: latest commit hashes (GitHub API rate limit).
- Meta-Harness: late appendix not read; no dollar cost in the paper.
- MARBLE: vLLM route, `tool_choice="required"` with Qwen3, Docker-free operation all untested.
- Bandit/BO allocation literature: not audited (Risk 3).
