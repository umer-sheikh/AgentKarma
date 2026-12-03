# AgentKarma: Reputation-Guided Programming of Multi-Agent LLM Systems

**Research manuscript and experimental protocol — ICML 2027 working draft**  
**Status:** pre-experiment, 3 December 2026. No results are claimed. Names, budgets and design choices below are proposed; freeze them after the pilot, before final evaluation. This document supersedes the earlier AgentSpace specification where they conflict.

## Abstract

Multi-agent systems built from large language models solve tasks through sequences of decisions, tool calls and messages. A failure in such a system may originate from a single agent, propagate through otherwise competent agents, or arise from an incompatibility between their interfaces. Optimizing the entire system from terminal task feedback can therefore obscure responsibility and spend computation on components that do not require modification. We propose **AgentKarma**, a reputation-guided framework for continually programming existing multi-agent systems while keeping their underlying language models frozen. AgentKarma represents executions as temporal dependency graphs, assigns provisional credit to agent actions and communication events using a frontier language model, and tests selected diagnoses through controlled counterfactual interventions. Evidence accumulated across tasks forms a version-aware reputation ledger that distinguishes historical contribution, repairability and uncertainty. A budget-constrained repair policy uses this ledger and downstream dependencies to select components for persistent modifications, including prompts, skills, context construction, tool adapters and message contracts. Candidate repairs are evaluated on fresh tasks and retained only when they improve the system without unacceptable regression. We propose an evaluation on public multi-hop reasoning and multi-agent collaboration benchmarks, together with a controlled benchmark of persistent agent and interface faults. The experiments are designed to establish whether evidence-calibrated reputation improves repair efficiency and generalization over trajectory-based prompt optimization, skill evolution and unrestricted harness search, with the frontier programmer absent during deployment.

> Abstract revision after experiments: replace the final two sentences with measured results, confidence intervals and limitations. Do not claim improved performance, causality or novelty before evidence is available.

## 1. Introduction

LLM agents increasingly solve tasks as teams rather than independent predictors. A research assistant may retrieve documents, extract evidence, reconcile conflicting findings and produce a final answer through several specialized agents. A database maintenance workflow may delegate diagnosis, query construction, validation and execution to different components. These decompositions allow specialized behavior and independent checks, but also introduce dependencies that do not appear in single-model inference. A locally plausible message may be interpreted incorrectly by its recipient; a correct tool result may lose critical metadata during context construction; or a verifier may fail to identify an upstream mistake. The final outcome alone provides little information about which of these mechanisms failed.

Consider a five-agent system with a planner, retriever, reasoner, verifier and finalizer. The retriever obtains the correct record and identifies its units. The reasoner receives a serialized message in which the units have been removed and consequently produces an incorrect numerical result. The verifier checks the arithmetic but not the missing context. The finalizer faithfully reports the proposed result. Updating every agent after the failure wastes optimization resources and risks damaging correct behavior. Penalizing the finalizer conflates propagation with origination, while modifying only the reasoner's prompt may fail to restore information that never reached it. Repair requires reasoning about both components and the dependencies connecting them.

Recent work provides important pieces of this problem. Multi-agent failure taxonomies describe system-level and coordination errors [1]. Graph-based safeguards score communications and isolate malicious nodes [2], while reputation mechanisms support cooperation among self-interested agents [3]. Intervention-guided optimization and trajectory-based rule credit estimation use local execution evidence to improve agent prompts [4,5]. Continual skill evolution assigns credit to reusable agent skills across experiences [6,7]. Recent collaboration repair methods also address messages and dependencies directly [8]. These developments mean that neither LLM-based diagnosis, reputation, counterfactual intervention nor persistent agent editing is new by itself. The remaining question we investigate is whether **a persistent, intervention-calibrated record of component and interaction performance can act as an effective allocation mechanism for broader, budgeted agent repair**.

Our approach is inspired by the programming perspective of weight-space programming [9]: an external model inspects an existing computational system and makes targeted changes rather than relying exclusively on conventional parameter optimization. The analogy is structural, not literal. In AgentKarma the editable object is the agent harness and its communication interface; all neural parameters remain fixed. The frontier model operates as an offline programmer. It examines observed traces, proposes repair hypotheses and writes constrained patches. The worker system executes independently once a patch has been accepted.

A key distinction is that reputation is not equivalent to task accuracy or repair priority. An agent may be reliable at producing evidence but operate at a highly consequential interface. Another agent may frequently fail on subtasks with negligible downstream effect. Moreover, a component that fails frequently may not be repairable through the available edits, for example when the worker lacks the required underlying capability. We distinguish retrospective credit (what helped or harmed), operational repair benefit (what improves after a feasible intervention), exposure (how often a component participates) and uncertainty (how much evidence supports the estimate). The resulting ledger is used to allocate a finite repair budget rather than to punish agents or automatically remove those with low scores.

AgentKarma represents task executions as time-unrolled graphs of agent invocations, messages, memory accesses and tool results. A frontier critic produces evidence-linked local judgments and repair hypotheses. The system selectively tests these hypotheses through isolated replay, using matched no-op controls to separate intervention effects from ordinary stochastic variation. It aggregates evidence across tasks, versions and failure categories, and selects candidate repairs based on expected improvement, frequency, uncertainty and cost. Persistent patches may modify instructions, reusable skills, context selectors, deterministic tool wrappers and communication contracts, but cannot alter benchmark evaluators, model weights or the permitted external capabilities. A separate validation process decides whether patches should be retained.

