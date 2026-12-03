# Related-work audit, part A (7 papers)

Audit date: 2026-12-04. Every statement below comes from text read in this session: PMLR / ACL Anthology / arXiv abstract pages, the full paper PDFs (converted with `pdftotext` and read directly), and the GitHub REST API plus README for each repo. Nothing is described from memory. Section, equation and table numbers refer to the version listed under "URL(s) opened".

AgentKarma elements used for the overlap ratings:
(1) full temporal trace reading; (2) signed credit to nodes and inter-agent edges, separating originator, propagator and interface faults; (3) matched counterfactual replays (intervention vs no-op control, plus a 4-condition pair probe); (4) persistent, version-aware, uncertainty-carrying ledger across tasks that keeps critic-only and intervention-validated evidence apart; (5) ledger-driven allocation of a fixed repair budget; (6) typed persistent patches, validated on fresh tasks, kept only if they help without regressions.

---

## 1. BPD: Securing Multi-Agent Systems Against Corruptions via Node Contribution Backpropagation

**Citation as verified**
- Title: *Securing Multi-Agent Systems Against Corruptions via Node Contribution Backpropagation*
- Authors: Chengcan Wu, Zhixin Zhang, Mingqian Xu, Zeming Wei, Meng Sun (Peking University)
- Venue: ICML 2026, PMLR vol. 306, pp. 137594-137608
- URL(s) opened: https://proceedings.mlr.press/v306/wu26cc.html; PDF https://raw.githubusercontent.com/mlresearch/v306/main/assets/wu26cc/wu26cc.pdf (full text read); OpenReview link listed: https://openreview.net/forum?id=TphOLCDmKB (not opened)
- Status: **VERIFIED**. Title and authors match the citation we were given.

**Code**: https://github.com/ChengcanWu/BPD. MIT license. Latest commit `9e1619fedf6744a23264b4d27a2a4ab0aab7e53f` (2026-05-21, "Add files via upload"). Contains `run.py`, `config.yaml`, `mas/`. The README says it needs an OpenAI-compatible API (default `deepseek-chat`).

**What it actually does**
- Purpose: a per-query *defense* against corruption attacks, in which adversarial agents inject misleading content. It does not optimize or repair the system in a persistent way (§1, §3).
- §3.1: rebuilds the communication as a temporal DAG. Node A_t(i) is agent i at round t, and edges join consecutive rounds.
- §3.2: each edge gets a signed score g_ij ∈ {−1, 0, 1} (contradiction / low contribution / positive contribution). The score comes from **an LLM independent of the MAS** that compares sender message s_i with receiver output s_j (prompts in App. A.3).
- §3.3, Eqs. 2-7: signed backward propagation, described as a "signed, layer-wise PageRank". Terminal nodes are initialized to +1/−1 depending on whether that agent's answer matches the final answer. Scores are pushed backward through the row-normalized signed operator, averaged per agent (Eq. 9), and outliers by mean pairwise deviation ≥ ε are flagged (Eq. 10; ε = 1.5). Fig. 1 distinguishes the "malicious" agent from "infected" agents, which is close to our originator/propagator split.
- Repair (Eq. 11): **removes all outgoing edges of the flagged agents** for that query only. No prompts or skills are edited. Detection and repair run "per query rather than through a fixed trained classifier" (§1, §3.4).
- Cross-task history: **none**. Each query is analysed from scratch. The "dynamic graph" experiment (§4.4) changes topology and attacker over time, but BPD carries no state between queries.
- Counterfactual interventions: **none**. Edge signs are LLM judgments of agreement, not replays. Credit is computed over edges but reported and acted on at the node level.
- Setup (§4.1-4.2): MMLU subdomains (100 test items each), Alpaca, SAMSum, ChatDoctor. Backbones: GPT-4o and DeepSeek-V3. Topologies: Flat (5 agents) and Hierarchy (5 respondents + 2 evaluators). Five attack types (Harmful, Suboptimal, Reframing, Trigger, Modification). Baselines: G-Safeguard, AgentXposed, Challenger, Inspector. Reported results: over 90% detection, accuracy gains of 3-7%, and under 10% time overhead (§4.7).

