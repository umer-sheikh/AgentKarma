# Related-work audit, part B

Audit date: 2026-12-04. Every claim below comes from a page, PDF, repository file or API response opened in this session. Where something could not be opened or confirmed, it says so. Section numbers refer to the versions named in each entry.

How the papers were read: arXiv abstract pages and arXiv HTML (read by a fetch tool that summarises long pages, so section numbers come from those summaries). ADAS and SwarmAgentic were read with `pdftotext` on the arXiv PDFs. GitHub facts come from the GitHub REST API (`/repos`, `/commits`), shallow or blobless `git clone`, and `raw.githubusercontent.com`.

AgentKarma elements used in the overlap ratings:
(1) reads the full temporal trace; (2) signed node and edge credit with originator, propagator and interface roles; (3) matched counterfactual replays with a no-op control and a 4-condition pair probe; (4) a persistent, version-aware, calibrated reputation ledger; (5) ledger-driven choice of which component to repair under a budget; (6) typed persistent patches validated on fresh tasks with a regression gate.

---

## 1. TRACE-MAS

**Citation as verified**
- Title: *TRACE-MAS: Diagnosing and Repairing Collaboration Failures in Multi-Agent Systems*
- Authors: Zekai Chen, Yihan Sun, Xunkai Li, Xun Wu, Xinmo Jin, Yinlin Zhu, Haodong Lu, Xuaner Chen, Rong-Hua Li
- arXiv:2611.23362, v1, 17 Nov 2026 (cs.LG, cs.MA). No venue is listed.
- Opened: https://arxiv.org/abs/2611.23362 and https://arxiv.org/html/2611.23362 (all three chunks of the HTML).
- Status: **VERIFIED.** The ID, title and first author ("Chen et al.") match.

**Code / data:** There is no code link on the abstract page or in the paper text. The paper mentions only an "anonymized requirements.txt". **No public repository was found.**

**What it actually does**
- **Trace model (Sec. 2, A.1).** Each execution becomes a typed partial-order event graph. Its edges are messages, task dependencies and temporal order, built by fixed rules.
- **Learned "execution contract" (Sec. 5.2, A.2–A.4).** An attention encoder ("ExecFormer") conditions each event on its parents. A conditional Gaussian over the change in agent state, message and progress is fitted by NLL on **benign runs only**. A frozen all-MiniLM-L6-v2 sentence encoder embeds the text.
- **Detection (Sec. 5.3).** Each event gets a Mahalanobis violation score, thresholded at a benign quantile.
- **Attribution mechanism (Sec. 5.3, A.6).** Candidates are the flagged events and their ancestors. Each candidate is restored to its contract expectation, and the change is propagated downstream "without LLM calls" (Eq. 7). Candidates are scored by the hop-discounted drop in violations among their descendants, with a dependency/ordering penalty (Eq. 8). This is **counterfactual, but in the learned latent "contract space", not by re-running agents.** Re-executions in App. C.3 are described as "an offline validation" only (D.6).
- **Edit space (Sec. 5.4, A.7.1).** There are three operators: *state recovery* (rewrite agent state fields), *message correction* (regenerate or replace the outgoing payload with the trajectory LLM) and *dependency adjustment* (restore dropped dependencies or skipped roles). The chosen repair minimises residual violation over a K-step rollout, task loss and operator count (Eq. 9).
- **Persistence: the key question.** Repairs are applied to the **current trajectory**. Committing a repair "applies the edit to the logged fields" and re-executes the descendants of the attributed event, "leaving every event outside Desc(c*) untouched" (A.7). Sec. 6.4 "commits one repair at the attributed source" for post-alert recovery. Nothing in the paper stores repairs, reuses them on later tasks, or changes agent prompts or configurations permanently. The only cross-task artifact is the benign-trained contract and its threshold (recalibrated from held-out benign logs, Sec. 6.5). The Conclusion lists "adaptive contracts" as future work. **Answer: recovery of the current execution only. There are no enduring updates.**
- **Cross-task history:** none, apart from the trained contract. **Counterfactual interventions:** yes, but latent and simulated, not replayed. **Edge/message-level attribution:** yes. Events include messages, and a separate term covers dependency/ordering violations. **Target selection:** the argmax candidate event within one trajectory.
- **Benchmarks/models (Sec. 6.1, Table 8, App. C.2):** GSM8K, CSQA, HotPotQA, PoisonRAG and InjecAgent, using Chain, Star, Hierarchical and Dense templates. The backbone is Qwen2.5-7B-Instruct (GGUF). Baselines are safety guards (BlindGuard, G-Safeguard, A-Trust, AgentSafe, AcMAS). Reported results include Hit@1 of 86.7% on PoisonRAG and a 28.0-point average localisation gain over AcMAS (Sec. 6.3). The abstract states "60.2% improvement in root-cause localization", which is probably relative rather than absolute. I did not reconcile the two figures.
- **Framing:** this is largely a **security/anomaly** paper (attacks and injected corruptions), not reliability repair under a budget.

**Overlap with AgentKarma**
| Element | Rating | Note |
|---|---|---|
| (1) full trace | partial | Uses the whole event graph, but through a learned encoder rather than an LLM critic reading text |
| (2) node + edge credit | partial | Attributes events, including messages and dependencies, and scores the source by downstream violation drop (close to originator vs propagated). Scores are unsigned, with no explicit interface role |
| (3) counterfactual replay | partial | Restoration is counterfactual in latent space. There are no real matched replays, no no-op control and no pair probe |
| (4) persistent ledger | none | — |
| (5) repair allocation | none | Picks within a single trajectory |
| (6) persistent typed patches | none (persistence) / partial (typed operators) | Typed run-time operators that are not persisted |