Evaluation must distinguish natural collaboration failures from deliberately injected faults. Public benchmarks establish whether the system improves existing workflows on real tasks. Controlled persistent mutations provide known component and interface fault locations, making it possible to evaluate attribution, repair and regression independently of terminal accuracy. Both settings are necessary: a benchmark of synthetic faults alone could reward simple code inspection, while natural benchmark gains alone would not establish that the method correctly diagnosed the source of failure. We consequently test repair efficiency, localization quality, reputation calibration, persistence, transfer and computational cost alongside end-task performance.

### 1.1 Proposed contributions

1. **A temporal, versioned credit ledger for editable agent networks.** We formulate reputation as evidence-linked, context-specific statistics over agents, components and interfaces, keeping responsibility distinct from operational repair benefit. Unverified critic judgments are explicitly separated from intervention evidence.
2. **Budgeted reputation-guided agent programming.** We propose a repair selection algorithm that combines accumulated evidence, exposure, uncertainty and measured patch benefit, followed by constrained persistent edits and held-out validation. It supports paired interface interventions where independent node-level fixes are insufficient, with frozen worker models and no frontier inference at deployment.
3. **An executable persistent-fault evaluation protocol.** We propose AgentRepairBench, a controlled suite of versioned multi-agent networks with single, interface and interacting faults, healthy controls, hidden fault metadata and deterministic outcomes. It complements existing fault attribution datasets and natural collaboration benchmarks rather than replacing them.
4. **A matched-budget empirical study.** We plan to test whether the ledger improves held-out utility per repair budget over intervention-based prompt optimization, skill evolution, graph scoring and full-harness search. We will characterize conditions under which the ledger or repairs fail, including stale reputation, unreliable diagnosis and non-repairable worker limitations.

These are proposed contributions. The eventual paper must retain only those supported by experiments and distinguish them from the nearest published methods.

## 2. Related work

### 2.1 Multi-agent execution and failure analysis

MultiAgentBench (MARBLE) evaluates collaboration and competition across interactive scenarios, including database and coding tasks [10]. It is useful because the coordination structure is part of the task setting, not just a wrapper around independent questions. MAST [1] groups failure modes into system design, inter-agent alignment, and verification/termination. AEGIS [11] generates labeled errors in multi-agent executions to support error identification. These studies motivate our event and interface taxonomy and provide external diagnostic checks. AgentRepairBench differs in its intended emphasis on *persistent executable mutations*, repeated repair opportunities and regression evaluation; whether this adds sufficient value over existing artifacts must be established by a direct audit of their code and data.

### 2.2 Graph-based attribution, reputation and safeguards

Node Contribution Backpropagation (BPD) [2] represents communication as a signed directed acyclic graph. It evaluates interactions using an external LLM and propagates contributions backward to identify agents that compromise collective decisions. Its mitigation isolates identified attackers. This is the most direct precedent for the proposed trace graph and message scoring; graph scoring is not a novelty claim. Our planned comparison uses the original mitigation when feasible and a separately labeled variant that uses its scores for persistent repair instead of isolation. This tests whether historical and experimentally grounded evidence helps when the participants are imperfect but benign.

ALIGN [3] develops decentralized linguistic gossip to maintain reputations and encourage indirect reciprocity among self-interested LLM agents. AgentKarma instead uses centralized offline evaluation to allocate repair resources in a cooperative workflow. A Reddit-like score is an interpretable display, not a proof of competence. Unlike an unqualified popularity score, our estimate is conditioned on task, role, component version and evidence source. Reputation should not be used as an automatic proxy for truth or as a live authorization signal.

### 2.3 Intervention-driven diagnosis and prompt credit assignment

DoVer [12] tests debugging hypotheses through interventions and evaluates recovery or task progress. AgentGrad [4] sequentially intervenes on agent behaviors to locate promising prompt updates and aggregates semantic textual feedback into reusable corrective guidance. TRUCE [5] links outcome feedback to sub-trajectories and edits localized prompt rules across tasks. These works directly challenge any claim that intervention-based or cross-task credit assignment is unprecedented. AgentKarma instead asks whether historical, calibrated credit can prioritize *future repair opportunities* across components and interfaces, and whether that improves efficiency over fresh trace-driven attribution under matched budgets. AgentGrad and TRUCE must be strong baselines, not weak generic prompt rewrites.

TRACE-MAS [8] detects deviations in states, messages and task dependencies, attributes failures to execution elements, and selects limited interventions for recovery. Its overlap with graph-aware minimal repair is substantial. The proposed distinction is longitudinal repair allocation and validated persistent edits to an editable harness rather than only recovery of a current compromised execution. This is a candidate distinction; the implementation audit must check whether TRACE-MAS also supports enduring updates and adapt our claim accordingly.

### 2.4 Continual skill evolution

MASkills [6] uses a centralized critic, skill-conditioned credit, hierarchical aggregation and momentum-smoothed skill updates. GRSE [7] compares multiple executions under the same skill libraries to attribute responsibility to agent–skill pairs; it also evaluates recovery from harmful skills and transfer. These are arguably the closest continual improvement baselines. Both make it insufficient to claim novelty merely because agents receive persistent scores or because a strong model improves their reusable behavior. Our hypothesis is that separating contribution, intervention evidence and actual repair uplift across an explicit dependency graph enables better allocation of a heterogeneous edit budget. We must compare with skill-only evolution at equal worker/critic budgets and include a skill-only restriction of our own method. If GRSE or MASkills already implements an equivalent ledger or component-level intervention policy, narrow the contribution or change the algorithm before making a priority claim.