**Overlap with AgentKarma**: (1) partial: a temporal message DAG, but only agreement edges, with no tool calls; (2) **strong-partial**: signed edge scores propagated to nodes, and a malicious-vs-infected distinction, but edges are never credited as fault loci in their own right; (3) none; (4) none; (5) none; (6) none, since its repair is transient edge pruning.

**Reproduction feasibility**: **official code, adaptable**. Any OpenAI-compatible endpoint works, so a vLLM-served Qwen3-8B can play the five agents, and Qwen3-8B or Claude Haiku can serve as the edge scorer. Scoring needs only short sentence pairs, so cost is low. The paper's numbers use GPT-4o / DeepSeek-V3 and will not transfer. It is most useful as a graph-scoring baseline for element (2), not for (4)-(6).

---

## 2. ALIGN: Talk, Judge, Cooperate: Gossip-Driven Indirect Reciprocity in Self-Interested LLM Agents

**Citation as verified**
- Title: *Talk, Judge, Cooperate: Gossip-Driven Indirect Reciprocity in Self-Interested LLM Agents*
- Authors: Shuhui Zhu, Yue Lin, Shriya Kaistha, Wenhao Li, Baoxiang Wang, Hongyuan Zha, Gillian K. Hadfield, Pascal Poupart
- Venue: ICML 2026, PMLR vol. 306, pp. 167337-167381
- URL(s) opened: https://proceedings.mlr.press/v306/zhu26ac.html; PDF https://raw.githubusercontent.com/mlresearch/v306/main/assets/zhu26ac/zhu26ac.pdf (method and experiment sections read)
- Status: **VERIFIED**

**Code**: https://github.com/shuhui-zhu/ALIGN. **No license file**: the GitHub API reports none, and the repo root holds only `README.md, conf, main.py, requirements.txt, scenarios`. Latest commit `7e858032b220c8fb523cbb2cbc94dc66bc918883` (2026-06-03, "Revise BibTex").

**What it actually does**
- Setting (§3): game theory with **self-interested** agents in social dilemmas: a repeated donation game with direct reciprocity disabled, an indirect-reciprocity game, a sequential investment game, and a transaction market (§5, App. D). Agents are not cooperating on a shared task.
- §4, ALIGN: after each interaction the witness (recipient) broadcasts **public gossip** with one of five tones (praising, neutral, mocking, complaint, criticism; Fig. 4, App. C prompts). Each agent has a gossip module and an action module. Both condition on private experience memory, the public gossip log, and optional equilibrium knowledge, and both include a reflection step whose output is written to memory.
- "Reputation" is **decentralized and implicit**: it lives in the accumulated gossip log and in each agent's memory within one game episode. There is no numeric ledger, no versioning, no uncertainty estimate, and nothing persists across tasks.
- Nothing is optimized: no prompt, skill or weight is edited. There is no credit assignment over a computation graph and no counterfactual intervention. Gossip is a judgment about another agent's action, so it is a pairwise signal, but it is not used to attribute faults to edges.
- Setup: 9 agents with T = 36 (donation game) and 5 agents with T = 10 (IR game) (App. D). Models: GPT-4o-mini, DeepSeek-V3.1 (chat and reasoner), Gemini 2.5 Flash-Lite, LLaMA 4 Maverick, o4-mini, Qwen3-235B-Instruct, Kimi-K2. Temperature 0, 5 seeds (§5). Metrics: discounted return, Gini coefficient, cooperation ratio, image score.
- Findings: gossip sustains indirect reciprocity and ostracizes malicious entrants. Reasoning models cooperate in an incentive-aligned way, while chat models over-cooperate (abstract, §5.1).

**Overlap with AgentKarma**: (1) none; (2) none; (3) none; (4) partial, but only in name: a reputation emerges over repeated interactions within one episode, held by peer agents, with no versions, uncertainty or evidence types; (5) none; (6) none. It is related only through the word "reputation". Cite it as social reputation among agents, which is not the same as an offline diagnostic ledger.