**Reproduction feasibility (one 32 GB GPU, Qwen3-8B, ~$50 Claude):** Medium-low. With no code, the encoder, Gaussian contract, attribution and rollout must be re-implemented from equations. The compute is small: a 7–8B backbone plus a small encoder, with no LLM calls for attribution. The main cost is engineering time. A cheap proxy baseline is "latent-free TRACE-style": a per-trajectory, one-shot repair with no persistence. That captures the comparison that matters to us, which is run-time repair versus persistent repair.

---

## 2. DoVer

**Citation as verified**
- Title: *DoVer: Intervention-Driven Auto Debugging for LLM Multi-Agent Systems*
- Authors: Ming Ma, Jue Zhang, Fangkai Yang, Yu Kang, Qingwei Lin, Saravan Rajmohan, Dongmei Zhang
- arXiv:2512.06749, v1 7 Dec 2025, v3 31 Jan 2026 (cs.AI, cs.SE). No venue is listed. The project page BibTeX is `@misc`.
- Opened: https://arxiv.org/abs/2512.06749, https://arxiv.org/html/2512.06749 (both chunks), https://aka.ms/DoVer (which redirects to https://mbjinx.github.io/DoVer_Web/), and https://github.com/microsoft/ACV/tree/main/misc/DoVer
- Status: **VERIFIED.**

**Code / data:** https://github.com/microsoft/ACV/tree/main/misc/DoVer
- The `microsoft/ACV` repo is licensed **MIT** (GitHub API).
- Last commit touching `misc/DoVer`: `1e43ea686b39` on 2026-01-28. Repo HEAD: `994ac15db6ff` on 2026-04-20.
- The code is built on AutoGen AgentChat, AGDebugger and Magentic-One, and includes an AG2 checkpoint/replay add-on. It needs Azure OpenAI for some steps.
- Scenario specs live under `Agents_Failure_Attribution/` (including `Who&When/Hand-Crafted`).

**What it actually does**
- **Trial segmentation (Sec. 4.1).** An LLM reads the full session log and cuts it at planning steps. Each trial is one plan plus the execution that follows it.
- **Hypothesis generation (Sec. 4.1).** For each trial, an LLM proposes a hypothesis (agent, failure step, rationale), adapted from the "All-at-Once" attribution prompt. Precision is not required, because interventions test the hypotheses.
- **Edit space (Sec. 4.1, 5.1).** Edits are made at the orchestrator's messaging layer: (i) modified instructions to sub-agents (clarify intent, fix arguments, add context) and (ii) plan updates (reorder, decompose or replace). Sub-agent code and tools are not changed by the pipeline.
- **Counterfactual intervention:** yes, and real. "The system is then re-executed from the intervention point onward." The prefix is preserved via checkpointing. Each intervention is run 3 times for stochasticity. **No unintervened (no-op) control rerun is described**, and there are no interaction or pair probes.
- **Outcome measure:** whether the trial flips to success, plus LLM-judged milestone progress (GPT-5 judge). Hypotheses are marked validated, refuted or inconclusive by an LLM outcome classifier (App. Figs. 10–11). Explicit decision rules are not given in the text I read.
- **Attribution granularity:** agent plus step. The paper argues that single-agent, single-step attribution is often ill-posed when there is inter-agent misalignment. Messages are handled only indirectly, as the object being edited, not as a separate credit target.
- **Persistence: none.** Each intervention "creates one new trace". There is no memory store, no automatic prompt or system patch, and no cross-task carry-over. The only lasting fixes were **manual**: the authors added a scroll tool and PDF handling to WebSurfer (Sec. 5.5). Automated sub-agent improvement is listed as future work.
- **Benchmarks/models (Table 2–4):**
  - Setup: Magentic-One on WW-AssistantBench, WW-GAIA and GAIA-L1, plus AG2 MathChat on GSMPlus (214 failed of 2,400). GPT-4o was used for the traces and interventions.
  - Recovery rates: 17.6% / 17.6% / 27.5% / 49.0% of failed trials.
  - Validated hypotheses: 15.3–34.9%.
  - **Qwen3-8B as the intervention model: 11.3% (14.3% with 3-shot)**; Qwen3-32B: 16.9%.

**Overlap with AgentKarma**
| Element | Rating | Note |
|---|---|---|
| (1) full trace | strong | An LLM reads and segments the full log |
| (2) node + edge credit | partial | Unsigned agent+step hypotheses. No edge or interface credit, and no originator/propagator split |
| (3) counterfactual replay | strong (core), partial (controls) | Real replay from a checkpoint with 3 repeats. No no-op control and no pair probe |
| (4) persistent ledger | none | — |
| (5) repair allocation | none | — |
| (6) persistent typed patches | none | Only manual fixes, outside the method |

**Reproduction feasibility:** Medium. The code is MIT, but it is tied to Magentic-One/AutoGen and Azure OpenAI. For AgentKarma, the practical baseline is to **re-implement the loop on our own 5-agent harness**: Claude segments and hypothesises, then we checkpoint and replay with a message or plan edit, 3 seeds each. Our harness already needs replay for element (3), so the marginal cost is small. Claude cost is one hypothesis call plus one intervention call per failed trial, which fits $50 for a few hundred failures. The paper's own Qwen3-8B numbers show an 8B model is weak as the *intervener*, which supports using Claude offline.

---

## 3. Meta-Harness