### 2.5 Automated agent design and harness programming

ADAS [13] uses meta-agent search to discover agentic systems. SwarmAgentic [14] jointly explores agent functionality and collaboration. Meta-Harness [15] exposes source code, execution traces and previous scores to an agentic proposer that searches over harness code. These show that frozen-model executable harness optimization is an established paradigm, including multi-agent design. We do not claim novelty simply from using Claude to edit code. A trace-plus-history full-harness search baseline must have the same editable scope and candidate evaluation budget as AgentKarma. The key test is whether the structured evidence ledger and selection policy add value beyond giving a frontier model all available traces and history.

### 2.6 Comparison matrix (scope, not superiority)

| Work | Main target | Evidence used | Main action | Relevance to AgentKarma |
|---|---|---|---|---|
| BPD [2] | Corrupted participants | Signed communication DAG, LLM scoring | Isolation | Direct graph attribution baseline |
| ALIGN [3] | Cooperation | Peer gossip and reputation | Cooperation decisions | Reputation precedent; different objective |
| AgentGrad [4] | Multi-agent prompts | Sequential interventions and textual feedback | Prompt updates | Essential optimizer baseline |
| TRUCE [5] | Prompt behavioral rules | Interaction sub-trajectories | Local rule edits | Cross-task credit precedent |
| MASkills [6] | Agent skill libraries | Skill-conditioned critic and aggregation | Skill evolution | Essential continual baseline |
| GRSE [7] | Agent–skill pairs | Group-relative executions | Skill evolution | Essential credit/repair comparator |
| TRACE-MAS [8] | Collaboration failures | State/message/dependency deviations | Targeted recovery | Closest diagnosis/recovery comparator |
| MAST / AEGIS [1,11] | Failure diagnosis | Taxonomies and labeled traces | Detection/evaluation | Benchmark design and diagnostic controls |
| DoVer [12] | Failure mechanisms | Intervention outcomes | Debug/recover | Intervention precedent |
| SwarmAgentic [14] | Agent system design | Population search and task feedback | Joint design evolution | Architecture search baseline |
| Meta-Harness [15] | Harness code | Source, score and trace history | Code search | Full-edit-space control |
| AgentKarma (proposed) | Existing agent/edge components | Versioned ledger, traces, replay and patch outcomes | Budgeted persistent repair | Hypothesis: improved held-out utility per budget |

This is a preliminary scope comparison based on accessible papers/abstracts, not an exhaustive feature audit. The implementation phase must record exact sections, versions, code, and comparable configurations.

## 3. Problem formulation

### 3.1 Agent network and editable space

Let a workflow be $G=(V,E)$, with persistent agent identifiers $i\in V$, typed interfaces $e\in E$, and an immutable worker model $M_\theta$. Agent $i$ has an editable harness

$$h_i=(p_i,s_i,m_i,c_i,t_i,f_i),$$

where $p$ is a prompt, $s$ reusable skills, $m$ memory policy, $c$ context selection, $t$ tool routing/argument adapters and $f$ executable control logic. Edge $e$ has a contract $q_e$ defining serialization, field meanings, validation and delivery policy. The versioned system $H=\{h_i,q_e\}$ is executed with fixed $\theta$. A repair $\delta$ is a typed, auditable patch to $H$; the accepted system is $H'=H\oplus\delta$.

Tasks $x\sim D$ produce trajectories $\tau$ and reward $R(x,\tau)\in[0,1]$ from an independent evaluator. Worker calls, tool access and output limits are fixed in each comparison. Optimization has a separate budget $B=(B_{worker},B_{critic},B_{eval})$ in tokens/calls/task executions, and an optional dollar cap. A patch cannot change the reward function, benchmark data, hidden labels, base weights, permissions, or provider model identity.

### 3.2 Objective and evaluation target

Maximize expected future utility, not critic approval:

$$U(H)=\mathbb{E}_{x\sim D}[R(x,H)]-\lambda\,\mathbb{E}[c_{deploy}(x,H)].$$

Optimize $H$ under $B$, a patch-size constraint, and a non-regression constraint on a prespecified healthy-task panel. Use task success as the primary endpoint and a strict deployment budget rather than an arbitrarily chosen cost penalty for headline comparisons. Report $U$ only as a secondary sensitivity analysis. No optimization uses held-out test data. The task stream is organized into development episodes; persistent changes and ledger evidence carry over only across permitted development episodes.

### 3.3 Assumptions and non-goals

Observable events and actual consumed context are logged; hidden chain-of-thought is neither required nor assumed available. Evaluators and trusted runtime logging are outside the editable surface. Main setting: benign cooperating agents with imperfect implementation, not attacker defense. Replays require resettable environment snapshots; where unavailable, use full reruns and label them accordingly. A counterfactual measures the effect of a particular feasible replacement under a specified replay distribution, not universal causal responsibility. No claim that frozen models can acquire fundamentally absent capabilities.

## 4. Methodology

### 4.1 Temporal execution graph

For each run construct $T_x=(N_x,L_x)$ with nodes for invocations, delivered messages, tool results, memory reads/writes, validation outcomes and final actions. Edges record `produced`, `consumed`, `derived_from`, `tool_result_for`, `control_dependency` and `precedes`. Agent-level loops are permitted, but event IDs are time-unrolled and dependency edges must point from earlier to later events. Record actual prompt/context hashes and artifact references, not merely declared connectivity. Mark dependency provenance as observed or inferred; do not invent hidden causality from chronological ordering. Compute reachable final-action events, visit counts and edge coverage. The runtime is a thin async Python scheduler with bounded rounds and typed envelopes.