**Reproduction feasibility**: **adaptable but not useful**. The code is a game simulator that calls APIs. It could run with Qwen3-8B, but it is not a baseline for repair allocation. The missing license is a minor concern if we reuse any code.

---

## 3. AgentGrad: Intervention-guided Prompt Optimization for Multi-Agent Systems

**Citation as verified**
- Title: *AgentGrad: Intervention-guided Prompt Optimization for Multi-Agent Systems*
- Authors: Jaewon Chu, Jinwoo Seo, Jaewon Cho, Jeehye Na, Yunyang Xiong, Youngdae Kim, Hyunwoo J. Kim (Korea Univ., KAIST, Meta AI, UNIST)
- Venue: arXiv 2609.08572 (v1 2026-09-08; v3 2026-11-06). The arXiv comment reads "Accepted to NeurIPS 2026".
- URL(s) opened: https://arxiv.org/abs/2609.08572; https://arxiv.org/html/2609.08572 (first 100k characters); https://arxiv.org/pdf/2609.08572 (v3, read with pdftotext)
- Status: **VERIFIED**

**Code**: https://github.com/mlvlab/AgentGrad. MIT license, derived from `gepa-ai/gepa-artifact` and bundling a DSPy fork. Latest commit `59914362c70b20bca84ea3d3953e6ea12fe8cf56` (2026-12-03, "Add AgentGrad code for the main-table experiments"). The README documents only the **gpt-5-mini** main-table runs (`run_main_table.sh`, seeds 0-2, `OPENAI_API_KEY`).

**What it actually does**
- Edit space: **agent prompts only**, one prompt per agent/module, replaced per agent (§4.4, Alg. 1, Eq. 7). Topology, skills, tools and weights are not edited.
- §4.1, **sequential intervention**: for each training failure (reward < r_max), a hint built from the ground truth, output constraints and role context is appended to **one agent's prompt at a time, in reverse execution order** (last agent first). Cached upstream outputs are reused, and only the intervened agent and those downstream are re-run. The first agent whose intervention reaches r_max becomes that failure's target (Eq. 3). This frames credit as *sufficiency* ("an agent whose corrected behavior is sufficient to resolve a failure, rather than attributing responsibility").
- Counterfactuals: **yes, real re-execution**, but there is **no no-op/placebo control**. Table 7 compares against simultaneous intervention on all agents, not against an un-hinted rerun. There is no pairwise interaction probe. Failures unresolved after all agents are treated as hard cases and skipped for that round.
- §4.2-4.3: an LLM extracts a sample-level textual gradient from the original vs hinted output (Eq. 5). An aggregator LLM clusters each agent's gradients semantically and abstracts each cluster into a "generalized gradient" (Eq. 6), with a cyclic soft minimum cluster size.
- §4.4, acceptance: candidates are processed in decreasing minibatch size. A candidate must strictly improve reward on its own semantic minibatch and then strictly improve it on the validation set.
- Persistent history: **none** beyond the prompts themselves. The failure set is rebuilt every round, and there are no per-agent statistics, reputation or uncertainty. Attribution is to **nodes only**: no edges, messages or interfaces.
- Setup (§5.1): HotpotQA, HoVer, IFBench, PUPA (PAPILLON) using GEPA's DSPy multi-module programs (2-4 modules each, per the appendix prompt listings), plus MATH with the MACM multi-agent system. Backbones: **GPT-5-mini and Qwen3-8B**, each used as both task model and optimizer. Baselines: MIPROv2, TextGrad, GEPA. Results: +11.76 average with GPT-5-mini (79.51 vs 67.75), +9.67 average with Qwen3-8B, about 2.5x less wall-clock time and 21.8% lower cost than GEPA ($27.14 vs $34.73 average, Table 5). Sequential intervention resolves 76.2% of failures (Table 7).

**Overlap with AgentKarma**: (1) partial: it compares per-agent outputs, not the whole trace; (2) partial: node-level and unsigned, with no edges or originator/propagator split; (3) **strong-partial**: real replay-based localization with cached prefixes, but no no-op control and no pair probe; (4) none; (5) partial: per-failure target selection via intervention, but no budgeted allocation across components or rounds; (6) partial: prompt patches with minibatch-then-validation strict-improvement gating, prompts only.