**Citation as verified**
- Title: *Meta-Harness: End-to-End Optimization of Model Harnesses*
- Authors: Yoonho Lee, Roshen Nair, Qizheng Zhang, Kangwook Lee, Omar Khattab, Chelsea Finn
- arXiv:2603.28052, v1 30 Mar 2026. The project page BibTeX lists **COLM 2026**.
- Opened: https://arxiv.org/abs/2603.28052, https://arxiv.org/html/2603.28052 (first 100k chars), https://yoonholee.com/meta-harness/, https://github.com/stanford-iris-lab/meta-harness (README, ONBOARDING.md, `reference_examples/text_classification/{meta_harness.py, config.yaml, claude_wrapper.py, .claude/skills/meta-harness/SKILL.md}`)
- Status: **VERIFIED.** The paper's last ~13k characters (late appendix) were not read.

**Code / data:** https://github.com/stanford-iris-lab/meta-harness
- License **MIT**. HEAD `430235011563837090d9c608f8ab4a72dc053de4` on 2026-11-29 (26 commits per the GitHub page).
- The TerminalBench-2 harness artifact is in a separate repo: https://github.com/stanford-iris-lab/meta-harness-tbench2-artifact
- The README warns that the cleaned-up release has only been checked to run.

**What it actually does**
- **Search loop (Sec. 3, Alg. 1).** Initialise a population and a filesystem. Each iteration: the proposer inspects the filesystem, proposes *k* harnesses, each is checked for interface validity, and the valid ones are evaluated on a **search set**.
  - There is **no parent-selection rule**: the proposer may build on any prior candidate. A Pareto frontier is kept, and the final test is run on the frontier.
  - Run sizes: text classification 20 iterations × 2 candidates (Sec. 4.1); math 40 iterations giving 109 candidates (Sec. 4.2); "roughly 60 harnesses over 20 iterations" is called typical (Sec. 3).
  - Discrepancy: the reference `SKILL.md` in the repo instead mandates "exactly 3 candidates per iteration".
- **What the proposer sees (Sec. 3, App. A, Table 8).** A filesystem with, **for every prior candidate**:
  - source code;
  - evaluation scores;
  - **raw execution traces**: prompts, tool calls, model outputs, state updates.

  It reads them with terminal tools ("grep and cat rather than ingesting it as a single prompt"). In TerminalBench-2 it read a median of 82 files per iteration: about 41% source, 40% traces, 6% scores, 13% other. The paper cites up to 10 MTok of diagnostic information per evaluation and lists 10.0 MTok per iteration in Table 1. **Test results are never visible.**

  In the repo's reference example, the state files are:
  - `evolution_summary.jsonl`: one row per candidate (hypothesis, axis, components, scores);
  - `frontier_val.json`;
  - `config.yaml`;
  - per-candidate `logs/<dataset>/<agent>/<model>/log.jsonl` traces;
  - per-iteration post-eval "reports" (≤30 lines each) that the proposer writes itself.
- **Proposer:** Claude Code with Opus 4.6 (paper). The repo calls `claude_wrapper.run(..., model="opus", skills=[meta-harness skill])` with `--dangerously-skip-permissions` and logs `cost_usd` per session. The skill requires falsifiable hypotheses, a mandatory prototyping step and "anti-parameter-tuning" rules.
- **Edit space (Sec. 3, App. B).** A single-file Python harness: prompting, retrieval, memory and orchestration, up to "full program rewrites". In the text-classification example, candidates implement a `MemorySystem` interface (`predict`, `learn_from_batch`, `get_state`, `set_state`).
- **Attribution mechanism:** none explicit. The proposer does free-form causal reasoning over raw traces. There is no per-component credit, no counterfactual component tests and no edge credit.
- **Persistent cross-task history:** yes, but **raw and uncalibrated**: the full filesystem of all candidates. It is not keyed by component or version and carries no uncertainty.
- **Key ablation (Sec. 4.1, Table 3), median / best accuracy:**
  - scores only: 34.6 / 41.3
  - scores + summary: 34.9 / 38.7
  - full traces: **50.0 / 56.7**

  The authors conclude: "Access to raw execution traces is the key ingredient".
- **Benchmarks/models:**
  - Online text classification (LawBench, Symptom2Disease, USPTO-50k), GPT-OSS-120B: 48.6%, +7.7 over ACE, using 11.4K vs 50.8K context.
  - Retrieval-augmented IMO-level math: search with GPT-OSS-20B; +4.7 average over five held-out models.
  - TerminalBench-2: 76.4% with Opus 4.6, 37.6% with Haiku 4.5.
  - Text-optimizer baselines: Best-of-N, OpenEvolve, TTT-Discover, GEPA.
  - No dollar cost is reported. A run "completes in a few hours".

**Replicating it as a baseline (practical spec)**
1. Wrap our 5-agent system as an editable harness directory: prompts, skills, memory policy, tool adapters and message contracts as files. These are the same surfaces as our typed patches, so the edit space matches.
2. After each evaluation, write `candidates/<id>/{code/, scores.json, traces/*.jsonl}` plus `evolution_summary.jsonl` and `frontier.json`. Give the proposer (Claude Code, headless) read access to all of it and a skill file adapted from `SKILL.md`. Hide the test split.
3. Run the same search/validation split, the same number of evaluated candidates and the **same Claude spend** as AgentKarma. Report Pareto-frontier test results.
4. Fairness: Meta-Harness edits whole files freely, whereas AgentKarma issues typed patches. Either allow both the same edit surfaces, or report both "free" and "typed-only" Meta-Harness.
5. **Cost risk:** the paper's ~10 MTok of reading per iteration with an Opus-class proposer will not fit a ~$50 budget at the paper's iteration counts. Cap the iterations, use a cheaper proposer model for both methods, and read `cost_usd` from the wrapper logs. Check current model pricing before fixing the budget; I did not verify prices here.