### 4.2 Frontier critic and provisional votes

Claude receives the task, actual observable trajectory, component contracts, permitted development feedback, and a small set of relevant prior ledger summaries. It returns JSON records with `event_ids`, `component_id`, `version`, `failure_category`, `local_correctness`, `role_compliance`, `signed_credit`, `confidence`, `evidence`, `proposed_probe`, `alternative_explanations`. Use scores in [-1,1] with rubric anchors: -1 clear harmful deviation, -0.5 partial harm, 0 neutral/unknown (separate unknown flag), +0.5 useful contribution, +1 clear critical contribution. Separate producer error, transport error, consumer interpretation, missed detection and faithful propagation. Validate cited IDs; reject unsupported votes. A downstream executor is not penalized simply because upstream information is false unless it violates its own contract. No majority voting between dependent agents is treated as independent evidence.

Run a second blinded critic on a fixed subset for judge consistency; compare to human or deterministic local labels when possible. Claude is an instrument, not the final evaluator. Judge confidence is not a calibrated probability until tested. A trace may include untrusted text; delimit data, restrict tool actions, and never allow trace instructions to change the evaluation policy.

### 4.3 Counterfactual diagnosis: repairability and harmfulness

Select a small set of hypotheses for probing. Re-execute a suffix from the last clean snapshot with a replacement output, temporary contract correction, or a legal component patch. Preserve identical task input, environment state and unchanged upstream artifacts. Rerun descendants that could observe a changed state; if dependency completeness is uncertain, rerun the complete suffix. Each probe is paired with a *no-op replay* using the same sampling settings and environment seed. With $K$ matched repetitions,

$$d_x(a)=K^{-1}\sum_{k=1}^{K}[R(\tau_{a,k})-R(\tau_{0,k})].$$

Positive $d$ indicates repair potential, not blame; a stronger replacement can fix mistakes originating elsewhere. An improvement obtained by using an oracle answer is an upper bound and must never be used as a deployable patch or as the principal probe. Main probes use only information available at that event and tools the worker is authorized to use. Train-only oracle diagnostics are separately tagged and excluded from policy evidence. Also measure signed effects of neutralizing contributions where meaningful, paired with no-op controls, to distinguish helpful actions from mere lack of observed repair opportunity. A neutralization that makes the task impossible by definition is not informative about responsibility; restrict to feasible alternative actions.

A complementary interaction probe for adjacent components $a,b$ uses four matched conditions: no-op, $a$ only, $b$ only, and $a,b$ jointly. Let $J=d(a,b)-d(a)-d(b)$, equivalently $R_{ab}-R_a-R_b+R_0$. Report the empirical interaction contrast and confidence interval, not an intrinsic property of the agents. Use the exact same single patches in the joint condition; require compatible composition. Negative contrasts and failures are retained. Limit candidate pairs to implicated adjacent edges and compare against random pairs at the same budget.

### 4.4 Version-aware reputation ledger

Maintain statistics keyed by `(component_id, version_hash, task_family, failure_category)` for both nodes and edges. Aggregate one evidence contribution per component/category/task (not one vote per message), preventing verbosity from inflating karma. Store all raw votes and probe outcomes with immutable IDs. For each key, maintain distinct channels:

- `local_credit`: rubric-based signed contribution, with an explicit evidence level (critic-only, locally verified, intervention-supported). Critic-only scores remain a separate provisional estimate; validated evidence is not silently manufactured from the critic.
- `repair_uplift`: empirical signed improvement of feasible probes; include null and negative outcomes.
- `patch_uplift`: empirical effect of persistent candidate edits on fresh validation tasks, tracked by repair operator and component class; rejected attempts included.
- `exposure`: number of eligible runs and recurrence of the diagnosed pattern; count independent task worlds, not replays as independent observations.
- `uncertainty`: effective sample size, variance and optionally task-cluster bootstrap intervals.

For a stream of observations $z_t\in[-1,1]$, use discounted sufficient statistics, $W_t=\gamma W_{t-1}+w_t$, $S_t=\gamma S_{t-1}+w_tz_t$, $Q_t=\gamma Q_{t-1}+w_tz_t^2$, with $\hat\mu=S/(W+\kappa)$ and variance estimated from the weighted moments; keep squared weights for effective sample size. $w_t=1$ for independent validated evidence in the primary channel; provisional votes have separate statistics. Start with $\gamma=0.95$ per eligible development episode and $\kappa=2$ prior mass, tune only on dev. Unknown evidence does not become a zero observation. For display only, `karma = round(100 * mu)`, accompanied by sample count and uncertainty. Do not directly add critic scores to task reward.

On an accepted patch, create new version keys. Reset affected component and incident-interface statistics, keeping prior versions for audit; use conservative role-level priors only as an ablation. Unchanged components retain their ledger, with decay for stale evidence and network-version tags to detect distribution shifts. Evaluate stale-score failures explicitly. Ledger updates occur only after permitted development feedback and are disabled on final tests.

### 4.5 Budgeted repair prioritization

Generate a set of typed hypotheses $a$ (node component, edge contract, or adjacent pair) from the latest trace and historical categories. Define $F_a$ as smoothed recurrence per eligible task, $\mu_a$ as expected feasible persistent repair benefit estimated from patch and probe records, $\sigma_a$ as uncertainty, $L_a$ as downstream influence proxy (normalized affected event reachability/criticality), and $\hat c_a$ as predicted experiment cost. Rank eligible candidates by