**Reproduction feasibility**: **official code, adaptable to our setup, and the most directly comparable baseline**. The paper already reports Qwen3-8B as both task model and optimizer. Pointing the bundled DSPy at a vLLM Qwen3-8B endpoint should fit on one 32 GB GPU. The README does not document this; only gpt-5-mini is scripted. Using Qwen3-8B as optimizer costs no API money. Using Claude as optimizer to match our setup should fit in about $50 for one or two benchmarks, given the paper's ~$27 average with GPT-5-mini, though Claude pricing differs. The rollout budget is per-benchmark (B); check the config before running.

---

## 4. TRUCE: From Interaction Trajectories to Prompt Rules: Credit Assignment for Multi-Agent Prompt Optimization

**Citation as verified**
- Title: *From Interaction Trajectories to Prompt Rules: Credit Assignment for Multi-Agent Prompt Optimization*
- Authors: Bin Wu, Haoran Xu, Xiang Zhuang, Zonghao Chen, Zhu Li, Emine Yilmaz, Qiang Zhang (UCL, Zhejiang Univ., Shanghai AI Lab, Mingdu Tech)
- Venue: ICML 2026, PMLR vol. 306, pp. 137252-137271
- URL(s) opened: https://proceedings.mlr.press/v306/wu26bp.html; PDF https://raw.githubusercontent.com/mlresearch/v306/main/assets/wu26bp/wu26bp.pdf (§3-§6 and appendix excerpts read)
- Status: **VERIFIED**

**Code**: https://github.com/Bingo-W/TRUCE (the paper writes `bingo-w`, and GitHub canonicalizes it). MIT license. Latest commit `6428a6fc4dbca4f6e7fcebae493193c363accc8a` (2026-06-14, "Initial public release of TRUCE"). Built on MultiAgentBench/MARBLE, with `OPENAI_BASE_URL` / `TOGETHERAI_BASE_URL` configuration.

**What it actually does**
- Edit space: **prompt "policy units"**, which are natural-language behavioral rules inside each agent's prompt (§4.3). Edits are ADD / MODIFY / DELETE tuples (τ, s) (§4.4). Roles and interaction structure are explicitly kept fixed.
- §4.2, credit: the trajectory is split into protocol-level sub-trajectories (communication rounds or task-stage blocks). An LLM function Φ produces a **verbalized** credit signal c(k) for each sub-trajectory, saying whether it supported or hindered the outcome (Eq. 2). These signals are then mapped to the implicated rules. Credit is qualitative and textual, not a signed number.
- §4.5, aggregation: suggestions are pooled across the tasks in an iteration. **Support = frequency across tasks** (Eq. 4), and the top-k are kept (Eq. 5). There is no running per-rule statistic across iterations, no uncertainty, and no versioning. App. C frames aggregation as an "evidence-thresholded acceptance" with a convergence argument.
- Counterfactuals: none in the method. A post-hoc validation removes top-, random- or low-attributed sub-trajectories *from the credit-assignment input* and re-runs optimization (Table 5, Research domain). This is a check on the attribution analysis, not a replay of the MAS.
- Edges/messages: sub-trajectories include message exchanges, but credit is not assigned to edges or interfaces.
- Setup (§5): MultiAgentBench (Research, Coding, Database, Bargaining; task and coordination scores judged by GPT-4o) and the programming benchmarks HumanEval/-ET and MBPP/-ET with CodeSim. Executor/optimizer pairs: gpt-4o-mini / gpt-4o, and Qwen3-32B / Qwen3-235B-A22B. At most 5 rounds; train/val/test splits. Baselines: Original, Reflexion, DSPy (MIPROv2), TextGrad, MAPRO, HiveMind (Table 4). TRUCE beats them all, with the largest gains in coordination score.

**Overlap with AgentKarma**: (1) **strong**: it reads full interaction trajectories segment by segment; (2) partial: helps/hurts at the sub-trajectory level, textual, no edge credit; (3) none, since its intervention analysis only probes the attribution; (4) partial-weak: frequency support across tasks within one round, not persistent; (5) partial: top-k by support picks which edits to apply, not which component under a budget; (6) partial: localized rule-level prompt patches selected on validation.