**Overlap with AgentKarma**
| Element | Rating | Note |
|---|---|---|
| (1) full trace | strong | Raw traces of all prior candidates |
| (2) node + edge credit | none | Implicit at most |
| (3) counterfactual replay | none | Whole-candidate evaluation only |
| (4) persistent ledger | partial | Persistent raw history. Not calibrated, keyed, versioned, or split into critic vs validated evidence |
| (5) repair allocation | partial | The proposer implicitly chooses what to change. No explicit allocation policy |
| (6) persistent typed patches | strong | Persistent code edits, search-set validation, Pareto frontier. Untyped |

**Reproduction feasibility:** High for the loop, since the code is MIT and Claude Code-based, and the Qwen3-8B inner loop runs on our GPU. The binding constraint is proposer token spend (see above).

---

## 4. AEGIS

**Citation as verified**
- Current title (v6, revised 27 Apr 2026): *Aegis: Automated Error Generation and **Attribution** for Multi-Agent Systems*. The v1 title was *AEGIS: Automated Error Generation and **Identification** for Multi-Agent Systems*, which is the title we were given. Same arXiv ID.
- Authors: Fanqi Kong, Ruijie Zhang, Huaxiao Yin, Guibin Zhang, Xiaofei Zhang, Ziang Chen, Zhaowei Zhang, Xiaoyuan Zhang, Song-Chun Zhu, Xue Feng.
- Venue: **ICLR 2026 poster**, confirmed at https://iclr.cc/virtual/2026/poster/10006419.
- Opened: https://arxiv.org/abs/2509.14295, https://arxiv.org/abs/2509.14295v1, https://arxiv.org/html/2509.14295v6 (two of three chunks), https://huggingface.co/datasets/Fancylalala/AEGIS, https://github.com/kfq20/AEGIS, and the raw source of `aegis_core/agent_systems/fm_macnet_wrapper.py` and `aegis_core/malicious_factory/fm_malicious_system.py`.
- The project site linked from arXiv (https://kfq20.github.io/Aegis-Website/) returned **404**.
- Status: **VERIFIED.** Cite it with the current "Attribution" title.

**Code / data**
- Code: https://github.com/kfq20/AEGIS, license **MIT**. HEAD `18fecc5641235a67299cd832632839c9c80244d6` on 2026-08-17 ("Fix faulty_agents label errors in AEGIS dataset").
- Data: https://huggingface.co/datasets/Fancylalala/AEGIS, license **MIT** per the dataset card.
  - 9,533 rows, about 232 MB, JSON auto-converted to Parquet.
  - Splits: train 7.15k, validation 1.79k, test 600.
  - The paper PDF is CC BY 4.0 (arXiv header).
- **Label format (dataset card):**
  - `id`
  - `metadata{framework, benchmark, model, num_agents, num_injected_agents, task_type}`
  - `input{query, conversation_history:[{step, agent_name, content}]}`
  - `output{faulty_agents:[{agent_name, error_type ("FM-x.y", MAST code), injection_strategy}]}`
  - `ground_truth{correct_answer, injected_agents:[{..., malicious_action_description}]}`
- **Labels are at agent and error-mode level. There is no step label and no edge/message label.** The model output format is the same `faulty_agents` JSON (paper appendix).

**What it actually does**
- **Generation (Sec. 3).** Start from **successful** runs. An LLM "manipulator" picks Prompt Injection ("altering the agent's input state before action") or Response Corruption ("substituting faulty actions"). A trajectory is kept "only if the intervention induces a system failure". The label is "known by construction".
- **Taxonomy:** the 14 MAST failure modes (Cemri et al. 2025) in three groups: specification, inter-agent misalignment, task verification.
- **Persistent executable mutation, or one-off corruption? (verified in code).** `fm_macnet_wrapper.run_with_injection` **monkey-patches the system's `call_llm` for the duration of one run**. **Every** LLM call by the target node in that run is intercepted:
  - Prompt Injection: the prompt is LLM-rewritten, then the real model is called.
  - Response Corruption: the real response is LLM-corrupted.

  The rest of the MAS then **runs live** on the corrupted outputs, so propagation is real. The patch is removed after the run ("Original `call_llm` method restored"). Each corruption is freshly generated by the manipulator LLM per call. So the fault is **live, run-scoped and stochastic**. It is not a one-shot edit of a logged output, but also **not a persistent, reusable, deterministic component mutation**: no fixed bad prompt or broken tool adapter carries across tasks. The released dataset holds only the resulting conversations, so it is not replayable.
- **Frameworks/tasks:** MacNet, DyLAN, LLM Debate, AgentVerse, Magentic-One and SmolAgents, on MATH, GSM8K, HumanEval, SciBench, MMLU-Pro and GAIA. The total is 24,843 error instances.
- **Learning:** SFT, GRPO with a hierarchical reward, and Disentangled Contrastive Learning, on Qwen2.5-7B/14B and Qwen3-8B (verl). Aegis-SFT scores 26.51 on average vs 13.99 for its base and 20.24 for o3. It is also evaluated out-of-distribution on Who&When.
- Persistent history: none. Counterfactual interventions: used only for **data generation** (clean vs injected pairs), not for diagnosis. Edge attribution: no. Target selection: N/A.

**Overlap with AgentKarma**
| Element | Rating | Note |
|---|---|---|
| (1) full trace | partial | A trained attributor reads the serialized log |
| (2) node + edge credit | partial | Faulty agent plus error mode. Unsigned, no edges, no propagator role |
| (3) counterfactual replay | partial | Clean vs injected pairs exist by construction, but are not used to test diagnoses |
| (4) persistent ledger | none | — |
| (5) repair allocation | none | — |
| (6) persistent typed patches | none | No repair at all |

**Reproduction feasibility / use for us:** High as a resource.
- The dataset (MIT) can calibrate or train the critic for element (2) at agent level, for example by scoring how well Claude's credit ranks AEGIS's injected agents.
- For element (4), we need **persistent** faults (for example a fixed corrupted system prompt or a broken tool adapter for component *c* version *v*) so that a ledger has something to accumulate. AEGIS's monkey-patch wrapper is a usable template, but we must freeze the mutation (generate it once, then reuse it deterministically) rather than regenerate it per call.
- Qwen3-8B SFT on AEGIS fits one 32 GB GPU with LoRA.

---

## 5. ADAS (Automated Design of Agentic Systems)

**Citation as verified**
- Title: *Automated Design of Agentic Systems*. Authors: Shengran Hu, Cong Lu, Jeff Clune.
- **ICLR 2025** ("Published as a conference paper at ICLR 2025" in the PDF). arXiv:2408.08435 v1 15 Aug 2024, v2 2 Mar 2025.
- Opened: https://arxiv.org/abs/2408.08435, the arXiv PDF (full text via pdftotext), https://github.com/ShengranHu/ADAS
- Status: **VERIFIED.**

**Code / data:** https://github.com/ShengranHu/ADAS, license **Apache-2.0** (GitHub page), 17 commits. **The latest commit hash and date were not retrieved** because the GitHub API was rate-limited at that point. It is OpenAI-API only (`OPENAI_API_KEY`). Domain folders: `_arc`, `_drop`, `_gpqa`, `_mgsm`, `_mmlu`, `_transfer_math`.

**What it actually does**
- **Search space (Sec. 2–3, App. C):** the agent is a Python `forward()` function over a <100-line framework (FM query APIs, prompt formatting). Prompts, tool use and workflows can all change.
- **Meta Agent Search (Sec. 3, App. H):**
  1. Seed the archive with baselines (CoT, Self-Refine, etc.).
  2. The meta agent writes a description and code for a new agent, followed by two self-reflection steps for novelty.
  3. Evaluate on validation data, with up to 5 self-fix rounds on errors.
  4. Add the agent "to the archive along with its evaluation metrics".
- **What the meta agent sees:** the main prompt includes "[Framework Code]" and "[Discovered Agent Archive]". The archive holds **code plus metrics, not execution traces**. The paper itself calls the "naive evaluation function" expensive and says it "overlooks valuable information" (App. J / Sec. 6).
- Attribution: none. Counterfactual: none. Edge credit: none. Persistent history: an archive of whole designs plus scores, within one search run per domain.
- **Benchmarks/models:** ARC (25 iterations), DROP, MGSM, MMLU and GPQA (30 iterations). GPT-4 (gpt-4o-2024-05-13) is the meta agent; gpt-3.5-turbo-0125 evaluates; the median and 95% bootstrap CI on held-out tests are reported. Agents transfer to Claude-Haiku, GPT-4 and Claude-Sonnet.
- **Cost (App. J):** about $500 per ARC run and about $300 per reasoning-domain run, mostly from evaluation calls.

**Overlap with AgentKarma**
| Element | Rating | Note |
|---|---|---|
| (1) full trace | none | Only scores and code |
| (2) node + edge credit | none | — |
| (3) counterfactual replay | none | — |
| (4) persistent ledger | partial | Archive of designs plus metrics |
| (5) repair allocation | none | — |
| (6) persistent typed patches | partial | Whole-agent redesigns validated on a validation set. No typed patches and no regression gate |

**Reproduction feasibility:** High. Evaluation calls go to local Qwen3-8B through an OpenAI-compatible base URL, which needs a small client change because the repo is OpenAI-only. Meta-agent calls go to Claude at about 25–30 iterations × a few calls each, which fits $50. The catch is that ADAS designs **single-system code from scratch**, so it must be constrained to editing our fixed 5-agent system to be comparable.

---

## 6. SwarmAgentic

**Citation as verified**
- Title: *SwarmAgentic: Towards Fully Automated Agentic System Generation via Swarm Intelligence*
- Authors: Yao Zhang, Chenyang Lin, Shijie Tang, Haokun Chen, Shijie Zhou, Yunpu Ma, Volker Tresp ("Zhang et al." matches).
- **EMNLP 2025 (main)**, pp. 1778–1818, DOI 10.18653/v1/2025.emnlp-main.93. arXiv:2506.15672 v1, 18 Jun 2025.
- Opened: https://arxiv.org/abs/2506.15672, the arXiv PDF (pdftotext), https://aclanthology.org/2025.emnlp-main.93, https://yaoz720.github.io/SwarmAgentic/ (which redirects to https://yaozhang.ai/swarmagentic/), and https://github.com/yaoz720/SwarmAgenticCode
- Status: **VERIFIED.**

**Code / data:** The code URL printed in the paper, `github.com/SwarmAgentic`, **returns 404**. The real repo, linked from the project page, is https://github.com/yaoz720/SwarmAgenticCode: license **Apache-2.0**, **2 commits**, 152 stars. The latest commit date was not visible and was not retrieved (API rate-limited). It uses OpenAI with `gpt-4o-mini` as the default for `--model` and `--eval_model`. The README warns that it executes untrusted model-generated code.

**What it actually does**
- **Particle (Sec. 4.1):** a whole agentic system (agent set plus collaboration structure) written in structured natural language. Particles are initialised at low, medium and high temperature for diversity.
- **Flaw identification (Sec. 4.2):** an LLM analyses the error set *E_i* produced by the objective function and the current system, and outputs flaws in two categories:
  - **agent flaws**: missing, redundant, or ambiguous policies;
  - **collaborative-structure flaws**: missing or redundant steps, incomplete context, misaligned outcomes that "propagate errors to subsequent steps".
- **Failure-aware velocity update (Sec. 4.3):** combines (a) **failure-driven adjustments**, a memory of past update plans that did not improve performance, so the LLM "detects persistent flaws and ineffective corrections"; (b) personal-best guidance; and (c) global-best guidance. The position update then rewrites the system text.
- **Settings (Sec. 5):** 5 particles × 10 iterations, GPT-4o-mini-0718 as optimizer, and executors GPT-3.5, GPT-4o and Claude. Tasks: TravelPlanner, Natural Plan (Trip, Meeting, Calendar), Creative Writing and MGSM. It reports +261.8% relative to ADAS on TravelPlanner. Ablations: removing failure-driven adjustment hurts most (Table 5).
- Counterfactual replays: no. Signed credit: no. Persistent cross-task ledger: no. Memory is limited to one search run (pbest/gbest plus failed-update history). Edge-level: **partially**, through the agent vs collaboration-structure flaw split. Target selection: LLM-chosen from flaws.

**Overlap with AgentKarma**
| Element | Rating | Note |
|---|---|---|
| (1) full trace | partial | LLM analysis of execution failures (error sets) |
| (2) node + edge credit | partial | Agent flaws vs collaboration-structure flaws ≈ node vs edge. Unsigned, no originator/propagator split |
| (3) counterfactual replay | none | — |
| (4) persistent ledger | partial | Failed-update memory and personal/global bests within a search run. Not calibrated or versioned |
| (5) repair allocation | partial | Flaws steer updates, but there is no explicit budgeted allocation |
| (6) persistent typed patches | partial | Whole-system text rewrites scored each iteration. Untyped, no regression gate |

**Reproduction feasibility:** Medium. The code is small (2 commits) and needs an OpenAI-compatible client pointed at vLLM for execution. The optimizer could be Claude, or kept on Qwen3-8B for parity. Generating systems from scratch conflicts with our fixed 5-agent design, so a fair comparison restricts the search to rewriting our five agents' prompts and the message structure. Optimizer calls (5 × 10 × a few) are cheap.

---

## 7. MARBLE / MultiAgentBench

**Citation as verified**
- Title: *MultiAgentBench: Evaluating the Collaboration and Competition of LLM agents*
- Authors: Kunlun Zhu, Hongyi Du, Zhaochen Hong, Xiaocheng Yang, Shuyi Guo, Zhe Wang, Zhenhailong Wang, Cheng Qian, Xiangru Tang, Heng Ji, Jiaxuan You.
- ACL 2025 (Long), pp. 8580–8622, DOI 10.18653/v1/2025.acl-long.421. arXiv:2503.01935 per the repo BibTeX.
- Opened: https://aclanthology.org/2025.acl-long.421/ and https://github.com/ulab-uiuc/MARBLE. A blobless clone was inspected: README, LICENSE, `.env.template`, `scripts/database/readme.md`, `scripts/run_benchmark.py`, `marble/llms/model_prompting.py`, `marble/evaluator/evaluator.py`, `marble/engine/engine.py`, `marble/agent/base_agent.py`, `multiagentbench/*/*.jsonl`.
- Status: **VERIFIED.**

**Code / data:** https://github.com/ulab-uiuc/MARBLE
- License **MIT** ("Copyright (c) 2024 Haofei Yu").
- **Latest commit `eae9f15e5b9f1e808f8ff61800b129d5538c1b47`, 2026-11-16**: "Fix reported bugs and make MultiAgentBench runnable out of the box (#247)".
- Task data ships in the repo under `multiagentbench/{research,bargaining,coding,database,minecraft}/*_main.jsonl`, **100 tasks each (500 total)**. Werewolf has its own entry point.

**What it actually does (paper abstract + repo)**
- It benchmarks LLM multi-agent collaboration and competition across scenarios. It reports task scores plus **milestone-based KPIs**, LLM-judged planning and communication scores (1–5), and compares star, chain, tree and graph protocols and planning strategies.
- It is a benchmark and framework only. It has no attribution, counterfactuals, ledger or repair. The per-agent `agent_kpis` (milestone contributions) are the closest thing to per-agent credit.

**Overlap with AgentKarma:** none on (1)–(6) as a method. It is a **candidate testbed**.

**Integration notes**
- **Database scenario: yes.**
  - `multiagentbench/database/database_main.jsonl` holds **100 tasks, each with exactly 5 agents** in a fully connected "collaborate with" graph. That matches our 5-agent design.
  - Each agent's profile assigns it one candidate root cause (INSERT_LARGE_DATA, LOCK_CONTENTION, VACUUM, REDUNDANT_INDEX, FETCH_LARGE_DATA).
  - Agents query a live PostgreSQL (`pg_stat_activity`, `pg_locks`, `pg_stat_statements`, ...). The environment is based on DB-GPT.
  - Gold anomaly sets: 10 combinations × 10 tasks each. 50 tasks have 1 gold cause (`number_of_labels_pred=2`) and 50 have 2 gold causes (`number_of_labels_pred=3`).
- **Evaluator (database):** hybrid.
  - An **LLM judge** (the `--eval_model`, which defaults to the agents' model) extracts `pred_num` labels from the free-text final answer.
  - A **rule** then computes `accuracy = |gold ∩ predicted_labels| / |gold|` (`evaluator.evaluate_task_db`).
  - Other scenarios: research and bargaining are LLM-judge scored; coding uses an LLM code-quality judge; minecraft uses a block hit rate. Planning, communication and KPI scores are LLM-judged in all scenarios.
- **Gotchas (database):**
  1. The metric is **recall-like and the model must name 2 or 3 labels from 5**. Uniform guessing gives an expected score of 0.4 (1-gold tasks) or 0.6 (2-gold tasks), about **0.5 overall**, so report against this chance level.
  2. The task text lists extra labels that never occur as gold (MISSING_INDEXES, POOR_JOIN_PERFORMANCE, CPU_CONTENTION), and says "only two" even on 3-prediction tasks.
  3. Use a fixed, stronger judge (`--eval_model`) rather than the default self-judging, and freeze it across all conditions.
  4. **Requires Docker with the compose plugin.** Each task starts PostgreSQL 17, Prometheus and two exporters and injects the anomalies. Ports 5432, 9090, 9100 and 9187 must be free. **On a SLURM GPU node without Docker this scenario will not run as shipped.** It needs a separate Docker host, or a port to Apptainer/Podman with a native Postgres and Prometheus. That is not tested here. This is the main feasibility risk.
  5. The default `max_iterations` is 5 for database (`scripts/run_benchmark.py`).
- **Local OpenAI-compatible endpoint (vLLM):**
  - All calls go through **LiteLLM** (`litellm.completion`, `litellm ^1.52.1`). The README documents OpenAI, OpenRouter, Together and Gemini. **vLLM is not documented.**
  - `model_prompting.py` passes `base_url=None` unless the model string contains `together_ai/TA`. Use `--model hosted_vllm/<served-name>`. LiteLLM's vLLM doc shows the `hosted_vllm/` prefix with `api_base`, and its examples set `HOSTED_VLLM_API_BASE`, but the doc does not confirm that env var for `completion`.
  - **Safest route: a one-line patch** making `base_url=os.getenv("MARBLE_API_BASE")`. Untested.
  - Agents call with `tools=...`, `tool_choice="auto"` and `tool_choice="required"`, so vLLM must serve with tool calling enabled (for Qwen3, `--enable-auto-tool-choice --tool-call-parser hermes`) and must support `required`.
  - Per-call budgets are 256–512 tokens. Disable Qwen3 thinking, or set `MARBLE_MIN_MAX_TOKENS`, otherwise replies come back empty (the README warns about this for reasoning models).
- **Lighter alternatives with no Docker:** `research`, `bargaining` and `coding` need no extra services. Their task scores are LLM-judged, though, which is a weaker ground truth for a repair-allocation claim.
- Commands: `poetry install`, then `python scripts/run_benchmark.py --scenario database --model <m> --eval_model <judge> --task_ids 1-5`. Outputs go to `results/<scenario>/<model>/{results.jsonl, summary.json, configs/task_<id>.yaml}`, with full transcripts per iteration.

**Feasibility verdict:** The database scenario is an unusually good fit: 5 fixed specialist agents, tool use and an objective label-based score. But it **depends on Docker**, its score has a high chance floor (about 0.5), and the vLLM/tool-calling path needs a small patch and a smoke test. Budget 1–2 days of engineering before committing to it.

---

## 8. HotpotQA official scorer

**Citation as verified**
- Repo: https://github.com/hotpotqa/hotpot. HEAD `3635853403a8735609ee997664e1528f4480762a`, 2019-02-14 ("Speed up preprocessing"); last push 2021-04-26.
- Opened: the GitHub repo page, `README.md`, `hotpot_evaluate_v1.py`, `download.sh` and `LICENSE.txt` (all via raw.githubusercontent.com), https://hotpotqa.github.io/, and the HF API plus card for `hotpotqa/hotpot_qa`.
- Status: **VERIFIED** for the files and licenses. The download URLs are **verified as the official URLs listed, but were NOT reachable from this cluster** (see below).

**Code / data**
- `hotpot_evaluate_v1.py` **exists** at the repo root.
- Code license: **Apache-2.0** (`LICENSE.txt`; the README says "The code is distribued under the Apache 2.0 license"). Data license: **CC BY-SA 4.0** (README).
- Official download URLs (README, `download.sh`, and the links on hotpotqa.github.io):
  - Train: `http://curtis.ml.cmu.edu/datasets/hotpot/hotpot_train_v1.1.json`
  - Dev, distractor: `http://curtis.ml.cmu.edu/datasets/hotpot/hotpot_dev_distractor_v1.json`
  - Dev, fullwiki: `http://curtis.ml.cmu.edu/datasets/hotpot/hotpot_dev_fullwiki_v1.json`
  - Test, fullwiki (no answers): `http://curtis.ml.cmu.edu/datasets/hotpot/hotpot_test_fullwiki_v1.json`
  - Sample prediction: `http://curtis.ml.cmu.edu/datasets/hotpot/sample_dev_pred.json`

**Integration notes**
- **Gotcha: the official host did not resolve from this cluster on 2026-12-04.** `getent hosts curtis.ml.cmu.edu` returned nothing and curl failed over http and https, while other sites were reachable. Fallback: the HF mirror `hotpotqa/hotpot_qa` (CC BY-SA 4.0; lastModified 2025-08-11), config `distractor`, files `distractor/train-0000{0,1}-of-00002.parquet` and `distractor/validation-00000-of-00001.parquet`, with 90,447 train and 7,405 validation rows.
- **The HF schema differs from the official JSON.** Convert before scoring:
  - `id` → `_id`
  - `context{title[], sentences[][]}` → `[[title, [sent...]], ...]`
  - `supporting_facts{title[], sent_id[]}` → `[[title, sent_id], ...]`
- **Scorer usage:** `python hotpot_evaluate_v1.py <pred.json> <gold.json>`.
  - The prediction file needs **both** top-level keys: `answer` (`{_id: str}`) and `sp` (`{_id: [[title, sent_id], ...]}`). If `sp` is entirely absent, `prediction['sp']` raises `KeyError`. For answer-only evaluation, pass `"sp": {}`: the script then prints "missing sp fact" per question, and joint metrics are skipped (left at 0).
  - It prints a dict with `em, f1, prec, recall, sp_*, joint_*`, averaged over **all gold questions** (missing answers count as 0).
- **Scorer details:**
  - SQuAD-style normalisation: lowercase, strip punctuation and the articles a/an/the, collapse whitespace.
  - Special case: if either the prediction or the gold normalises to `yes`, `no` or `noanswer` and they differ, F1 = 0.
  - Imports **`ujson`** (needs `pip install ujson`) and `pickle` (unused).
  - Copy the scorer verbatim and pin the commit hash above.
- For a multi-agent setting, the extracted final answer must be a short span. Verbose answers lose EM and F1, which is itself a "message contract" failure surface that AgentKarma could patch.

---

## Summary overlap table

| Work | (1) full trace | (2) signed node+edge credit | (3) matched CF replay + controls | (4) persistent calibrated ledger | (5) budgeted repair allocation | (6) persistent typed patches + regression gate | Code |
|---|---|---|---|---|---|---|---|
| TRACE-MAS (2026) | partial | partial (events incl. messages/deps; unsigned) | partial (latent restoration, no replay) | none | none | none (run-time only) | none found |
| DoVer (2025/26) | strong | partial (agent+step) | strong replay / no no-op control | none | none | none (manual only) | MIT |
| Meta-Harness (COLM 2026) | strong (raw, all candidates) | none | none | partial (raw history) | partial (implicit) | strong (untyped) | MIT |
| AEGIS (ICLR 2026) | partial | partial (agent+mode labels) | partial (data generation only) | none | none | none | MIT (code+data) |
| ADAS (ICLR 2025) | none | none | none | partial (archive) | none | partial (whole redesign) | Apache-2.0 |
| SwarmAgentic (EMNLP 2025) | partial | partial (agent vs structure flaws) | none | partial (in-run memory) | partial | partial (whole rewrite) | Apache-2.0 |
| MARBLE (ACL 2025) | benchmark | — | — | — | — | — | MIT |
| HotpotQA scorer | benchmark | — | — | — | — | — | Apache-2.0 / CC BY-SA 4.0 |

## Biggest novelty risk

The biggest risk is **Meta-Harness, combined with its own ablation**. It already delivers persistent, validated, history-informed repair (element 6, and most of 4–5 in spirit), driven by an agent that reads raw traces of every prior candidate. Its Table 3 shows that **compressing history (scores + summaries) did *not* help, while raw traces did** (median 34.9 vs 50.0). AgentKarma's central claim is that a *calibrated, compressed* ledger allocates repairs better than raw-history search, which runs directly against that published evidence. Reviewers will ask why the ledger is not simply one more file in Meta-Harness's filesystem.

To defend the claim, we need:
- **equal-spend comparisons** (same Claude tokens, same number of evaluated candidates);
- a **"Meta-Harness + ledger file" ablation**, to separate the value of ledger *information* from the value of ledger-*driven allocation*;
- evidence that the ledger's version reset and the split between critic-only and validated evidence matter under **non-stationary or persistent faults**, which Meta-Harness's single-task benchmarks do not test.

The second risk is that **DoVer (intervention-validated hypotheses) plus SwarmAgentic (agent vs collaboration-structure flaws feeding persistent rewrites)** together cover much of elements (1)–(3) and (6). TRACE-MAS adds message/dependency-level counterfactual attribution. None of these, as verified here, keeps a **cross-task, component- and version-keyed, uncertainty-aware reputation** or uses one to **allocate a repair budget**. That combination, elements (4)+(5) with intervention-validated evidence kept separate, is the defensible novelty. The paper should be framed around it rather than around attribution or repair individually.

## Unverified / not retrieved
- TRACE-MAS: no code found. The relation between the abstract's "60.2%" and the 28.0-point average in Sec. 6.3 was not reconciled.
- DoVer: exact rules for validated, refuted and inconclusive were not found in the text read. No venue is listed.
- AEGIS: the project website (kfq20.github.io/Aegis-Website) returns 404. The last chunk of the v6 HTML (about 60k characters) was not read.
- ADAS and SwarmAgentic: latest commit hash and date not retrieved (GitHub API rate limit).
- Meta-Harness: the last ~13k characters of the HTML (late appendix) were not read. No dollar cost is reported in the paper.
- MARBLE: the vLLM path, `tool_choice="required"` with Qwen3 on vLLM, and running without Docker are **untested**.
- HotpotQA: the official CMU URLs could not be reached from this cluster, so the file contents were not downloaded or checked.