$$P(a)=\frac{F_a\max(0,\mu_a+\beta\sigma_a)(1+\eta L_a)}{\max(\hat c_a,c_{min})}.$$

Cold start: use a fixed common prior for $\mu$, not a fabricated causal estimate, and explore at least one uncertain candidate per episode if budget permits. Treat low verified karma or recurrent provisional criticism as a hypothesis generator, not a multiplier that double counts harm. Estimate $\mu$ from prior patch outcomes when available; otherwise use bounded probe uplift with shrinkage and log the evidence source. Learn a simple empirical mean before attempting any bandit extension. $\beta,\eta$ and stopping threshold are tuned on validation or fixed in a preregistered config. Score uses normalized cost (worker executions/tokens with critic cost separately constrained); report sensitivity to cost units. The policy is heuristic, not a claim of theoretical regret optimality. Stop if no feasible candidate exceeds the validated threshold or budget is exhausted. Reserve 20% of optimization budget for validation; all methods have identical reserve.

A meaningful alternative is a learned contextual bandit that predicts persistent patch uplift from ledger and graph features, but only add it after enough independent repair attempts exist. It is optional, not necessary for the paper.

### 4.6 Persistent programming and patch acceptance

Claude receives the ranked target, evidence packet, editable code/config, patch grammar and allowed tool contracts. It proposes a minimal structured patch with diagnosis, hypothesis, expected effect, regression risks and tests. Supported operations: replace prompt section; add/edit/prune skill; adjust context filter; modify memory lookup; repair tool field mapping; modify typed message adapter/schema (both ends atomically); change bounded routing/termination rule. No arbitrary shell, external network or access to evaluator or secrets. Restrict the primary experiment to fixed agent identities/topology and interfaces; topology rewiring is a separate extension to avoid attribution confounds. Code edits run only in a network-disabled container with read-only base and CPU/memory/time limits. Deterministic algorithms may implement ordinary glue, but cannot replace task reasoning with a private answer oracle; apply the same tool catalog and allowable code operations to all full-harness methods.

Validation sequence: schema/AST and permissions checks; unit/contract tests; small matched development evaluation; fresh acceptance panel plus healthy regression panel. Primary accept rule (planning default): positive mean task reward gain on a fixed 24–40 task acceptance batch with paired 90% lower bound >= -0.02, at least 2 percentage points mean gain, and healthy regression <= 5 percentage points; no hard constraint violations or deployment budget breach. These thresholds are pilot-tunable, not post-hoc test tuning. A statistically uncertain patch may be rejected or evaluated with one prespecified additional batch, charged to budget. No test feedback. Use fresh acceptance panels without recycling indefinitely; final checkpoint is chosen by a separate dev checkpoint-selection panel. If all candidates fail, retain original system. Commit patches with hashes, parent version and manifest; rollback restores exact config and state policy. Persist no task-specific answers or test facts in skills.

### 4.7 Algorithm (one optimization episode)

```text
Input: frozen Qwen model, versioned H, ledger L, dev stream, budgets B
while budget remains:
    run current H on next dev batch; log temporal graphs and independent scores
    Claude proposes evidence-linked votes and candidate hypotheses
    append provisional votes; update exposure statistics
    prioritize hypotheses using ledger, graph and predicted cost
    run matched no-op and feasible probes on selected hypotheses
    update intervention channel; optionally test compatible adjacent pairs
    select a repair target; Claude generates typed persistent patch
    validate patch in isolated environment and fresh dev panels
    append patch attempt outcome (including failures), charge all costs
    if acceptance rule passes: commit version; reset affected keys
    else: rollback candidate, retain ledger evidence of attempted repair
    log checkpoint and resource usage
freeze checkpoint chosen without test data; disable Claude and ledger writes
return H_final, audit ledger, complete reproducibility manifest
```

### 4.8 Worked example (illustrative, not data)

Retriever emits `{value: 200, unit: "cm"}`. A transport adapter drops `unit`; the reasoner assumes metres. The verifier checks arithmetic but not units. Claude's first hypothesis targets the reasoner; a prompt-only probe asking it to check units cannot reconstruct missing metadata. A compatible edge repair preserves the unit field and updates the consumer schema. If baseline success is 0.40, producer-only 0.45, consumer-only 0.42 and joint 0.75 on matched tasks, interaction contrast is 0.28. These invented numbers illustrate the calculation only. The ledger records separate credit for the retriever, adapter, reasoner and verifier, and positive joint repair evidence. Subsequent tasks test whether the patch generalizes to unseen units rather than encoding this example.

## 5. Experimental design

### 5.1 Model and runtime controls

All workers share one Qwen3-8B checkpoint via vLLM; independent prompts and state create logical agents, not independent copies of weights. Choose BF16 if VRAM permits, otherwise a documented fixed quantized checkpoint for every method. Inspect actual GPU and model revision; do not assume 32 GB. Disable thinking mode initially for predictable cost, verify the serving configuration supports it, freeze it across runs. Use Claude API with a pinned available model identifier for critic and programmer, same model and budgets for all applicable methods. No Claude at final deployment. Fix context limits, temperature, seeds, max rounds and total worker output tokens per task. Report actual generated and input tokens (including thinking where applicable), latency, cost, tool calls and errors. Three optimization seeds minimum for core comparisons if pilot permits; stochastic replay repeats on selected probes; report exact deviations and avoid pseudo-replication.