**Reproduction feasibility**: **adaptable**. Official MIT code exists. MultiAgentBench needs a GPT-4o-class LLM judge, so swapping in Claude as judge and optimizer with a Qwen3-8B executor is feasible on a subset within $50, but judge calls dominate the cost. The CodeSim programming track uses pass@1 and needs no judge, so it is cheaper.

---

## 5. MASkills: Continual Skills Optimization for Multi-Agent LLM Systems

**Citation as verified**
- Title: *MASkills: Continual Skills Optimization for Multi-Agent LLM Systems*
- Authors: Huaiyuan Yao, Xiaoou Liu, Charles Fleming, Tianlong Chen, Hua Wei (Arizona State, Cisco Research, UNC)
- Venue: Findings of EMNLP 2026, pp. 30947-30957, DOI 10.18653/2026.findings-emnlp.1453
- URL(s) opened: https://aclanthology.org/2026.findings-emnlp.1453/; PDF https://aclanthology.org/2026.findings-emnlp.1453.pdf (§1-§5 read)
- Status: **VERIFIED**. The Anthology page lists no code link, but the PDF does.

**Code**: https://github.com/DaRL-GenAI/MASkills. MIT license. Latest commit `7b72f8b412a5b2143cedc6986261dd06fffe04c1` (2026-10-19, "Add one-command demo, default to the OpenAI API, restructure README"). Works with any OpenAI-compatible endpoint via `OPENAI_BASE_URL`, with `--model` and `--critic-model` flags.

**What it actually does**
- Edit space: per-agent **skill libraries** of SKILL.md, skill.yaml and resources, exposed as callable tools (§3, Eq. 1-2; §4.1). Operators: refinement (diff-style patch), induction (new skill from hard trajectories), consolidation (merge), pruning (§4.4, Eqs. 11-14).
- §4.2, credit: a centralized LLM critic gives natural-language credit to each *invoked* agent-skill pair "relative to the counterfactual where that skill had not been used" (Eq. 6), plus an agent-level residual credit (Eq. 7). This **counterfactual is imagined by the critic; nothing is replayed**.
- §4.3: textual edit directions are aggregated hierarchically across trajectories, skills, agents and topologies by LLM operators (Eqs. 8-9). **Momentum**: the edit step conditions on the current *and previous* aggregated edit directions G^(m), G^(m−1) (Eq. 10). These are "persistent historical edit directions" kept as **text**, with no numeric moments, uncertainty or version keys.
- Target selection: pruning removes skills with "persistently negative, redundant, unstable, or negligible" utility (Eq. 14). Induction is triggered by unresolved hard cases. There is no explicit budget or priority score.
- §4.4, validation and rollback: a candidate library for agent i is evaluated on held-out tasks with the other agents fixed, and accepted if J_val ≥ J_val(current) − δ (Eqs. 15-16). Otherwise it is rolled back.
- Edges: none. Aggregation runs across topologies, but credit attaches to agent-skill pairs only.
- Setup (§5.1): GPT-5.1 as optimizer/critic. Actors: GPT-4o-mini (HotpotQA, LoCoMo) and Qwen2.5-7B (GAIA). Benchmarks: HotpotQA (F1 76.3 vs best baseline 69.2), LoCoMo, GAIA (Table 1). Ablations remove skill credit, momentum, validation-rollback, and consolidation/pruning (Table 3). Topology robustness in Table 2.

**Overlap with AgentKarma**: (1) **strong**: the critic reads trajectories together with skill-invocation traces; (2) partial: per agent-skill credit (helped / redundant / failed), not edges, no originator/propagator split; (3) none, since its counterfactual is critic-imagined; (4) **partial**: this is the closest to a longitudinal record (textual momentum across cycles and "persistent" low-utility pruning), but it has no versioning, uncertainty or evidence-type separation; (5) partial: implicit choice of what to prune or induce, no budgeted priority; (6) **strong** for skills: typed operators with held-out validation and rollback.

**Reproduction feasibility**: **official code, adaptable**. Serve Qwen3-8B with vLLM as the actor and use Claude (or Qwen3-8B) as critic via an OpenAI-compatible gateway. HotpotQA is cheap. GAIA needs a search API (Perplexity Sonar or Tavily). GRSE's repo also ships a MASkills re-implementation (below), so one setup gives both baselines.

---

## 6. GRSE: Which Agent's Skill Should Change? Group-Relative Credit Assignment for Evolving Multi-Agent Teams

**Citation as verified**
- Title: *Which Agent's Skill Should Change? Group-Relative Credit Assignment for Evolving Multi-Agent Teams*
- Authors: Yanan Ma, Yang Wang, David Le, Chenhan Yuan, Yizheng Sun, Guangwei Zhang, Chenghao Xiao, Chenghua Lin, Imon Banerjee (Mayo Clinic, Univ. Manchester, Alibaba, SUFE)
- Venue: arXiv 2610.27227 (v1 2026-10-19). No venue is listed in the arXiv comments.
- URL(s) opened: https://arxiv.org/abs/2610.27227; https://arxiv.org/html/2610.27227 (first 100k characters); https://arxiv.org/pdf/2610.27227 (read with pdftotext)
- Status: **VERIFIED**. The model names "Qwen3.8-27B" and "Gemma-4-31B-it" are copied exactly as the paper and README write them.

**Code**: https://github.com/yananma1029/GRSE-Skills (linked in the PDF; the arXiv page has no paper-specific code link). MIT license. Latest commit `11173a95dfa34dbf485147adb95c35d6b17d69ab` (2026-10-19, "modify configure files"). The README serves all models locally with vLLM (Qwen3.8-27B as critic/optimizer and Gemma-4-31B as actor, each at `--tensor-parallel-size 2 --max-model-len 65536`). The repo also contains a `maskills/` baseline.

**What it actually does**
- Edit space: per-agent skill libraries, reusing MASkills' operators (refine, prune, consolidate, induce) on a fixed schedule: refine and induce every iteration, consolidate every 2nd, prune every 2nd/3rd. Library caps are 4 skills per agent (HotpotQA) and 8 (LoCoMo) (§3.4).
- §3.1, credit: **G = 4 full team rollouts per question under the same libraries**, with GRPO-style normalized advantages (Eqs. 1-2). The authors call the contrast "much like a counterfactual baseline", but it relies on natural sampling variation. **Nothing is intervened on or ablated per skill.**
- §3.2: a group-relative critic reads all G executions together, agent by agent, and emits per agent-skill credit (label helped / redundant / harmful / neutral, evidence, refinement, redundancy and conflict links, and a **signed utility u ∈ [−1, 1]**). It also emits structured failure analyses d = (agent, skill, failure type, failed- and successful-step references, explanation, correction, action). There are eight failure types, one of which is **"handoff error"**. Checks enforce that cited steps exist and match. A correction without a successful comparison is marked as a hypothesis.
- §3.3: credit is aggregated across questions (Eq. 4), and induction evidence is weighted by distinct supporting questions (Eq. 5). **There are no running or EMA statistics across iterations**; the library itself is the only persistent state. There is no edge-level score.
- Acceptance (Eqs. 7-8): a per-agent library swap is tested against the same pre-update team on a fixed validation set (H executions per question). It is accepted if the score is at least the current score minus δ (δ = 0.02 for HotpotQA, 0.03 for LoCoMo).
- Setup (§4.1): **two-agent sequential team** (retriever → reasoner). Actors: Qwen3.8-27B or Gemma-4-31B-it, with Qwen3.8-27B as critic and optimizer. Benchmarks: HotpotQA and LoCoMo. Five iterations from empty libraries. Main result: HotpotQA F1 83.7 vs MASkills 80.6 (Qwen). In the corrupted-library test (LoCoMo single-hop), GRSE assigns the correct sign to all 5 planted skills and recovers to 66.9 F1, while MASkills gets 3 of 5 and drops to 58.4.
- Text inconsistency: the abstract and §5.1/Table 2 say GRSE wins every LoCoMo category except **open-domain**, but the §6 Conclusion says "except multi-hop" and then names multi-hop as the largest gain. Table 2 supports "except open-domain".