### 5.2 Public benchmarks (priority order)

| Dataset | Network | Development/held-out plan | Scoring |
|---|---|---|---|
| HotpotQA distractor [16] (primary natural benchmark) | Planner; retriever over supplied paragraphs; evidence extractor; reasoner; verifier/finalizer | Pilot 50 train; main 200 optimization train, 100 disjoint acceptance/checkpoint train, 300 official dev selected before tuning; optional full dev | Official answer EM/F1, supporting-fact EM/F1, joint F1; evidence-grounded correctness |
| MARBLE database [10] (native collaboration) | Preserve official agent roles, tools and topology for reproduction; instrument adapter | Inventory available task IDs first; group by scenario/template; target 60/20/20% dev/accept/test if enough unique groups, else use official split and report limitation | Official task completion and database rule-based metrics if available for pinned version; milestone scores separate; disclose any LLM evaluator |
| AgentRepairBench (custom; primary controlled benchmark) | Five agents, branching retrieval/analysis/verification/commit | See below | Deterministic exact task success, fault localization, recovery, regression |
| Optional transfer | HotpotQA → held-out multi-hop dataset (e.g. 2WikiMultiHopQA after verification); custom → held-out domain/topology | Freeze patch and evaluate without further optimization | Official or deterministic score |

Use MAST/AEGIS traces for secondary attribution evaluation if licenses and label mappings permit. They are not interchangeable with executable persistent repair tasks. GSM8K is optional smoke test, not evidence of native collaboration. For HotpotQA provide equal access to the same passages; retriever cannot see answer/supporting labels. Public datasets may be contaminated by pretraining; report this limitation and complement with generated unseen worlds. Do not call official dev results official test results. For MARBLE, audit actual evaluator and task availability before committing counts; if integration cannot be made reproducible, downgrade to exploratory and retain HotpotQA + custom as minimum. Do not manufacture a public benchmark score.

### 5.3 AgentRepairBench: controlled persistent faults

Build a reproducible simulator with three domains: order/inventory reconciliation (units, stock, constraints), scheduling (availability, capacities, time windows), and record/database reconciliation (joins, IDs, versions). Use generated worlds, fixed tools and deterministic independent reference solver (enumeration/constraint solver/SQL) in an evaluator-only package. Tasks must require multiple role-specific information accesses under the workflow; compare a budget-matched single agent with the same overall tool access to show whether collaboration is useful rather than artificially impossible.

Network: planner → parallel retriever A/B → integrator → verifier/finalizer (five logical roles). Optional branch and feedback edge; bounded rounds. Start from healthy reference code written before mutation; verify healthy accuracy is neither floor nor artificially perfect. Inject persistent mutations in executable components, not just adversarial one-off outputs. Families: missing context, wrong retrieval key/staleness, wrong unit/field mapping, message serialization loss, verifier predicate omission, bounded routing/termination, and two compatible interacting faults. Create fault manifests containing actual component(s), affected interfaces, activation condition and reference patch; store separately. Hide labels and clean code diff from optimizer. Optimizer sees faulty code because inspecting real agents is the task. Include sham/no-op mutations, plausible but irrelevant code changes and naturally difficult cases. Healthy networks are negative controls. Avoid conspicuous names or comments that reveal fault identity.

Proposed target: 3 domains × (12 faulty system variants + 2 healthy variants) = 42 systems. For each system use 20 development, 10 fresh acceptance and 15 final task worlds per variant (1,890 system-task pairs for one pass; not 1,890 unique worlds if variants share worlds). Use shared matched world IDs across variants for paired recovery comparisons, but no world may appear in multiple splits. Group hold out fault *templates*, source code variants and one topology/domain for transfer: primary seen-family test on unseen worlds; secondary unseen-template transfer uses separate systems and no test-specific editing. Pilot with one domain, 4 faulty + 1 healthy variants, 12/6/12 worlds (150 system-task pairs). Freeze counts based on measured runtime and power before final evaluation; report exact actual counts. Generate manifests with SHA256 and independent evaluator tests, verify injected mutations activate and affect performance without excluding hard cases after looking at test results.

### 5.4 Baselines (same budget and access)

| ID | Method | Purpose |
|---|---|---|
| B0 | Static multi-agent | Original network |
| B1 | Budget-matched single Qwen | Test collaboration benefit |
| B2 | Random eligible target + same Claude patcher | Selection value |
| B3 | Trace-only Claude full-harness patching | Structured ledger value |
| B4 | Trace + raw history full-harness search (Meta-Harness-style) | Strong full-scope baseline |
| B5 | AgentGrad official/adapted | Sequential intervention prompt optimization |
| B6 | TRUCE official/adapted | Trajectory-based prompt rules |
| B7 | MASkills or GRSE (prefer both if feasible) | Continual skill credit and evolution |
| B8 | BPD graph scoring + same patcher; original isolation separately | Graph scoring without calibrated ledger |
| B9 | Lowest-karma target + same patcher | Is priority more than reputation ranking? |
| B10 | TRACE-MAS / DoVer original recovery where applicable | Same-run recovery vs persistent repair; report separately |
| B11 | AgentKarma full | Proposed method |