**Overlap with AgentKarma**: (1) **strong**: the critic reads G full traces jointly, including handoffs; (2) partial: signed [−1, 1] utility per agent-skill pair, and "handoff error" is one of its failure types, but there is no edge credit or originator/propagator split; (3) partial: contrastive rollouts are a weak observational substitute for interventions, with no no-op control or pair probe; (4) none; (5) partial: aggregation and pruning by utility, no budget allocation; (6) **strong** for skills: per-agent validated swaps with a tolerance.

**Reproduction feasibility**: **adaptable**. The official configuration (two 27-31B models, TP = 2, 65k context) does not fit one 32 GB GPU. Replacing the actor with Qwen3-8B and the critic with Claude or Qwen3-8B is a config change through the URL environment variables. G = 4 multiplies rollout cost. Moderate HotpotQA subsets should fit the budget with Haiku as critic.

---

## 7. MAST: Why Do Multi-Agent LLM Systems Fail?

**Citation as verified**
- Title: *Why Do Multi-Agent LLM Systems Fail?*
- Authors: Mert Cemri, Melissa Z. Pan, Shuyi Yang, Lakshya A. Agrawal, Bhavya Chopra, Rishabh Tiwari, Kurt Keutzer, Aditya Parameswaran, Dan Klein, Kannan Ramchandran, Matei Zaharia, Joseph E. Gonzalez, Ion Stoica
- Venue: arXiv 2503.13657 (v1 2025-03-17, v3 2025-10-26). The v3 PDF footer says **NeurIPS 2025 Track on Datasets and Benchmarks**; the arXiv comments only say "ArXiv v3".
- URL(s) opened: https://arxiv.org/abs/2503.13657; https://arxiv.org/html/2503.13657 (first 100k characters); https://arxiv.org/pdf/2503.13657 (v3, App. H read)
- Status: **VERIFIED**

**Code**: https://github.com/multi-agent-systems-failure-taxonomy/MAST. **No license detected** by the GitHub API. Latest commit `a70542e541b2104ef8fcd785778179e173fb8d70` (2025-07-23, "Update README.md"). Contents: `traces/`, `taxonomy_definitions_examples/`, `llm_judge_pipeline.ipynb`, inter-annotator annotations. The paper also links the dataset https://huggingface.co/datasets/mcemri/MAST-Data (not opened) and `pip install agentdash`.