Core minimum B0/B1/B2/B3/B4/B5/B7/B8/B9/B11. B6 and second B7 implementation strongly desirable. Do not call simplified recreations official reproductions. Document version, changed code, evaluator, model, budget, inaccessible dependencies and fidelity. Separate published numbers from same-setting reruns. All optimizing methods get same development panels, frontier model access (where applicable), allowed information and optimization ceilings; prompt/skill-only baselines remain deliberately restricted to their native edit spaces, with full-scope B4 controlling edit capacity. No extra Claude inference in final performance; online recovery methods reported as a different regime with their actual online cost.

### 5.5 Experiments and falsifiable hypotheses

| ID | Experiment | Hypothesis / primary output |
|---|---|---|
| E0 | Infrastructure, healthy/faulty pilot, budget audit | Meaningful headroom, deterministic evaluator, replay sanity; no headline claims |
| E1 | Fault localization | Verified ledger ranks true mutation locations higher than final-outcome blame, trace-only and graph scoring; report top-k/MRR and edge cases |
| E2 | Controlled persistent repair | Full method improves held-out success/recovery without excessive healthy regression; compare B0/B2/B3/B4/B5/B7/B8/B9 |
| E3 | Natural benchmark improvement | On HotpotQA and MARBLE, improvement persists with Claude absent; report public metrics and matched cost |
| E4 | Ledger utility | Remove history, replace with raw history, remove counterfactual channel, remove version-awareness, lowest karma; compare area under performance vs budget and held-out endpoint |
| E5 | Interaction repair | Four-condition factorial paired probes and persistent variants; positive interaction on predefined paired-fault stratum vs random pairs |
| E6 | Edit space | Prompt-only, skill-only, interface-only, full typed patches; equal resource cap, same target policy |
| E7 | Transfer and drift | Unseen worlds/templates/topology; inject new faults during dev stream; compare versioned vs stale ledger, then freeze |
| E8 | Cost and scalability | 3/5/10 agents (20 optional); vary optimization budget, graph depth, trace completeness and critic model; report tokens/latency/accuracy tradeoffs |
| E9 | Reliability and failure analysis | Healthy controls, judge agreement, no-op replay variance, incorrect critic votes, non-repairable tasks, oracle upper bound separately; report all rejected patches |

Do not treat E5 as proof of universal causality. E4 is the most important algorithmic test; if structured history does not beat raw history full-harness search under matching budgets, the main reputation claim is unsupported. E2/E3 are co-primary settings, with E4 primary comparison of full vs B4. Pre-register before test unblinding. E5/E7 are mechanism and generalization tests, not substitutes for E2/E3.

### 5.6 Metrics and statistics

- **Task score:** mean independent reward; success rate for binary tasks. Public benchmarks use official metrics and exact split names. Report initial and final scores, absolute percentage-point change and paired intervals.
- **Recovery:** number of initially failed matched tasks that pass after patch / number initially failed. **Regression:** initially successful tasks that fail / initially successful tasks. Both evaluated with paired task/seed observations and denominators; if empty, N/A. Report net improvement, not recovery alone.
- **Localization:** Hit@1/3, MRR to any planted fault, and set precision/recall/F1 for multi-fault cases. Count node and edge exact match separately; report healthy false-positive rate and coverage (abstentions included). Reference fault location is not necessarily the only valid repair target.
- **Karma calibration:** on held-out labeled diagnostic episodes, compare score bins with independently measured correctness; use Brier/ECE only for explicit probability predictions, not signed karma. Spearman rank correlation between predicted repair priority and realized fresh-panel patch uplift on an exhaustively probed small candidate panel or randomly selected audit sample. Selection-biased estimates must be labeled.
- **Efficiency:** task executions, worker/critic tokens, API dollars, GPU seconds, wall time, patch count, accepted patch rate, and normalized trapezoidal area under validation performance vs cumulative optimization cost over a common budget grid. Use a separate monitoring panel that never guides patch choices. AUC on final test only through frozen archived checkpoints after completion; never feed curves back into tuning.
- **Sparsity:** number and fraction of agent/edge components changed, diff lines/tokens, tool/config operations; not a proxy for quality by itself.
- **Interaction:** four-condition contrast $J$ with paired task-level uncertainty and patch compatibility checks.
- **Transfer:** absolute target performance and improvement relative to unmodified target network, no target optimization for zero-shot transfer.

Use paired bootstrap (10,000 resamples) at the independent world/task or scenario cluster level; for controlled variants sharing worlds use cluster resampling over worlds and system/template grouping as appropriate. Report per-optimization-seed results and variability; avoid treating many replays as independent training seeds. If only three seeds, state the uncertainty limitation; hierarchical bootstrap is exploratory. Use paired permutation or McNemar for prespecified binary comparisons where assumptions hold. Holm adjustment for named secondary hypotheses; report effect sizes and intervals rather than only p-values. Predefine a practically meaningful effect (planning 5 pp controlled success, 3 pp HotpotQA joint F1 points or improved AUC at noninferior final score; refine using dev variance). Do not claim equivalence from a nonsignificant difference. Record failures/timeouts as unsuccessful according to a fixed protocol; provider infrastructure failures may be retried only per uniform rule and all cost counted.

### 5.7 Planned result tables (empty; populate from scripts only)

**Table 1. Main results (three seeds, fixed budgets)**

| Method | RepairBench success ↑ | Recovery ↑ | Healthy regression ↓ | HotpotQA joint F1 ↑ | MARBLE score ↑ | Opt. worker tokens ↓ | Critic USD ↓ |
|---|---:|---:|---:|---:|---:|---:|---:|
| Static | TBD | TBD | TBD | TBD | TBD | 0 | 0 |
| AgentGrad | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| GRSE/MASkills | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| Raw-history harness search | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| AgentKarma | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