**What it actually does**
- A **diagnostic taxonomy and dataset**, not an optimizer. MAST has 14 failure modes in 3 categories: FC1 system design (FM-1.1 to 1.5), FC2 **inter-agent misalignment** (FM-2.1 conversation reset, 2.2 fail to ask for clarification, 2.3 task derailment, 2.4 information withholding, 2.5 ignored other agent's input, 2.6 reasoning-action mismatch), and FC3 task verification (FM-3.1 to 3.3).
- §3: built by grounded theory on 150 traces from 5 MAS, with Cohen's κ = 0.88. MAST-Data contains 1,642 annotated traces from 7 frameworks (MetaGPT, ChatDev, HyperAgent, AppWorld, AG2, Magentic-One, OpenManus).
- §3.3-3.4: LLM-as-judge annotator (OpenAI o1, few-shot): 94% accuracy and κ = 0.77 against humans, and κ = 0.79 on unseen MAS and benchmarks.
- Attribution: failure modes are labelled per trace and mapped to stages. There is **no per-agent or per-edge credit** (the paper points to Who&When for that).
- App. H interventions are **manual case studies**. AG2 MathChat on GSM-Plus: improved prompt vs new 3-role topology (GPT-4: 84.75 → 89.75 / 85.50; GPT-4o: 84.25 → 89.00 / 88.83). ChatDev: role-prompt fixes and a DAG→cyclic topology (ProgramDev-v0: 25.0 → 34.4 / 40.6; HumanEval: 89.6 → 90.3 / 91.5). The authors say these fixes help only partially.
- No persistent history, no counterfactual replay per diagnosis, no budgeted repair.

**Overlap with AgentKarma**: (1) partial: the judge reads full traces, but only to label failure modes; (2) none; (3) partial: hand-designed before/after interventions, not matched replays; (4) none, though MAST is a natural **failure-category key** for our ledger; (5) none; (6) partial: manual prompt and topology fixes, evaluated once.

**Reproduction feasibility**: **official artifacts (taxonomy, traces, judge notebook)**. Re-annotating our traces with Claude Haiku against the MAST definitions is cheap and needs no GPU. The missing license matters only if we redistribute their traces.

---

## Summary table (overlap per element)

| Paper | (1) trace reading | (2) signed node+edge credit | (3) matched counterfactual replays | (4) versioned longitudinal ledger | (5) ledger-driven budget allocation | (6) typed validated persistent patches | Repro on 1x32GB + Qwen3-8B + ~$50 |
|---|---|---|---|---|---|---|---|
| BPD (ICML'26) | partial | **strong-partial** (signed edges → node backprop) | none | none | none | none (per-query edge pruning) | official code, adaptable |
| ALIGN (ICML'26) | none | none | none | partial in name only (in-game gossip reputation) | none | none | adaptable, not useful |
| AgentGrad (NeurIPS'26) | partial | partial (nodes only, unsigned) | **strong-partial** (real hint replays, no no-op, no pair probe) | none | partial (per-failure target) | partial (prompts, strict val gate) | official, uses Qwen3-8B already |
| TRUCE (ICML'26) | **strong** | partial (textual, sub-trajectory) | none | partial-weak (within-round frequency) | partial (top-k support) | partial (rule-level prompt edits) | adaptable (LLM judge cost) |
| MASkills (EMNLP-F'26) | **strong** | partial (agent-skill, textual) | none (critic-imagined) | **partial** (textual momentum, no versions/uncertainty) | partial | **strong** (skills, val + rollback) | official, adaptable |
| GRSE (arXiv'26) | **strong** | partial (signed u∈[−1,1], "handoff error" type) | partial (G=4 contrast, observational) | none | partial | **strong** (skills, val swap) | adaptable (official config needs 2 GPUs × 27-31B) |
| MAST (NeurIPS D&B'25) | partial | none | partial (manual case studies) | none (taxonomy usable as key) | none | partial (manual) | official artifacts, cheap |

## Frank assessment

None of the seven papers establishes "a versioned, intervention-calibrated, longitudinal component+edge ledger used to allocate a persistent repair budget." Each covers a piece of it:
- **BPD**: signed edge-to-node propagation, but per query and without memory.
- **AgentGrad**: replay-based localization, but stateless across rounds, nodes only, and with no no-op control.
- **GRSE**: signed per-component utility from contrastive rollouts, plus a "handoff error" failure type.
- **MASkills**: the only cross-iteration memory (textual momentum of edit directions) plus validated, rollback-able typed skill patches.
- **TRUCE**: cross-task support counting.
- **MAST**: a failure-category vocabulary.

The biggest novelty risk is that a reviewer reads AgentKarma as "AgentGrad's intervention localization + MASkills' momentum/validation + BPD's edge propagation" with bookkeeping on top. If the ledger does not measurably beat a stateless per-round intervention scheme (AgentGrad-style) at the same replay budget, the central claim collapses into engineering. A second risk is that the priority rule (recurrence × (uplift + β·uncertainty) × reach / cost) is a UCB-style bandit heuristic. Prior work on bandit or Bayesian-optimization allocation over agent components was not part of this audit and should be checked in part B.

A narrower hypothesis still looks novel:
- Under a fixed repair-and-replay budget across sequential rounds, keeping **intervention-validated credit separate from critic-only credit, per component version (and per edge)**, allocates repairs better than (a) stateless per-round intervention (AgentGrad), (b) textual momentum (MASkills), and (c) contrastive critic credit (GRSE).
- "Better" means higher gain per accepted patch, fewer rejected or regressing patches, and faster recovery from a planted faulty component or interface. GRSE's corrupted-library protocol is a ready template for that last measure.
- A companion claim to test directly: critic-only credit is miscalibrated relative to replay uplift, and the miscalibration is worst for edge/interface faults. No paper here measures this.