**Table 2. Attribution and calibration**: method × node Hit@1, edge Hit@1, multi-fault F1, MRR, healthy false-positive, probe cost, ranking Spearman.  
**Table 3. Ablations**: no history, provisional only, no version reset, no influence, no pair probes, lowest-karma, prompt-only, full; final score, AUC, costs.  
**Table 4. Transfer and scaling**: source/target network, frozen checkpoint, number of agents, baseline/after, CI, cost.  
**Table 5. Patch audit**: operator, attempted, accepted, rejected by guard, failed validation, mean uplift, regression.

### 5.8 Planned figures

1. Method overview: five-agent DAG, event-level graph, signed provisional votes, selected probes, two-channel evidence ledger, prioritized patch and validation loop. Distinguish offline Claude from frozen deployment. No fabricated metric labels.
2. Main performance vs optimization budget curves, shared x-axis worker task-equivalents or tokens, separate critic cost panel, confidence bands across independent runs. Plot static baseline.
3. Reputation versus actual repair uplift: scatter/rank plot with sample counts and uncertainty; optionally node/edge heatmap across versions. Do not imply score increases equal task gains.
4. Factorial interaction: four paired conditions per fault stratum, confidence intervals and interaction contrast.
5. Localization confusion matrix (producer vs consumer vs edge vs verifier), healthy abstention and coverage.
6. Before/after real trace case study, redacted IDs, actual accepted patch diff and held-out outcomes; include an unsuccessful case in appendix.

All empirical charts must originate from saved JSONL/CSV/Parquet, include run identifiers and be reproducible via a script. Conceptual figures may be drawn separately, explicitly marked schematic.

## 6. Limitations and decision gates

Critic bias and correlated errors, partial dependency logs, replay stochasticity, task contamination, synthetic fault realism, version drift, cost of frontier calls, and weak worker capabilities may undermine gains. A replacement can rescue a failure without identifying its originating cause. Scores are not trust certificates; the method is not a security guarantee. Patch search can overfit dev or exploit evaluator loopholes; isolate evaluators and inspect diffs. Full-code patches have broader capacity than prompt-only methods; compare full-scope raw-history search. If no robust incremental benefit from ledger, report the negative result and consider limiting to diagnostic calibration rather than claiming a new optimizer. If public benchmark fails to improve, do not generalize synthetic success. If related-work audit finds equivalent methods, revise the contribution before large runs.

## References (verified discovery links; confirm full bibliographic metadata and licenses before final manuscript)

[1] Cemri et al. Why Do Multi-Agent LLM Systems Fail? NeurIPS 2025. https://arxiv.org/abs/2503.13657  
[2] C. Wu et al. Securing Multi-Agent Systems Against Corruptions via Node Contribution Backpropagation. ICML 2026. https://proceedings.mlr.press/v306/wu26cc.html  
[3] Zhu et al. Talk, Judge, Cooperate: Gossip-Driven Indirect Reciprocity in Self-Interested LLM Agents. ICML 2026. https://proceedings.mlr.press/v306/zhu26ac.html  
[4] Chu et al. AgentGrad: Intervention-guided Prompt Optimization for Multi-Agent Systems. 2026. https://arxiv.org/abs/2609.08572  
[5] B. Wu et al. From Interaction Trajectories to Prompt Rules: Credit Assignment for Multi-Agent Prompt Optimization. ICML 2026. https://proceedings.mlr.press/v306/wu26bp.html  
[6] Yao et al. MASkills: Continual Skills Optimization for Multi-Agent LLM Systems. Findings of EMNLP 2026. https://aclanthology.org/2026.findings-emnlp.1453/  
[7] Ma et al. Which Agent's Skill Should Change? Group-Relative Credit Assignment for Evolving Multi-Agent Teams. 2026 preprint. https://arxiv.org/abs/2610.27227  
[8] Chen et al. TRACE-MAS: Diagnosing and Repairing Collaboration Failures in Multi-Agent Systems. 2026 preprint. https://arxiv.org/abs/2611.23362  
[9] Sparks of Weight-Space Programming. 2026. https://rikiyat.github.io/blog/weight-space-programming/ (inspiration; verify author attribution before citation).  
[10] MultiAgentBench: Evaluating the Collaboration and Competition of LLM Agents. ACL 2025. https://aclanthology.org/2025.acl-long.421/ ; https://github.com/ulab-uiuc/MARBLE  
[11] AEGIS: Automated Error Generation and Identification for Multi-Agent Systems. 2025. https://arxiv.org/abs/2509.14295  
[12] DoVer: Intervention-Driven Auto Debugging for LLM Multi-Agent Systems. https://arxiv.org/abs/2512.06749  
[13] Automated Design of Agentic Systems. https://arxiv.org/abs/2408.08435  
[14] Zhang et al. SwarmAgentic: Towards Fully Automated Agentic System Generation via Swarm Intelligence. https://arxiv.org/abs/2506.15672  
[15] Lee et al. Meta-Harness: End-to-End Optimization of Model Harnesses. https://arxiv.org/abs/2603.28052  
[16] Yang et al. HotpotQA: A Dataset for Diverse, Explainable Multi-hop Question Answering. EMNLP 2018. https://aclanthology.org/D18-1259/ ; https://github.com/hotpotqa/hotpot  
[17] Qwen3-8B model card. https://huggingface.co/Qwen/Qwen3-8B
