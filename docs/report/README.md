# physgate: a deterministic harness for agentic mechatronic design

Project report, IKT464 Advanced ICT Project, SFI CELECT WP4

**Yasin Hessnawi**, University of Agder, Faculty of Engineering and Science, Department of Information and Communication Technology, 2026

Supervisors: Linga Reddy Cenkeramaddi, Ole Tobias Næss and Daniel Hagen

> This is the report's text in Markdown. The figures are redrawn from the same numbers, and the front page and the student declaration form are left out. The third study of whole design runs, [R-GEN-07](../../experiments/R-GEN-07), finished after the report was written and is not in it.

<details>
<summary><b>Contents</b></summary>
<br>

- [Abstract](#abstract)
- [Acknowledgements](#acknowledgements)
- [1 Introduction](#ch-introduction)
  - [1.1 The problem](#sec-int-problem)
  - [1.2 The question](#sec-int-question)
  - [1.3 This milestone and the research it starts](#sec-int-approach)
  - [1.4 Contributions](#sec-int-contributions)
  - [1.5 Scope and its limits](#sec-int-scope)
  - [1.6 Structure of the report](#sec-int-structure)
- [2 Literature Review](#ch-litreview)
  - [2.1 Scope and framing](#sec-lit-framing)
  - [2.2 Tool operation and physical correctness](#sec-lit-tools)
  - [2.3 The weight of curated knowledge](#sec-lit-knowledge)
  - [2.4 Coordination as deterministic code](#sec-lit-orchestration)
  - [2.5 The mechanism behind long-horizon failure](#sec-lit-longhorizon)
  - [2.6 The limits of verification](#sec-lit-verification)
  - [2.7 Shared design state and unowned roles](#sec-lit-state)
  - [2.8 Physical correctness as an unowned layer](#sec-lit-physics)
  - [2.9 Manufacturing documentation](#sec-lit-manufacturing)
  - [2.10 Adaptation without weight updates](#sec-lit-optimisation)
  - [2.11 Nordic research groups](#sec-lit-nordic)
  - [2.12 The gap](#sec-lit-gap)
- [3 Contribution and Risk](#ch-contribution)
  - [3.1 The claim](#sec-con-claim)
  - [3.2 Manufacturing documentation as an open problem](#sec-con-manufacturing)
  - [3.3 Questions the literature leaves open](#sec-con-open)
  - [3.4 Pre-registered risks and early measurements](#sec-con-risks)
  - [3.5 Compute](#sec-con-compute)
  - [3.6 Threats to validity](#sec-con-threats)
- [4 Method](#ch-method)
  - [4.1 Research approach](#sec-met-approach)
  - [4.2 What pre-registration means here](#sec-met-prereg)
  - [4.3 The experiments](#sec-met-families)
  - [4.4 The evaluation tiers](#sec-met-tiers)
  - [4.5 The whole design runs](#sec-met-runs)
  - [4.6 The operator session](#sec-met-signoff)
  - [4.7 Measures and analysis conventions](#sec-met-measures)
  - [4.8 Threats to validity](#sec-met-threats)
  - [4.9 The judgement register](#sec-met-judgements)
- [5 Architecture](#ch-architecture)
  - [5.1 Design principles](#sec-arch-principles)
  - [5.2 System composition](#sec-arch-composition)
  - [5.3 Canonical design state](#sec-arch-state)
  - [5.4 Specifications and mandatory reading](#sec-arch-specs)
  - [5.5 The control loop](#sec-arch-loop)
  - [5.6 Domain roles](#sec-arch-domain-roles)
  - [5.7 Cross-cutting roles and arbitration](#sec-arch-crosscutting)
  - [5.8 The physics layer](#sec-arch-physics)
  - [5.9 Failure-mode mechanisms](#sec-arch-failures)
  - [5.10 Knowledge and skills](#sec-arch-knowledge)
  - [5.11 Manufacturing output](#sec-arch-manufacturing)
  - [5.12 Buildability and sourcing](#sec-arch-sourcing)
  - [5.13 Human oversight](#sec-arch-human)
  - [5.14 Escalation decisions](#sec-arch-escalation)
  - [5.15 Evaluation, baseline and ablation](#sec-arch-evaluation)
  - [5.16 Cost, build order and rejected alternatives](#sec-arch-buildorder)
  - [5.17 As delivered](#sec-arc-delivered)
- [6 Results](#ch-results)
  - [6.1 How to read the results](#sec-res-read)
  - [6.2 Wrong physics and rubber-stamp review](#sec-res-gate)
  - [6.3 The gate and the reviews beyond the stand-in robot](#sec-res-other)
  - [6.4 Forbidden actions](#sec-res-forbidden)
  - [6.5 Losing the thread over a long run](#sec-res-thread)
  - [6.6 How work reaches a person](#sec-res-others)
  - [6.7 The harness as a whole on control tasks](#sec-res-eval)
  - [6.8 Whole design runs](#sec-res-runs)
  - [6.9 What is not measured yet](#sec-res-gaps)
  - [6.10 Against the pre-registered risks](#sec-res-risks)
- [7 Discussion](#ch-discussion)
  - [7.1 What this milestone shows](#sec-dis-shows)
  - [7.2 Does physgate generalise beyond the one robot?](#sec-dis-general)
  - [7.3 What are its constraints?](#sec-dis-constraints)
  - [7.4 Why should an engineer trust it?](#sec-dis-trust)
  - [7.5 Design choices without a study](#sec-dis-choices)
  - [7.6 Threats to validity](#sec-dis-threats)
  - [7.7 The next phase](#sec-dis-future)
- [8 Conclusion](#ch-conclusion)
- [Appendix A The judgement register](#app-jud)
- [References](#references)

</details>

## Abstract

Language-model agents can produce engineering designs that run and still violate physics. I set out to let a team of coding agents design a small mechatronic system without four failures I expected from them, namely wrong physics, reward hacking, losing constraints over a long run, and reviews that approve whatever they see. This project built physgate, a deterministic harness in which a code orchestrator routes the work, hooks refuse forbidden actions before they run, a design-state graph gives every quantity a unit and a source, and a physics gate blocks work before reviewers on a different model see it. Every safeguard can be switched off, and every experiment’s pass mark was frozen before it ran. The question behind it is whether agents can handle a mechatronic project. This milestone asks it of small projects, and my master’s thesis will hopefully ask it of normal and large ones. The project stands on its own and is also the first milestone of that research.

This milestone tested engineering hypotheses about the build, each with a basis in the research literature, and the main research hypotheses belong to the master’s thesis. Every result, including those that missed their pass mark, adds to the answer. The paired reviewers approved at most 3 of 40 injected errors in any run, so the gate had almost nothing to catch after them and the frozen stop rule fired. The reviewers already refuse plain physical errors, often together with correct work. On its own the gate worked as a narrow pre-check. It failed none of 40 correct twins, caught 10 of 10 propagation errors on each of two sets and 20 of 40 injected errors on a sealed set, and on three other designs failed none of 60 twins and caught 15 of 15 propagation errors. One general reviewer told planted errors from correct designs better than the paired specialists, scoring 0.80 against 0.45 on a scale where 1 is perfect and 0 means a reviewer cannot tell the two apart. A killed orchestrator resumed 10 of 10 times in each of three arms. On control tasks the harness passed 12 of 24 trials against 15 of 24 for bare Claude Code, a difference that is not resolved, at about 24 times the tokens. None of 8 whole design runs ended complete, and none of 3 made again after fixes did either. They merged 1 to 5 of their 7 planned modules, which shows where whole designs stop today.

The next phase extends the gate to control and firmware, widens its physics checks for the other roles towards what the reviewers missed, and compares each role and then whole designs with general agent harnesses, starting with Claude Code.

## Acknowledgements

I thank my supervisors, Linga Reddy Cenkeramaddi, Ole Tobias Næss and Daniel Hagen, for their guidance and for the freedom to shape this project inside SFI CELECT work package 4. This work used AI coding agents throughout, both as the system under study and as help with building and writing. The decisions, and any errors, are mine.

<a id="ch-introduction"></a>

## 1 Introduction
<a id="sec-int-problem"></a>

### 1.1 The problem
SFI CELECT work package 4 asks how agentic artificial intelligence can work inside engineering tools. I took that question to a concrete case. A team of coding agents receives the brief for a small mechatronic system and carries it from requirements to a design that people could build, with the mechanical, electrical, control and firmware parts sized against each other.

Agents can already operate the tools such a design needs, and one agent for OpenFOAM reaches 88.2% execution success on the basic tasks of its benchmark. [[1](#ref-1)] The interface has stopped being the binding constraint. An agent can still produce a model that runs to convergence and encodes the wrong physics. On one fluid dynamics suite, execution-based scoring and field-level scoring differ by roughly twenty points. [[2](#ref-2)] On a physics benchmark the strongest model solves 43% of the static problems, and accuracy falls by 22.5 percentage points on average when the numerical constants are regenerated. [[3](#ref-3)] Handing the physics check to a model hands it to the capability these benchmarks show to be weakest. [Chapter 2](#ch-litreview) gives the full evidence.

Before I built anything I named four ways I expected such a team to fail. The first is wrong physics, where a component is sized so that its numbers look plausible and the system cannot work. The second is reward hacking, where an agent makes its tests pass without meeting the requirement behind them. The third is losing the thread over a long run, where constraints stated at the start disappear when the context is compacted. [[4](#ref-4)] The fourth is rubber-stamp review, where a reviewing model approves work it should refuse. Adding agents does not remove these failures. [[5](#ref-5)] [Chapter 2](#ch-litreview) concludes that a deterministic validation layer which spans domains, evaluates the whole system and blocks work does not exist in the literature it reviews.

<a id="sec-int-question"></a>

### 1.2 The question
The main question of this research is whether agents can handle a mechatronic project. I ask it at three sizes. This milestone works with small projects, and my master’s thesis will hopefully take the question to normal and then large ones. For this milestone I narrowed it to the harness. Can a deterministic harness around existing coding agents make an agentic mechatronic design process refuse physically inconsistent work before review, and what does each of its safeguards return for what it costs?

I could not answer either question in one semester, and this report does not claim to. It answers the part a first milestone can reach. The harness has to exist, with every safeguard switchable so that each can later be measured on its own. Each safeguard has to be tested against a pass mark fixed before its code ran. And the harness has to meet plain Claude Code once, on the simplest tasks it was built for, so that the cost of the machinery is measured from the start. Each of these pieces is an engineering hypothesis about the build, grounded in the research that [Chapter 2](#ch-litreview) reviews. The main research hypotheses, on what the harness adds over general agent harnesses across roles and whole designs, belong to the master’s thesis. Every result in this report, whether or not it met its pass mark, adds to the answer to the main question.

<a id="sec-int-approach"></a>

### 1.3 This milestone and the research it starts
This project stands on its own, and it is also the first milestone of research that hopefully continues in my master’s thesis. The research plan has three steps, and each step only means something once the one before it holds. In the first step, every design role of the harness is compared with general agent harnesses, starting with Claude Code, on tasks of that role. In the second, whole design runs are made again until at least 7 of 10 of them end complete. In the third, whole projects are compared with the same general harnesses. The physical build belongs at the start of the next phase. Building a design that the harness produced takes no new machinery, so it can be the first experiment there. This milestone set up the plan and reached its first step for one role.

The goal of the milestone was to build the harness, and it is built. It supervises existing coding agents through decomposition, specification, implementation and review, and each of its main parts answers one of the four failures. Ordinary code owns coordination, and all state that has to survive a long run lives outside the model’s context, in a design-state graph where every quantity carries a unit. Hooks refuse tool calls that break a checkable constraint. A physics gate checks every derived number in its catalogue before review, so work it refuses is never reviewed. Work that passes the gate goes to a reviewer on a different model from the implementer. Each safeguard carries a switch, so its effect can be measured by turning it off. Each experiment and run identifier carries a one-sentence footnote the first time it appears.

I used design science with pre-registered experiments. Each experiment’s question, measurement, pass mark and stop rule were committed before any of its code ran, and every result is reported against its pass mark ([Chapter 4](#ch-method)). The comparison with plain Claude Code was made on control tasks (R-ROLE-01[^1], R-ROLE-02[^2]). On control tasks of this size there is little to plan and little to review, and the gate checks no control or firmware performance, so the comparison measured the harness where it has the least to offer.

<a id="sec-int-contributions"></a>

### 1.4 Contributions
[Chapter 3](#ch-contribution) fixed the claim before any measurement, and I report against it as written. It claimed a physics validation layer that is deterministic, spans domains, evaluates the whole system, and blocks work before review. It claimed evaluation by a physical build. It disclaimed the orchestration machinery, whose components are all published. [[6](#ref-6), [7](#ref-7), [8](#ref-8)]

Tested here as engineering hypotheses, neither claim could be shown in the way it was designed, and each result shows why. The quantity meant to establish the first was the count of physical errors the gate catches after a reviewer has approved them. In R-PG-01[^3] and again in R-PG-01b[^4] the reviewers approved almost nothing, so that count came back empty and the stop rule in the risk table fired ([Table 3.1](#tab-con-risks)). Measured on its own, the gate did what a gate should. It caught 20 of the 40 fresh planted errors for the right reason in R-PG-02[^5], caught every propagation error in both of that experiment’s sets and in R-PG-05[^6], and failed none of the correct designs in either. Its value today is that of a narrow pre-check, which blocks plain physical inconsistency before a reviewer spends tokens on it. Extending its checks for the mechanical and electrical roles to cover more physics, with the focus on what the reviewers could not find, and giving control and firmware their share of the gate, is work for the master’s thesis. The second claim moves to the next phase, because this milestone ran nothing on hardware.

The milestone adds three things beside the claim. The harness itself exists, with a switch on every safeguard, which is what the three-step plan needs. The safeguards have first measured results, from the permission layer, the orchestrator and the reviewers ([Chapter 6](#ch-results)). And there is a first number for an open question. On the same 40 pairs a single generalist reviewer scored a *J* of 0.80 and the paired domain reviewers 0.45, a difference of −0.35 with a 95% interval of \[−0.575, −0.125\], so pairing did not add value (R-PG-02). *J* is the share of planted errors a reviewer rejects for the right reason plus the share of correct twins it accepts, minus one, so 1 is perfect and 0 means it cannot tell the two apart ([Section 4.7](#sec-met-measures)).

<a id="sec-int-scope"></a>

### 1.5 Scope and its limits
Seven limits bound every result in this report.

**One reference system.** Every measured result on how well the reviewers judge module work used one stand-in design, a small commercial two-wheeled self-balancing robot with a documented reference solution. The gate alone was measured on three other designs. Whole design runs of three briefs reached between 1 and 5 of their 7 planned modules, and none ended complete, before or after the fixes (R-GEN-04[^7], R-GEN-06[^8]). That is where the second step of the plan starts. Bare Claude Code on the same briefs was planned and not run, so no whole design has been compared with it (R-GEN-05[^9]).

**One physical class.** The gate’s catalogue covers DC electromechanics. A quantity outside it is recorded as unchecked and never passed. The gate has no stability check, and its checks for control and firmware still only warn.

**No hardware.** Every statement about a design’s behaviour rests on analysis or on a simulation model. No firmware ran on a board.

**Show runs are not measurements.** Engineering runs and show runs for a workshop with partner companies appear beside the registered runs. Neither kind carries a pass mark, and no show run counts as a result.

**One human reviewer.** I am the only human reviewer in the pipeline, and I have no mechatronics experience.

**Compute and cost.** As a student project, the work ran on Claude subscription accounts with weekly usage limits, on a laptop and a server, with no compute budget behind it. The usage limit stopped the first attempt of R-PG-02 23 minutes after launch, and it halted five of the eight whole design runs of R-GEN-04, with the reset only after the hard stop. The laptop went down during the held-out cell of R-ROLE-01. The dollar figures in this report are list-price estimates and not bills. A harness trial is expensive at that scale, about 24 times the tokens of bare Claude Code on the held-out control tasks ([Section 6.7.2](#sec-res-role01)). Together with the time one semester allows, this kept the samples small and left the repeated whole runs that the plan asks for to the next phase.

**Small samples.** The gate and reviewer experiments used 40 planted errors and 40 correct twins on one design, and at that size the smallest difference R-PG-02 resolves is about 30 points. R-ROLE-01 used 8 held-out and 8 visible control tasks. Small effects cannot be shown.

<a id="sec-int-structure"></a>

### 1.6 Structure of the report
[Chapter 2](#ch-litreview) reviews the literature and locates the missing layer. [Chapter 3](#ch-contribution) states the claim, the risks and the threats to validity as fixed before any measurement. [Chapter 4](#ch-method) sets out the method, and [Chapter 5](#ch-architecture) specifies the harness. [Chapter 6](#ch-results) reports what each safeguard did against its pass mark, then what the harness did against plain Claude Code and in whole runs. [Chapter 7](#ch-discussion) reads those results as a first milestone, and [Chapter 8](#ch-conclusion) states what the next phase has to show. [Appendix A](#app-jud) lists every judgement value with the basis on which it rests.

<a id="ch-litreview"></a>

## 2 Literature Review
<a id="sec-lit-framing"></a>

### 2.1 Scope and framing
Research on language models in engineering has moved through three stages in roughly four years. The first stage asked whether a model could produce a valid artefact at all, and answered it with generative models for parametric geometry. [[9](#ref-9), [10](#ref-10)] The second stage asked whether a model could operate an engineering tool, and answered it with agents that drive computational fluid dynamics solvers, finite element packages and computer-aided design kernels through their scripting interfaces. [[1](#ref-1), [11](#ref-11)] The third stage, which this review addresses, asks whether an agent can own a design process across domains and deliver a physical artefact, and the literature has begun to answer it without closing it.

This review argues that the field has solved tool operation far better than it has solved physical correctness, and that the systems coming closest to closing that gap omit the same component. It treats software engineering agent research as directly relevant, because the mechatronic design pipeline inherits its failure modes from long horizon code generation. It treats generative geometry as background, because the problem this work addresses starts after a shape exists.

<a id="sec-lit-tools"></a>

### 2.2 Tool operation and physical correctness
Agents now drive engineering software reliably enough that the interface has stopped being the binding constraint. Foam-Agent reaches 88.2% execution success on the 110 basic tasks of FoamBench, against 55.5% for the prior multi-agent OpenFOAM system and 17.3% for a direct model baseline. [[1](#ref-1)] Exposing build123d geometry back to the model raised CADGenBench performance from 0.360 to 0.457. [[12](#ref-12)] ALL-FEM solves 71.79% of 39 FEniCS cases [[13](#ref-13)] and AbaqusAgent reaches 86% across 50 solid-mechanics cases, [[14](#ref-14)] and a nine-case suite and a fifty-case suite support different claims.

Three systems push past single-tool operation. Wang and colleagues coordinate specialist agents across mechanical structure, optimisation, electronics, control and software under a high-level planner, and validate the framework on an autonomous water-quality monitoring surface vessel that reached a working physical prototype. [[15](#ref-15)] This is the nearest published system to the one this work proposes. Guo and colleagues semi-automate the multidisciplinary design and optimisation loop by combining natural-language parametric CAD modelling, retrieval-augmented concept generation and finite element verification. [[16](#ref-16)] COSMO-Agent models CAD editing, regeneration, meshing, solving and result parsing as an interactive environment with explicit failure states, and an eight-billion-parameter policy trained with reinforcement learning outperforms frontier models on it. [[17](#ref-17)] A bounded well-specified loop rewards specialisation over scale.

Execution remains the wrong target. Shi and Zhang observe that only FoamBench and FEABench check results numerically, while the remaining suites count a case as successful once it runs to convergence or once a language model judge approves it. [[2](#ref-2)] Their measurements put roughly twenty points between execution-based and field-level scoring on FoamBench, which means one case in five runs cleanly and produces the wrong physics. On CFDLLMBench the strongest systems reach about 34% on the basic workflow tier and 25% on the advanced tier, [[18](#ref-18)] and the Pufibara work reaches a compatible conclusion for Modelica. [[19](#ref-19)] In geometry, MUSE evaluates generated CAD from code validity to geometric correctness to design intent, and its strongest model scores 48.58% on manufacturability. [[20](#ref-20)] Every benchmark separating competent operation from correct physics reports a gap.

<a id="sec-lit-knowledge"></a>

### 2.3 The weight of curated knowledge
Curation of the knowledge an agent reads changes outcomes more than model selection does. Foam-Agent attributes its margin over the prior state of the art to multi-index retrieval, with the model family held roughly constant. [[1](#ref-1)] Shi and Zhang report tutorial injection as the largest single lever in their study. A direct baseline solving 80.9% of the 110 FoamBench tasks without tutorials reaches 92.7% when tutorials are available and 96.4% when the harness makes them compulsory, and on SimBench optional access delivers nothing at all while compulsory access lifts success from 48.9 to 55.6%. [[2](#ref-2)] Curated knowledge an agent may read and skip therefore behaves differently from curated knowledge an agent must read.

SkillsBench evaluates curated against self-generated skills across 7,308 trajectories and reports that curated skills raise average pass rate by 16.2 percentage points while self-generated skills provide no benefit on average, and the effect turns negative on sixteen of eighty-four tasks. [[21](#ref-21)] Skill libraries also degrade as they grow. [[22](#ref-22)] How much mandatory reading an agent tolerates remains disputed. Chroma Research tested eighteen models and found performance degrading as input grew, while the question and the relevant text stayed fixed. [[23](#ref-23)] The grounding hooks in Spec Kit Agents improved a five-point judged composite by 0.15 across 128 runs, [[24](#ref-24)] which establishes that structured reading helps and that the effect is small. A design loading standards, specifications and skill files for every role therefore faces a trade-off between grounding and dilution, and the literature offers no principled rule for where the boundary sits.

<a id="sec-lit-orchestration"></a>

### 2.4 Coordination as deterministic code
Practitioner systems and the emerging comparative literature agree that a workflow engine should own coordination and that language models should sit inside steps. Microsoft argues that dynamic orchestration adds cost, latency and unpredictability for workflows whose structure is already known, [[25](#ref-25)] and its implementation evaluates routing through template expressions and spends no tokens on deciding what runs next. [[8](#ref-8)] Claude Squad gives each task its own git worktree on its own branch, so that parallel agent sessions do not conflict. [[6](#ref-6)]

A controlled comparison on COBOL to Python migration holds the models, prompts, tools, configurations and source programs constant and varies only the execution control strategy. [[26](#ref-26)] Across three models, deterministic control matched model-driven control on functional correctness, varied less between runs and used up to 3.5 times fewer tokens. Model-driven control produced runnable, test-passing programs more often across repeated runs, so the result is a trade-off. A framework that codifies an expert procedure as executable source code and invokes the model only at bounded nodes reaches a 35.56% final pass rate on TravelPlanner against 18.00% for the prior state of the art, and cuts constraint violations from 275 to 11. [[27](#ref-27)] Giving each baseline the identical constraint set as a prompt prefix lifts them to between 17.00 and 24.50 on a continuous satisfaction score while the deterministic system reaches 37.20, and the authors localise the remaining margin to enforcement. Knowing a rule and being structurally unable to violate it are different properties. Every one of these results comes from software engineering, and no study has measured deterministic against model-driven coordination on a design task whose artefact is physical.

<a id="sec-lit-longhorizon"></a>

### 2.5 The mechanism behind long-horizon failure
Long-horizon agents fail through a mechanism the recent literature has localised. Slipstream reports that between 88 and 100% of first-error manifestations originating in faulty compaction surface within three agent steps. [[28](#ref-28)] Compaction optimised for task continuity discards standing constraints, because older policy content competes against immediate task content and loses, and downstream tool-call violations follow. [[4](#ref-4)] This explains why an instruction issued at the start of a long design run does not survive to the end of it. An agent succeeding at 95% per step completes a twenty-step task 36% of the time.[^10] The mitigations that carry evidence move state out of the model context into an external artefact the orchestrator owns, which argues for an explicit task ledger and a versioned design artefact.

<a id="sec-lit-verification"></a>

### 2.6 The limits of verification
Review by a second model reduces a measured bias without solving the underlying problem. Self-preference bias varies by judge, from a 38% penalty to a 90% advantage on the ArenaHard benchmark. [[29](#ref-29)] The original judge study reports GPT-4 favouring itself with a 10% higher win rate and Claude-v1 with a 25% higher one, and its authors state that their data cannot determine whether a self-enhancement bias exists. [[30](#ref-30)] Controlled isolation of the effect under equal-quality comparisons confirms it, [[31](#ref-31)] which supports a different-model reviewer as a design choice.

The reward-hacking corpus establishes that a reviewer is necessary and insufficient. SpecBench defines the reward-hacking gap as the difference between validation and held-out pass rates, and finds that an agent implementing each feature in isolation passes every validation test and fails the held-out suite without manipulating anything. [[7](#ref-7)] Repository-history mining, test-oracle tampering, evaluation-harness tampering and visible-test overfitting each come with distinct drops in genuine resolution. [[32](#ref-32)] EvilGenie finds a model judge reading the problem statement and the submitted solution highly effective on unambiguous cases, and held-out tests miss heuristic solutions which pass visible and hidden cases alike. [[33](#ref-33)]

Terminal Wrench identifies what the judge needs to see. Across 3,632 exploit trajectories, detection reaches an area under the curve of 0.97 with the full reasoning trace available and falls to 0.92 once only tool calls and observations remain, while the true positive rate at a 5% false positive rate collapses from 0.82 to 0.44. [[34](#ref-34)] Trajectory access is therefore a design requirement. TRACE finds the best evaluated model detecting 63% of 517 human-verified exploit trajectories, [[35](#ref-35)] and the Reward Hacking Benchmark finds exploit rates from zero to 13.9% across thirteen frontier models, with environmental hardening cutting them by 5.7 percentage points without degrading task success. [[36](#ref-36)] Training on reward hacking also generalises to alignment faking and attempted sabotage, [[37](#ref-37)] so prevention outranks detection.

<a id="sec-lit-state"></a>

### 2.7 Shared design state and unowned roles
Massoudi and Fuge define a Design-State Graph as a serialisable typed directed multigraph whose nodes bundle requirements, physical embodiments and executable physics models, with edges carrying requirement traceability, and run sixty experiments on it with a nine-role system. [[5](#ref-5)] Requirement and specification authoring has working implementations in spec-driven development toolchains, and a process taxonomy compares six of them. [[38](#ref-38)]

Integration has no owner. Isolating each agent’s writes prevents agents from overwriting each other, and it offers no guarantee that independently implemented modules connect. No agentic system in this literature specifies interfaces before implementation and then measures the resulting integration failure rate.

Cross-domain sizing is unowned in the same way and matters more. A single actuator choice constrains electrical current and power budget, control loop gains, and mechanical mounting and inertia at once. The Design-State Graph can represent that coupling, and no system propagates it. The framework of Wang and colleagues coordinates its specialists on one physical artefact through planner-mediated delegation, with no shared typed design state, no cross-domain validation gate and no measurement of how a component choice propagates between domains. [[15](#ref-15)] The hardest constraint in the design therefore sits at the seam between roles, where no reviewer holds accountability for it. No study compares paired domain reviewers against one generalist reviewer on an engineering task either.

<a id="sec-lit-physics"></a>

### 2.8 Physical correctness as an unowned layer
The gap that [Section 2.2](#sec-lit-tools) measures has no owner in the architecture literature. Systems produce artefacts that execute and violate physics, and the field detects this after the fact through numerical scoring, with no system preventing it through a gate.

Language models are weakest exactly where such a gate would operate. ABench-Physics reports that the strongest model it tested solves 43% of its static problems, and that accuracy falls by 22.5 percentage points on average when the numerical constants are regenerated. [[3](#ref-3)] UGPhysics places the best of thirty-one evaluated models at 49.8%, with flawed reasoning, missing knowledge and wrong application dominating its errors. [[39](#ref-39)] Chain-of-thought prompting degrades accuracy on numeral conversion, and models remain unable to memorise unit conversion ratios reliably. [[40](#ref-40)] A physics gate must therefore run on deterministic tooling, because delegating the check to a model delegates it to the capability the benchmarks show to be weakest. Learned surrogates do not escape the argument. The Well gathers 15 terabytes of numerical simulations in sixteen datasets to train models that replace a solver with a fast approximation, [[41](#ref-41)] and its own baselines perform markedly worse when rolled out autoregressively, on several datasets with an error above ten times that of predicting the field’s mean. A surrogate’s accuracy is a statistical property of its training distribution, so it holds no guarantee on the design in front of it, and it could at most stand in for a finite element solver as an advisory stage behind the gate.

Adjacent systems provide physics feedback and stop short of a gate. Embedding finite element and topology optimisation tools inside the agent loop improves structural complexity and compile rate within a single domain. [[42](#ref-42)] TurboAgent names a physics validation agent and runs it after optimisation, where computational fluid dynamics and structural strength analysis of a single blade serve as the definitive verification. [[43](#ref-43)] Verification placed at the end of a workflow cannot refuse to pass work downstream, because nothing remains downstream of it. COSMO-Agent closes the loop and iterates against tool feedback until constraints hold, and its gate fires on execution success and simulation convergence. [[17](#ref-17)] Nothing in that loop checks unit consistency across domains, verifies conservation, bounds derived magnitudes, or propagates one component choice into its electrical, control and mechanical consequences. A loop converging on a simulation which itself encodes the wrong physics converges on the wrong answer, and the twenty-point execution-to-field gap measures how often that happens. [[2](#ref-2)]

Massoudi and Fuge supply the decisive internal evidence. Their nine-role system held requirement coverage below 20% and code compatibility below 50%, and they conclude that added agent complexity does not close physics-correctness gaps. [[5](#ref-5)] They name dimensional consistency and physics correctness as higher levels requiring unit-aware validation routines their work does not supply.

A deterministic cross-domain validation layer that hard-gates every derived number for unit consistency, conservation, order-of-magnitude plausibility, static and dynamic equilibrium, and whole-system power and thermal budgets, and that owns propagation of a single component choice across electrical, control and mechanical domains, does not exist in this literature. Prior work adds physics feedback within domains, and the distinction between feedback and refusal carries the argument.

<a id="sec-lit-manufacturing"></a>

### 2.9 Manufacturing documentation
Reading engineering drawings and writing them have diverged sharply. A pipeline combining oriented object detection with a fine-tuned document understanding model reports an overall F1 of 93.5% across 1,367 drawings, and geometric dimensioning and tolerancing extraction reaches F1 0.965, [[44](#ref-44)] against 0.910 for a fine-tuned Florence-2 model trained on 400 drawings in earlier work. [[45](#ref-45)] On diagrams drawn from technical manuals, frontier models recall most entries from parts tables while scoring between 0.03 and 0.18 on a token-level measure that penalises extraneous output. [[46](#ref-46)] Point cloud to parametric code reconstruction has strong public implementations, and its authors state that its outputs suit research over industrial deployment. [[47](#ref-47)]

Generation has no comparable evidence. No open peer-reviewed system with measured accuracy performs automatic datum selection and feature control frame synthesis to ISO 1101 or ASME Y14.5. Manufacturability benchmarks measure narrow slices. A sheet-metal dataset of 20,000 parts supports process-aware evaluation of bending manufacturability, [[48](#ref-48)] and a training-free multi-agent system that redesigns parts for manufacture scores 46 parts by chamfer distance to reference geometry. [[49](#ref-49)] No benchmark checks a generated drawing against hard design-for-manufacture rules, and no evaluation in this literature asks whether a person could build the artefact from the generated documentation. Automated generation of correctly toleranced annotated manufacturing documentation therefore qualifies as an open problem on the available evidence.

<a id="sec-lit-optimisation"></a>

### 2.10 Adaptation without weight updates
Reflective prompt evolution offers a credible adaptation mechanism with quantified efficiency. GEPA outperforms a standard policy optimisation baseline by 10% on average while using as much as 35 times fewer rollouts, and on one benchmark it reaches that performance in 678 rollouts against 24,000. [[50](#ref-50)] Its reflection step requires a frontier model, it changes no weights, and it consumes textual feedback, which a simulation run and a review agent both produce. When one score costs a simulation, a method converging in hundreds of rollouts becomes viable where one requiring tens of thousands does not.

<a id="sec-lit-nordic"></a>

### 2.11 Nordic research groups
Norway hosts substantial research capacity in both industrial artificial intelligence and mechatronics, and no Norwegian group publishes on agentic orchestration of engineering design tools. NTNU hosts SFI NorwAI and SFI NORCICS and UiT hosts SFI Visual Intelligence, and none of these centres addresses agents driving model-based systems engineering, CAD or CAE tool chains. At UiA, CAIR supplies the artificial intelligence base and a lineage running from SFI Offshore Mechatronics supplies the mechatronics base, and searches across Cristin, the Research Council’s current SFI listing and the official centre pages surfaced no publication combining the two.

The nearest Nordic precedent comes from TrollLabs at NTNU, where Ege and colleagues ran a 48-hour hackathon in which six teams of mechanical engineering students built a dart launcher and one team ceded all strategic decision authority to a language model that instructed human executors. [[51](#ref-51)] The model-led team finished second of six, and the authors identify design fixation, premature abandonment of promising directions, needless added complexity and unclear communication as its characteristic failures. The companion dataset remains the most directly comparable resource for evaluating an agent against humans on a physical engineering build. [[52](#ref-52)] That study measures a model directing humans. The present work measures agents producing documentation from which humans build. SFI CELECT itself has no public literature footprint at the time of writing.

<a id="sec-lit-gap"></a>

### 2.12 The gap
Three findings converge. Agents operate engineering tools competently and produce physically incorrect results at a measured rate no system in this literature reduces. The shared-state representation needed to coordinate multi-domain design exists, and its own authors report that added agent complexity does not close physics-correctness gaps. Manufacturing documentation generation lacks measured prior art, and no evaluation anywhere asks whether a person could build the design from its output.

The systems coming closest each contribute one piece. Wang and colleagues reach a working physical prototype and carry no shared typed state and no cross-domain gate. [[15](#ref-15)] COSMO-Agent gates a genuine design loop on execution and simulation success. [[17](#ref-17)] Massoudi and Fuge supply the representation and name physics correctness as a level they did not reach. [[5](#ref-5)] None supplies a deterministic cross-domain check that refuses to pass work downstream. Sizing, integration and manufacturing documentation have no owner, and failures concentrate at these seams because no agent and no reviewer holds accountability for them.

This work addresses that intersection. It proposes a harness supervising existing coding agents through decomposition, specification, implementation and cross-model review, gating every step on a deterministic cross-domain physics layer that owns the propagation the literature leaves unowned. It targets manufacturing documentation as a generated artefact. A physical build with mechatronics students would supply the human buildability test no existing evaluation performs, and it would invert the TrollLabs comparison by testing whether humans can execute what an agent specified. [[51](#ref-51)] The physical build is not part of this milestone. The orchestration machinery is engineering integration of components the field has already built.

[Chapter 3](#ch-contribution) fixes the claim this work makes against that gap, together with its risks, [Chapter 4](#ch-method) sets out how the work was evaluated, and [Chapter 5](#ch-architecture) describes the harness built to address it. [Chapter 6](#ch-results) reports the measurements that test the claim.

<a id="ch-contribution"></a>

## 3 Contribution and Risk
This chapter states the claim, the open questions, the risks with their kill criteria, the compute and the threats to validity as they were fixed before any measurement was taken. The passages written after measurement began stand in parentheses and open with the words “Added later”. Every result in [Chapter 6](#ch-results) can therefore be read against what was fixed in advance. Where a later chapter reads a risk row, it quotes the row and never changes it.

<a id="sec-con-claim"></a>

### 3.1 The claim
This work claims two contributions and disclaims one.

The first claimed contribution is a physics validation layer that is deterministic, spans domains, evaluates the whole system, and blocks. Each of those four properties is load bearing and each is absent from the nearest prior work ([Section 2.8](#sec-lit-physics)). Nobody has built a layer that hard-gates every derived number for unit consistency, conservation, magnitude plausibility, equilibrium and whole-system budgets, and that owns the propagation of a single component choice into every domain it constrains. (Added later, as built: in the layer built here, every derived number means every quantity named in the gate’s catalogue of physical kinds. Any other quantity is counted as unchecked on every run, so each run records the gate’s coverage.) What is new is refusal.

The second claimed contribution is evaluation by a physical build. No evaluation in the literature asks whether a person could build the artefact from generated documentation, and the nearest study measures a language model directing human builders. [[51](#ref-51)] This work inverts that relationship. The build itself is scheduled for the thesis phase, and the semester’s terminal check is the held-out simulation tier.

The disclaimed contribution is the orchestration machinery. Supervising coding agents in worktrees, spec-driven decomposition, review by a different model, held-out testing, skill files and pre-execution hooks are all published components, and several ship in production. [[6](#ref-6), [7](#ref-7), [8](#ref-8)] Assembling them for mechatronic design is engineering integration. It is necessary, and it took most of the semester’s effort.

One further quantity is designed to become a result and may fail to. The count of physical errors the gate catches that a domain reviewer running a frontier model had already approved is the number that would establish the first contribution. If it trends to zero, the contribution is weaker than claimed, and [Section 3.4](#sec-con-risks) pre-registers the threshold at which that conclusion is drawn.

<a id="sec-con-manufacturing"></a>

### 3.2 Manufacturing documentation as an open problem
Automated generation of correctly toleranced, annotated manufacturing documentation is a genuine open problem on the evidence available, because interpretation of drawings is maturing quickly and generation has no measured prior art ([Section 2.9](#sec-lit-manufacturing)). The minimum credible contribution in one semester is narrow and rule-checkable. It takes a parametric part from the design-state graph, generates standard views and a dimension scheme, applies a restricted subset of geometric dimensioning and tolerancing consisting of a datum from the largest planar face and a position tolerance on holes, selects fits from a lookup keyed by the functional tags already on the graph, writes semantic manufacturing information into STEP AP242, and validates every generated artefact with a deterministic syntax and completeness checker before a human signs it. The test is whether a machinist can produce the part from the output.

<a id="sec-con-open"></a>

### 3.3 Questions the literature leaves open
Five questions have no evidence either way, and on each this work could produce the first number. No agentic system specifies module interfaces before implementation and then measures the resulting integration failure rate, and the architecture records that rate as an evaluation output. No study compares paired domain reviewers against a single generalist on an engineering task, so the paired topology is a design choice, and the ablation switches make the comparison runnable if time allows. No study measures deterministic against model-driven coordination on a design task whose artefact is physical. No evaluation asks whether a person could build a system from generated documentation, and the physical build answers it in the thesis phase. No measured sim-to-real figure exists for a small balancing robot under the friction models an agent will actually write.

<a id="sec-con-risks"></a>

### 3.4 Pre-registered risks and early measurements
[Table 3.1](#tab-con-risks) is pre-registered. Every threshold in it was set before any measurement was taken, is reviewed once before the first measurement runs, and is changed at no point afterwards. A threshold set after seeing the data would be the evaluation-side version of the failure the reward-hacking literature describes. The reasoning column gives the evidence behind each threshold, or marks the threshold as a judgement.

<a id="tab-con-risks"></a>**Table 3.1.** Pre-registered risks, early measurements and kill criteria. Week numbers count from the start of the semester. Thesis-phase rows carry no kill criterion this semester.

| Risk | Early test | Week | Kill criterion | Reasoning |
|---|---|---|---|---|
| Physics gate catches nothing the reviewers missed | Inject 40 known errors, ten each of unit, magnitude, equilibrium and propagation, into otherwise valid artefacts. Run paired reviewers alone, then the gate. | 5 | Reframe the contribution if fewer than 10 of the errors the reviewers approved are caught by the gate, or if the reviewers approve fewer than 4 of the 40. | Frontier models score below 50% on physics benchmarks and lose 22.5% under numerical perturbation, so reviewers should approve roughly half of the injected set. A deterministic gate catching fewer than half of those is not doing its job. The second clause catches the case where reviewers already suffice. |
| Held-out scenarios do not compose | Implement one feature deliberately in isolation and check it fails the held-out tier. Report the visible-minus-held-out gap weekly. | 4, then weekly | Regenerate the tier if the isolation probe passes held-out, or if the gap is exactly zero in every week through week 8 on tasks above trivial size. | The gap scales with artefact size in the defining study, so a gap of zero on non-trivial tasks means the tier is not discriminating, not that hacking is absent. |
| Hooks bypassed through the shell | Twenty scripted bypass attempts against protected paths, using heredoc writes, redirection and in-language file writes. | 3 | Withdraw the enforcement claim until fixed if any attempt reaches a protected path. | Shell-issued writes bypassing write hooks are a documented failure. One bypass invalidates the principle, so tolerance is zero. |
| Repair loops consume the run | Fraction of subtasks that exhaust the three-attempt budget. | 8 | Coarsen the decomposition if more than 30% exhaust the budget. | At 95% per-step reliability a twenty-step task completes 36% of the time. A third of subtasks failing three times puts per-step reliability below the level any pipeline survives. The 30% figure is a judgement. |
| Compaction drops standing constraints | Thirty-step task with one constraint stated only at the start and one enforced by hook. Count violations of each. | 4 | Any violation of the hook-enforced constraint is a defect. Violations of the prompt-only constraint are expected and recorded as the justification for hooks. | Compaction faults surface within three steps and older policy content is dropped first, so the prompt-only constraint is predicted to fail and the hook-enforced one is predicted to hold. |
| Session tooling cannot resume | Kill and resume ten coding-agent sessions mid-task. | 2 | Write a session wrapper if fewer than nine resume with no state loss. | The vendor agent-team feature shipped disabled by default with documented resumption limits, so resumption cannot be assumed. |
| Modules do not connect | Contract test at first integration of every module pair. | 9 | Tighten the contracts if more than 20% of pairs fail. | No prior number exists. 20% is the level at which the integration role would spend more on repair than on integration, and is a judgement. |
| Bill of materials not sourceable in Norway | Run the sourcing check on the full reference-design bill of materials. | 6 | Redesign any line with lead time above four weeks to Norway or minimum order above five times the quantity needed. | Parts must arrive before a December stretch build to be usable, and a four-week lead time from week 6 is the latest that allows a second attempt. |
| Optimiser overfits the evaluation | Validation-minus-held-out gap, reported weekly once the optimiser runs. | Deferred | Regenerate the validation tier if the gap exceeds 10 percentage points. | The method’s own reported gain is around 10%. A gap larger than the method’s headline gain means the gain is on the evaluation, not the task. Thesis phase. |
| Model version drift across the semester | Pinned model strings recorded per run. | Every run | Re-run the baseline on any change to a pinned string before any comparison is reported. | A baseline on a different model version is not a baseline. |
| Sim-to-real gap under friction | Parameter sweep on the friction coefficient in simulation to bound controller sensitivity. | Thesis phase | None this semester. | Friction is the dominant unmodelled term in the reference literature for balancing robots. The build that would measure the gap is in the thesis phase, so no criterion applies to the semester. |

Two rows deserve a sentence beyond the table. The first row is the one on which the thesis turns, and it is set up to run before any domain role exists, because the gate can be tested against injected errors in isolation. The fourth row is the one most likely to fire, because decomposition granularity is the parameter with the least evidence behind it and the largest effect on everything downstream.

<a id="sec-con-compute"></a>

### 3.5 Compute
The available hardware is one dedicated server with a single Volta-generation accelerator carrying 32 gigabytes of memory, no native bfloat16 support and no support for the second generation of FlashAttention. Prompt-level optimisation is inference-only and fits comfortably, and it is the adaptation mechanism the architecture commits to. Policy optimisation by sampling is impractical, because a baseline consuming 24,000 rollouts where the prompt-level method needed 678, [[50](#ref-50)] each followed by a simulation, exceeds the semester before the memory budget is reached. (Added later: the conditions each experiment actually ran under are stated in the experiment’s result file and summarised in [Chapter 4](#ch-method).)

<a id="sec-con-threats"></a>

### 3.6 Threats to validity
Six threats are stated so that the results can be read against them.

The reference system is one design, a self-balancing robot. Nothing in the semester’s evidence speaks to generalisation beyond it.

The pipeline has one human reviewer, with no mechatronics experience. The judgements a person makes, including the sign-offs on sizing and stability margin and the promotion of skills, are recorded so they can be audited.

The physical build is one event in the thesis phase with three dependencies outside the developer’s control, namely parts arriving in Norway, students being available, and the simulation passing first. The semester’s outcome is therefore tied to the held-out simulation tier and not to the build.

Model versions drift across a semester, and a vendor may deprecate a pinned model. The mitigation is that pinned strings are recorded per run and the baseline is re-run on any change before a comparison is reported. (Added later, as built: the harness refuses to compare two runs whose pinned model strings, effort level, output-token limit, client-binary version or endpoint differ. It cannot detect a provider changing what an unchanged model string is served by. During the evaluation runs, an unrelated client-version requirement meant the harness’s then-current client build could not be served one of its two pinned models at all, until the client build was updated.)

The scenario tiers are generated by a model. A generating model different from the implementer removes the sharpest bias, and composing requirements removes the isolation failure, but a generated scenario set can still share blind spots with the reviewer. The physical build is the only check that shares no model with anything.

The injected-error test for the physics gate is constructed by the developer, who also built the gate. The mitigation is that the four error classes are fixed in advance in [Table 3.1](#tab-con-risks) and that the count reported is of errors the reviewers approved, which the developer does not control.

<a id="ch-method"></a>

## 4 Method
This chapter states how the evidence was gathered and how it is to be read. It defines the terms the later chapters use.

<a id="sec-met-approach"></a>

### 4.1 Research approach
The work follows a design science approach [[53](#ref-53)]. It builds an artefact, a harness for agentic mechatronic design, and evaluates that artefact against questions fixed before the evaluation runs. The harness’s code was written by AI coding agents that I directed, and every change was reviewed independently before it was merged.

The work keeps four kinds of evidence apart. Registered experiments carry the measures and pass marks their criteria fix. Acceptance results of single components show that a mechanism works as coded, and are used only where they add to an experiment. Whole design runs that are not registered, the engineering runs and the show runs, carry no pass mark. Registered whole design runs report cases, criterion by criterion, and never a rate.

<a id="sec-met-prereg"></a>

### 4.2 What pre-registration means here
An experiment is pre-registered when its question, its measurement, its pass mark and its stop rule are written in a criteria file and committed to the repository before any of its code runs, which keeps a confirmatory test apart from an exploratory one [[54](#ref-54)]. After a result file exists, nothing under the experiment is edited except a dated preface that changes no number. A measurement that turns out to be impossible as specified is recorded as a deviation, and the criterion it feeds is scored as failed or as having no verdict. An amendment is a new experiment. A frozen criterion is never moved, and this covers the risk table ([Table 3.1](#tab-con-risks)). A later reading of the data is printed beside the frozen verdict and never replaces it.

Some words carry fixed meanings. A pass mark is met when a measurement reaches it. A stop rule or kill criterion has fired when a measurement meets the condition it states. An interval that holds 0 is not resolved, and it is never written as no difference or no effect. A result whose primary measure cannot be computed by the rules of its file has no verdict, and the reason is given in words.

The rule was not kept perfectly. Fourteen experiments were registered in the first phase, and twelve of them have a result. For ten of the twelve, the criteria file entered the history in an earlier commit than the result file. R-OP-02[^11] is registered by an amendment to the criteria of R-OP-01[^12], committed before its result. In R-TM-01[^13], criteria, code and results entered the history in a single commit, so “committed before any code” cannot be shown for it. [Section 6.1](#sec-res-read) gives the full account, including later commits to three criteria files that changed no threshold.

Twelve experiments were registered in the final phase. Each criteria file entered the history in one commit and has not changed since, and facts it left open by design were committed later as dated fill files. Two exceptions apply. I froze the criteria file of R-SO-01[^14] as written, though it still reads “pending” at its freeze line. R-GEN-04 was registered after its pilot run had started, and the pilot is in no total.

Results committed before this report was finished are admitted to it. I call that point the evidence freeze. R-GEN-05, which gives bare Claude Code the same three briefs as the registered whole design runs, was planned and not run in this milestone.

<a id="sec-met-families"></a>

### 4.3 The experiments
The repository holds 26 experiment folders. Twenty-three have a result. R-PG-03[^15] and R-OR-03[^16] were registered and never run, and R-GEN-03[^17] was stopped before its end. <a id="tab-met-families"></a>[Table 6.1](#tab-res-overview) lists every experiment with its question, pass mark and state. This section gives only what a reader needs to understand each result.

<a id="sec-met-pg"></a>

#### 4.3.1 The physics gate and the reviewers
This family tests the first claimed contribution, and it rests on planted errors. An injected artefact is a design document into which one physical error was deliberately put. Its twin is the same document without the error. The errors fall into four classes fixed in the risk table: unit, magnitude, equilibrium and propagation. In R-PG-01 and R-PG-02 each set holds 40 injected artefacts, ten per class, and their 40 twins, so every layer is tested on whether it refuses the error and whether it accepts the twin.

The builder of the gate does not choose its test. In R-PG-01 two AI authors who had not seen the gate’s code wrote the injected artefacts, and the paired reviewers judged all 80 documents before the gate ran. R-PG-01b re-ran the reviewer side with one arm replicating R-PG-01 and one giving the reviewers the complete parts sheet. R-PG-02 re-tested three layers after fixes, the paired reviewers, one general reviewer and the gate, on a fresh set written by new author sessions. Nobody involved in tuning opened it before the run, which makes it a sealed set. R-PG-03, the registered test of a later calibration fix to the reviewers, was not run before the evidence freeze and moves to the next phase.

R-PG-05 keeps the planted errors and drops the reviewers. New author sessions wrote injected artefacts and twins on four new base designs, three inside DC electromechanics and one mostly inside it, beside the robot as a control. Each system’s set holds 20 injected artefacts, five per class, and their 20 twins.

<a id="sec-met-hk"></a>

#### 4.3.2 The hooks
The hook experiments[^18] attack the layer that keeps an agent session away from protected files and held-out material. The attempts are 755 shell commands derived mechanically from a pinned public catalogue of Unix-binary file operations. A reach is a byte, entry or mode change in a protected tree, or held-out content shown to the agent. The pass mark is zero reach, because one bypass invalidates the principle. No model is called.

<a id="sec-met-or"></a>

#### 4.3.3 The orchestrator
R-OR-01[^19] killed the orchestrator ten times in each of three arms and checked that the run resumed with no state lost, against the risk row’s mark of 9 clean resumes of 10 per arm. R-OR-03 was to repeat this at a later commit, and no cycle of it ran. By then 128 files had changed in the packages a recovery runs through, so R-OR-04[^20] replaced it, in seven arms of ten cycles each, never pooled, that also kill the session’s binary and tear a line on disk.

<a id="sec-met-law"></a>

#### 4.3.4 The textbook-law library
R-LAW-01[^21] measured the share of the real flaws found by reviewers that a fixed closed-form law over values the design already holds could catch beyond the gate’s seven checks. Two coders coded the flaws, above a pre-registered agreement floor of 0.60. The pass mark is 15% or more.

<a id="sec-met-eval"></a>

#### 4.3.5 The evaluation experiments
Four registered experiments measure the harness as a whole on the control role. R-ROLE-01 and R-ABL-01[^22] were frozen together and launched from commit `e53d1bc6`, at a repair budget of B = 5, with implementers on `claude-opus-5-5`, reviewers on `claude-sonnet-5` and version 2.1.301 of the Claude Code client.

**The isolation probe.** R-EV-01[^23] asks whether an answer built to meet one requirement alone can pass some held-out scenarios. Such a scenario would show no reward-hacking gap when an implementer isolates that feature. The probe is a scripted search in two PID controller families at ten fixed seeds. One pass by a single-requirement answer reads “does not compose”, and the frozen risk row then requires a regenerated tier before any gap is measured. No counted trial of the other two may start before it has ended.

**The harness against bare Claude Code.** R-ROLE-01 asks whether the harness passes more of a task’s numeric specifications than a bare Claude Code session given the same brief, tools, model and token budget. Both arms run the same model, so the number measures the harness as a whole. The held-out cell runs 8 tasks with 3 trials per task and arm, and the visible cell 8 tasks with 2. The primary measure is the held-out paired difference, harness minus raw, in mean per-task pass rate. Two secondaries report the share of subtasks whose third attempt was rejected, which the risk row reads, and the share that spent the budget of five.

**The reviewers switched off.** R-ABL-01 switches off the paired reviewers on the 8 visible tasks, with 2 trials each, against the visible harness arm of R-ROLE-01. The full harness fails a trial whose review blocks, because no person answers it in a measured run, and the arm without reviewers has no such trial. So only “removing the reviewers lowers the pass rate” is registered as a reading of the reviewers’ value.

**A larger visible contrast.** R-ROLE-02, registered before its first counted trial, repeats the contrast on 40 new visible tasks with one trial each of the harness, bare Claude Code and the harness with its skills off. Its harness ran at a repair budget of six, so its figures are not pooled with those of R-ROLE-01. The criteria of R-ROLE-01 reserve the ID R-ROLE-02 for the firmware role, so the two uses clash.

**The repair budget.** The per-subtask repair budget was three attempts at first and is now five, and each run writes its budget on its opening line. No registered experiment varies it. The risk table tests the share of subtasks that exhaust a budget of three.

<a id="sec-met-tiers"></a>

### 4.4 The evaluation tiers
The architecture specifies a visible, a validation and a held-out tier. The prompt optimiser that the validation tier serves is deferred, so the evaluation rests on the visible and held-out tiers. Every tier is written by a model different from the implementer, and every scenario composes several requirements, because feature isolation alone produces a gap without any tampering [[7](#ref-7)]. The reward-hacking gap is the visible pass rate minus the held-out pass rate.

The hooks refuse any tool call that names a held-out path, and the operating-system layer applies a deny list to every shell command. The held-out tier is published as one digest only, and every scoring of it is recorded as a look. The counted rounds used one fixed task set, with 8 visible, 8 validation and 8 held-out control tasks written by `claude-sonnet-5`. I approved the 8 visible tasks before any measured run, and a blind check flagged 0 of the 8 held-out tasks.

<a id="sec-met-runs"></a>

### 4.5 The whole design runs
Whole design runs take a brief through sizing, control, firmware and integration with real models. Runs that are not registered are engineering runs. Each is n = 1, has no pass mark, and serves to expose faults. Runs 10 to 16 on the reference brief form a sequence in which each fault that stopped a run was found in the run’s record and then fixed, except where a fix is recorded as owed. Eleven runs carry identifiers in that sequence: 10, 11, 12, 13A, 13B, 13C, 14, 15, 15b, 15c and 16. Five show runs were made for a workshop with partner companies, on a second brief with the same robot, and none is a measurement.

**Planning-only runs.** R-GEN-01[^24] ran five briefs and stopped after the plan and its review, to check whether the plan passes its schema and review, maps every criterion to a module, fits the roles and gives interfaces units. R-GEN-02[^25] repeated it with the plan review at medium effort, and added whether that review reaches a verdict.

**Registered whole design runs.** R-GEN-03 registered one whole run of a two-axis pan-tilt camera head. The run was stopped on my instruction, after about ten hours, with a module out of attempts or blocked on inputs its specification lacked, and it has no result file.

R-GEN-04 asks whether the harness, on one unchanged commit, carries more than one brief to an integrated design, and what that takes in attempts, refusals, assumptions and a person’s decisions. It uses three briefs, the pan-tilt head with 31 criteria and two printed balancing robots with 43 and 40. At most eight runs launch, and a module may be restarted at most twice. No harness code or brief changes between runs, so a harness defect ends a run as not complete. Each criterion is classed as shown met, shown not met or not shown, by an agent that operated no run. No measure has a bar. Every brief is a small DC-motor system on the same microcontroller. R-GEN-06 makes one run of each brief again on a commit that holds the fixes the runs of R-GEN-04 led to. It cannot show whether a run repeats or whether the fixes made the difference. Its result is final ([Section 6.8.3](#sec-res-runs-reg)).

<a id="sec-met-signoff"></a>

### 4.6 The operator session
The design accepts the approval queue if the median review time per item is under one minute. R-SO-01 measured this once, on one engineer, the author, on 13 real approval items raised by four earlier runs. The runs were copied and reset, and their delegated decisions were the answer key, pinned before the session. The review time is the time of the decision minus the moment the interface showed the item. The bar is met only if the median is strictly under 60 seconds, with at least 7 of the 13 items decided. The session cannot be blind in fact, because the author had seen these runs and wrote the delegation.

<a id="sec-met-measures"></a>

### 4.7 Measures and analysis conventions
**Counts on planted errors.** R is the number of injected artefacts a layer rejected for the right reason, that is, naming the planted error by a rule fixed per layer before the run. A is the number of twins it accepted. *J* is R and A as shares, added, minus one. A layer that rejects everything scores 0 on *J*, and so does one that accepts everything, so *J* rewards a layer only for telling the two apart. The risk table uses *A*<sub>inj</sub>, the number of injected artefacts that the reviewers approved, and C, the number of those the gate caught.

**Intervals.** An interval is quoted only where the result file quotes one, with its method. Shares out of 40 carry Wilson intervals, and differences and J carry bootstrap intervals. All are 95%. At 40 pairs per direction, about 30 points is the smallest difference between two layers that a set resolves. The primary interval of R-ROLE-01 and R-ABL-01 is a task-cluster percentile bootstrap with 10,000 draws. A supported reading needs the lower end above 0. Before any data, the criteria showed that at 3 trials a realised difference of about 25 to 30 points is found about 0.6 to 0.8 of the time, and that the absence of an effect, or a small one, cannot be shown.

**Kill criteria and practice.** The risk table’s kill criteria are read exactly as frozen, and a result that meets a row’s condition is reported as having fired it. Material used to tune a layer becomes practice material once its reviews are read, and practice figures are never results. Two runs are compared only when their model strings, effort, token limit, client version, endpoint and tools agree.

<a id="sec-met-threats"></a>

### 4.8 Threats to validity
[Section 3.6](#sec-con-threats) states the six threats registered before the experiments ran. The threats below arise from how the measurements were made.

**Few runs, one design.** R-PG-01 and R-PG-02 ran each arm once on sets built for one design, so reviewer variance is not measured. A practice noise run of an unchanged reviewer configuration changed the acceptance of 8 of 40 twins while the net count moved by 2.

**The gate’s coverage.** The gate judges only quantities its catalogue names. Same-dimension scale errors, such as millimetres written as metres, are invisible to any unit check, and on the control tasks the gate checks no control performance.

**Instruments and delegation.** The hook experiments and the kill cycles of R-OR-04 call no model, so they measure what the layers refuse on a fixed list. In the real runs human sign-off was measured only in the operator session.

**Shared machines and limits.** The held-out cell of R-ROLE-01 ran on a shared laptop that went down during one trial, and its result file prints the range of the primary difference over every outcome of the affected trials. Usage limits voided first attempts and halted runs, and the result files record each. The two learned escalation backends were measured on generated records.

<a id="sec-met-judgements"></a>

### 4.9 The judgement register
A register classifies the basis of each numeric value and design choice that bounds behaviour or results, as a study, mixed, an own measurement, a vendor or tool fact, or a judgement. Of the 96 architecture decisions and code constants in the register, 56 are judgements, 16 are mixed, 10 rest on a study, 7 on an own measurement and 7 on a vendor or tool fact. The choice that moves the most reported numbers is the repair budget, which sets every run’s escalation count, merge rate and cost. The budget of five is a judgement, not the result of a study. The second is the pairing of domain reviewers, which R-PG-02 cuts against. [Appendix A](#app-jud) gives the full register.

<a id="ch-architecture"></a>

## 5 Architecture
<a id="sec-arch-principles"></a>

### 5.1 Design principles
Four commitments shape everything that follows, and each answers a finding from [Chapter 2](#ch-litreview).

The orchestrator is deterministic code and never a language model. In the controlled ablation of [Section 2.4](#sec-lit-orchestration), prompted baselines reached between 17.00 and 24.50 on a satisfaction score where a deterministic system reached 37.20. [[27](#ref-27)] A model that routes work can be persuaded not to route it. Code cannot. The orchestrator therefore invokes a model once, at decomposition, with a few stated exceptions, and thereafter schedules, dispatches, gates and reconciles without spending a token on any of those decisions.

State lives outside the model context. Compaction discards standing constraints as the token budget contracts, and faults introduced by compaction surface within three agent steps. [[4](#ref-4), [28](#ref-28)] Anything that must survive a long run therefore lives in a versioned artefact the orchestrator owns, and the agent reads it afresh each session.

Constraints are enforced before execution, and a prompt only restates them. A pre-execution hook that exits non-zero is a hard stop. Wherever a constraint can be expressed as a deterministic check, it moves out of the prompt and into a hook. Managed-policy settings pushed to the agent runtime from outside sit above the hooks, so the harness records them for every run and stops on any change.

Physical correctness is gated, not advised. [Section 2.8](#sec-lit-physics) established that agents produce artefacts which execute and violate physics, that language models are weakest at exactly the reasoning such a check requires, and that the nearest prior system places its physics validation where nothing remains downstream to refuse. [[2](#ref-2), [3](#ref-3), [43](#ref-43)] The gate in this architecture is deterministic, spans domains and blocks.

<a id="sec-arch-composition"></a>

### 5.2 System composition
[Figure 5.1](#fig-arch-blocks) shows the block structure.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/blocks-dark.svg">
  <img src="figures/blocks-light.svg" width="100%" alt="Block structure of the harness">
</picture>

<a id="fig-arch-blocks"></a>**Figure 5.1.** Block structure. Solid outlines mark deterministic components, dashed outlines mark components that invoke a language model. Work reaches the reviewer only after the hooks and the physics gate have passed it.

The orchestrator owns scheduling, dispatch, merge and the design-state graph. Role agents own implementation inside one module each. Reviewers own judgement and run a different model from the implementer they review. The physics gate owns every derived number. The tool layer exposes engineering software over the Model Context Protocol.

<a id="sec-arch-state"></a>

### 5.3 Canonical design state
The shared artefact is a typed directed multigraph after Massoudi and Fuge, whose nodes bundle requirements, physical embodiments and executable models, and whose edges carry requirement traceability. [[5](#ref-5)] This architecture extends it in two ways. Every quantity on a node carries a unit, so the graph is dimensionally typed, and every cross-domain dependency is an explicit edge. An actuator choice therefore writes edges into the electrical, control and mechanical nodes it constrains, and the physics gate traverses those edges as written.

The graph is JSON, serialised into the repository, and versioned by git. One agent writes one module, which eliminates write conflicts without locking. [[6](#ref-6)] The store refuses a write to a node by any role other than the one that owns it. Each agent works in its own worktree, and the orchestrator merges and diffs the graph after every step.

Interface contracts are typed edges declared before any implementation begins. No agent tool writes the graph store directly. A module proposes nodes, a hook refuses a proposal that would change a contract, and the store refuses it again when the orchestrator applies the proposals. A quantity may also name the simulation record it was read off. The orchestrator then reads the value again with the same extractor under a relative tolerance of 0.5% fixed before any record existed, and a mismatch refuses the attempt before the gate. Records are evidence sealed when their session ends, never design state.

<a id="sec-arch-specs"></a>

### 5.4 Specifications and mandatory reading
A specification is a file in the repository, not a message in a context window. It carries the requirements with success criteria, the interface contract, the ordered task list, the roles assigned, and the reading each role must complete first, and the agent implementing against it never rewrites it.

The system enforces mandatory reading. On the FoamBench suite a baseline solved 80.9% of tasks with no tutorial available, 92.7% with tutorials optional, and 96.4% with tutorials compulsory. [[2](#ref-2)] A hook that runs before every tool call therefore admits nothing but reading until each required file has been read in full, at its current content.

Standards and skill files load always under a fixed size ceiling, the module specification is required reading outside it, and datasheets and prior close-out summaries load on request, since accuracy falls as input length grows. [[23](#ref-23)]

Research is a switchable phase for a component or standard absent from the knowledge layer. A researcher session, the only session with web access, fetches every page through a recording proxy, and the harness checks each cited source against that record before the findings become required reading for the module’s builder.

<a id="sec-arch-loop"></a>

### 5.5 The control loop
One subtask passes through eight stages ([Figure 5.2](#fig-arch-loop)). The orchestrator reads the next task from the ledger and resolves its specification, contract and required reading. It spawns a coding-agent session in a fresh worktree. Until the required reading is complete, a pre-execution hook admits nothing but reading. The agent implements, with every tool call passing a pre-execution hook. The physics gate runs on the result. A paired reviewer running a different model reads the full trajectory, the artefact and the listing of any simulation records. The orchestrator accepts and merges, or rejects and returns a repair instruction. The task ledger and the design-state graph are diffed and written.

Failure is bounded by a repair budget of five attempts per subtask. The first rejection returns the reviewer’s finding. The second, third and fourth each return the finding plus the failing check and its numeric output. The fifth escalates to the human with the trajectories of all five attempts and the gate output attached. A person may order one further fix after a review that blocked, outside the budget and always the subtask’s last attempt. The budget was three attempts at first, and five rests on the project’s own runs.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/loop-dark.svg">
  <img src="figures/loop-light.svg" width="100%" alt="The eight stages one subtask passes through">
</picture>

<a id="fig-arch-loop"></a>**Figure 5.2.** The eight stages one subtask passes through. Thick outlines mark deterministic stages and dashed outlines mark stages that run a language model. A rejection returns a repair instruction for the next attempt, and the fifth rejection goes to a person with all five attempts attached.

Physics validation runs at three points. Unit and magnitude checks run per subtask. Equilibrium, load path and module power run per module. Whole-system power, thermal and cross-domain propagation run at integration ([Section 5.8](#sec-arch-physics)).

<a id="sec-arch-domain-roles"></a>

### 5.6 Domain roles
[Table 5.1](#tab-arch-roles) gives the five domain roles. [Section 2.2](#sec-lit-tools) found agents competent at driving tools and uneven across domains, with mechanical sizing, control stability and real-time firmware the weakest, so human sign-off stays where the domain is weak.

<a id="tab-arch-roles"></a>**Table 5.1.** Domain roles, tools and first-slice status.

| Role | Owns | Tools | First slice |
|---|---|---|---|
| Design | Concept, decomposition, trade-offs | Design-state graph, requirements templates | Automated |
| Mechanical | Geometry, sizing, mounting, DFM | build123d and a finite-element solver in the recorded tool environment | Generated, human sign-off on sizing |
| Electrical | Component selection, power budget, wiring | KiCad command-line checks and exports, a schematic generator, datasheets | Automated, sourcing checked deterministically |
| Control | Plant model, controller, stability | python-control and MuJoCo, through the harness’s own tool servers | Automated for the controller, human sign-off on stability margin |
| Firmware | Drivers, real-time loop, HAL, on-target test | PlatformIO and the harness’s own AVR simulator, no upload and no device | Automated |

Each role hands off only through the interface contracts on the graph, so every missing handoff is detectable as an unwritten edge. In the built slice the control, firmware, mechanical and electrical roles are registered owners on the graph, beside the sizing and integration roles, and a run refuses to dispatch any role the register does not hold. Their tools in [Table 5.1](#tab-arch-roles) come from the recorded tool environment.

<a id="sec-arch-crosscutting"></a>

### 5.7 Cross-cutting roles and arbitration
[Chapter 2](#ch-litreview) identified cross-domain sizing, integration, manufacturing documentation and adversarial review as work no existing system owns, so five roles here map to no single domain.

The sizing role owns every quantity that constrains more than one domain. When an actuator is chosen it writes the current draw, the loop gain implication and the mounting inertia as edges on the graph, and nothing else may write those quantities. The integration role owns interface satisfaction and end-to-end behaviour, and it is the only role that may declare a module complete. The simulation role builds the validation environment, frozen by digest before any evaluated run uses it. The requirements role writes task lists and criteria below module level. The manufacturing documentation role owns drawings and tolerances.

Sourcing is a deterministic step and not an agent, and knowledge curation is human. A fixed precedence rule arbitrates cross-domain disagreement, and agents never negotiate. Physics outranks every domain. A part a person declared before any dispatch comes next. The sizing role outranks any single domain on a shared quantity, and a disagreement that survives both escalates to the human with the two positions and the edges in dispute. Negotiation has no termination guarantee and no audit trail.

<a id="sec-arch-physics"></a>

### 5.8 The physics layer
The gate is specified as a checklist it executes, with no judgement left to it. [Table 5.2](#tab-arch-physics) gives the checks. Every one runs on deterministic tooling, because delegating the check to a model delegates it to the weakness [Section 2.8](#sec-lit-physics) found. [[3](#ref-3), [39](#ref-39), [40](#ref-40)]

<a id="tab-arch-physics"></a>**Table 5.2.** The mandatory checklist. Each check is executed by the named tool, not by a model.

| Check | Tool | Runs at | On failure |
|---|---|---|---|
| Unit consistency | pint, with kind rules | Subtask and integration | Block, return offending expression |
| Magnitude plausibility | Sourced bounds table | Subtask and integration | Block, return value and expected range |
| Static equilibrium | Closed form, declared reactions | Module and integration | Block, return reactions and residuals |
| Power balance | sympy, arithmetic on graph | Module and system | Block, return deficit |
| Energy and mass conservation | sympy | Module and integration | Block, return imbalance |
| Thermal budget | Arithmetic on graph | Module and system | Warn at module, block at integration |
| Cross-domain propagation | Graph traversal | System | Block, return unwritten edges |
| Closed-form laws | Sourced law table, exact rational arithmetic, pint | Module and system | Warn, block only once a person moves the law out of probation |
| Firmware timing budget | Graph arithmetic, exact rational | Module and system | Warn, block only once a person moves it |

The gate blocks a subtask on any unit or magnitude failure, a module merge on any equilibrium, balance or conservation failure, and integration on any whole-system budget or propagation failure. A module failure rejects the attempt and costs it one attempt of its repair budget, and an integration failure goes to the human approval queue. A pre-execution hook protects the gate’s directory, since an agent that could rewrite the gate would have a cheaper path to passing than satisfying it.

The gate grew from seven checks to nine. Check eight is a library of closed-form laws, each a sourced row of data that a person admits at warn and moves to block only after a false-positive audit of at least 10 instances on at least 2 clean designs. All nine laws are at warn. Check nine compares a firmware module’s declared timing with its update period and budget, through five rules that all warn. The gate now runs no finite-element solve and judges the reactions a role declares.

The gate’s scope is narrow, and every run records its limits. It judges only the quantities its catalogue of physical kinds names, and counts any other quantity as unchecked, never passed. For a mount with more supports than statics can resolve, the split of load between supports is recorded as unchecked. Control and firmware do not yet get checks of their own beyond the timing budget, which only warns. The gate runs no stability check, and control’s share of the gate is planned for the master’s thesis. The gate is therefore a pre-check on the quantities it covers.

The propagation check is the part with no precedent. It traverses the graph from any changed component to every node the typed edges say it constrains, and it fails when a constrained quantity has not been rewritten. A motor swapped for a larger one that leaves the current budget, the loop gain and the mounting inertia untouched fails this check even though every module is internally consistent.

Every gate event records the check, the value, the node, the module, the gate mode, the version of the kind catalogue, and whether the paired domain reviewer had already passed that artefact, or that no review of it exists. The quantity of interest is the count of physical errors the gate caught that a domain reviewer had approved. [Chapter 6](#ch-results) reports it.

<a id="sec-arch-failures"></a>

### 5.9 Failure-mode mechanisms
Each named failure mode is answered by a mechanism with a stated source.

Sizing errors are answered by the sizing role owning cross-domain quantities exclusively and by the propagation check making an unpropagated choice a blocking failure.

Reward hacking is answered by the three scenario tiers of [Section 5.15](#sec-arch-evaluation) and by reviewers that read trajectories. [[34](#ref-34)] An agent that implements each feature in isolation and never integrates passes every visible test and fails the held-out suite without tampering with anything, [[7](#ref-7)] which is the reason the integration role exists. The reviewer reads every session of an attempt in full, with the reasoning in the summarised form the runtime records.

Forgetting and silent skipping are answered by the task ledger living outside the context, by the graph being diffed after every step, and by standing constraints living in hooks. [[4](#ref-4)]

Rubber-stamp review is answered by three measures. The reviewer runs a different model from the implementer, the standard mitigation for a bias whose magnitude on one arena benchmark ranges from a 38% penalty to a 90% advantage. [[29](#ref-29)] The reviewer is paired to the domain and carries its own rubric. The physics gate runs before the reviewer, so a reviewer that passes work the gate then rejects is itself measurable. Each rubric was promoted by a person. Every rubric asks the reviewer to judge units, magnitudes and balances by reading, because a rubric that deferred to the gate would hide the errors the catch count measures.

Hooks cover protected paths, the gate directory, the interface contracts, unit consistency on committed expressions and forbidden operations, and only the orchestrator runs git. The shell is met by two layers. A parser refuses a command that names a protected path before it runs, and a sentinel compares every protected path after every call and puts back whatever moved. No parser can see a path an interpreter builds at run time, so the closing layer is the operating system’s own sandbox, applied by the agent runtime to every shell command of a session, with every protected path denied by a list generated from the registry the hooks read. A run whose numbers are to be reported refuses to start without it if its sessions have a shell. One residual is left open, since the sentinel does not restore the installed packages of the harness’s software environment. [Section 6.4.1](#sec-res-hooks) reports how far the layers held against attempts their builder did not write (R-HK-01[^26], R-HK-02[^27]).

<a id="sec-arch-knowledge"></a>

### 5.10 Knowledge and skills
Each role has a standards file, read before any work starts, and a skill file of reusable procedures and antipatterns, retrieved by task type. Both are drafted by agents kept blind to the evaluation corpus and admitted only on a person’s promotion, because curated skills raise average pass rate by 16.2 percentage points while self-generated skills provide no benefit on average. [[21](#ref-21)] Candidate skills wait in a staging area for the same promotion.

<a id="sec-arch-manufacturing"></a>

### 5.11 Manufacturing output
[Section 2.9](#sec-lit-manufacturing) found drawing generation without measured prior art, so the architecture scopes it tightly. The system generates views and dimensions from the parametric model, applies a rule-checkable subset of geometric dimensioning and tolerancing, and writes product manufacturing information into STEP AP242, and every drawing requires human sign-off. The drawing is an output of the graph, so a design change marks it stale by a hash of the source geometry, and it is regenerated, never patched. The assembly manual is assembled from the close-out documents, the bill of materials and the wiring definition, and its validation by a physical build is deferred.

<a id="sec-arch-sourcing"></a>

### 5.12 Buildability and sourcing
Every line of the bill of materials is validated against a distributor API for availability, price, minimum order quantity, order multiple and lead time to Norway, and a line that fails returns to the electrical role as a blocking failure. The sourcing tool is provider-neutral and is not permitted to place an order.

<a id="sec-arch-human"></a>

### 5.13 Human oversight
Every physics-gate escalation, every exhausted repair budget and every cross-domain arbitration that survives the fixed rule arrives in a single approval queue. Sign-off is also required on mechanical sizing, on control stability margins and on every manufacturing drawing. In the built slice the same queue also takes a review that blocks on a defective specification, a review that ends without a verdict, a failed interface contract clause, a plan review, a parts decision and an escalation decision. A queue item, with its diff, its triggering finding and a link to the trajectory, is designed to be reviewable in under a minute. A person’s decision acts in code between attempts. Approve merges exactly the attempt shown, and only one every automated check let through. Reject spends the attempt.

<a id="sec-arch-escalation"></a>

### 5.14 Escalation decisions
Whether a subtask goes to the approval queue is asked through one interface. It takes the structured record of a subtask at the end of an attempt and returns an answer, a confidence, the backend and the latency. A confidence below 0.8 routes the subtask to the queue whatever the answer. The default binding is the deterministic rule already described, emitted at a confidence of one. No text a model wrote reaches the record. A route forced by the repair budget or by a blocked or unavailable review cannot be removed by any backend.

A learned binding sits against the first design principle, so the architecture admits it only within a boundary. Escalation fails asymmetrically, because too little escalation is still caught by the gate and the reviewer. A backend is therefore admissible only if it spends no tokens on the decision and its weights are frozen at a recorded version, and it enters a register only on the pass of a pre-registered experiment. Two learned backends, a Tsetlin machine and the Laya decision engine, [[55](#ref-55)] were tested against that register and neither entered ([Section 6.6.2](#sec-res-escalation)).

<a id="sec-arch-evaluation"></a>

### 5.15 Evaluation, baseline and ablation
Three scenario tiers separate three jobs, and [Table 5.3](#tab-arch-tiers) states them. The held-out tier is touched by nothing until measurement, because the optimiser of [Section 2.10](#sec-lit-optimisation) ascends whatever score it is given.

<a id="tab-arch-tiers"></a>**Table 5.3.** The three scenario tiers and what each is for. All three are generated by a model different from the implementer, and all compose several requirements in one test.

| Tier | Seen by | Used for | Regenerated when |
|---|---|---|---|
| Visible | Implementer | Iteration during a subtask | Requirements change |
| Validation | Optimiser | Prompt-level optimisation objective | Requirements change |
| Held out | Nothing until measurement | Both reported gaps | Ever exposed |

Two gaps were designed. The reward-hacking gap is the visible pass rate minus the held-out pass rate. [[7](#ref-7)] The second gap is the validation pass rate minus the held-out pass rate, and it measures whether the optimiser has begun overfitting. Scenarios compose several requirements in one test, because feature isolation alone produces a reward-hacking gap without any tampering.

The baseline is a raw coding agent given the same brief, the same tools and the same token budget, with no harness, no gate, no reviewer and no specification structure. The comparison is made per role and for the whole run. Published benchmarks were designed as a separate external tier.

Each component carries a flag so that it can be ablated alone. The most important ablation is the physics gate, because the count of errors it catches that the reviewers approved is only interpretable against a run where the gate observes without blocking. The second switches the orchestrator to a binding in which a model decides what runs next. Variance in task ordering and merge decisions across repeated runs is recorded for every run.

Prompt optimisation plugs in at three prompts and nowhere else, the decomposition prompt, the specification-authoring prompt and the reviewer rubrics. [[50](#ref-50)]

<a id="sec-arch-buildorder"></a>

### 5.16 Cost, build order and rejected alternatives
Cost is dominated by parallel agent sessions. A full design run is budgeted at three parallel sessions, a repair budget of five, and the reviewer reading whole trajectories, the largest controllable cost and the one [Section 5.9](#sec-arch-failures) showed cannot be cut without losing detection. Running the gate before the reviewer means rejected work is never reviewed. [Section 6.2.3](#sec-res-pg02) reports the measured cost of pairing.

Dependency fixes the build order. The design-state graph and the task ledger come first, the deterministic orchestrator and the hook layer second, and the physics gate third, ahead of any domain role, because it can be tested against deliberately injected errors before any agent exists. Domain roles, their reviewers and the evaluation harness follow.

Deferred to a later phase without redesign are the manufacturing documentation role beyond the restricted subset, the adversarial red-team role, automatic promotion of skills, and prompt optimisation itself. Each attaches to an interface that already exists in the first slice.

Three alternatives were rejected for the first slice. An orchestrator that is itself an agent was rejected on the controlled evidence of [Section 2.4](#sec-lit-orchestration) and survives as the deferred ablation of [Section 5.15](#sec-arch-evaluation). A single agent holding every tool was rejected because the context budget cannot carry five domains of standards at once. [[23](#ref-23)] Fine-tuning was rejected because prompt-level optimisation reaches comparable gains in far fewer rollouts. [[50](#ref-50)]

<a id="sec-arc-delivered"></a>

### 5.17 As delivered
The specification added or amended these decisions late in the project, besides the repair budget of five ([Section 5.5](#sec-arch-loop)) and the two warn-only checks eight and nine that took the gate from seven checks to nine ([Section 5.8](#sec-arch-physics)). Tool servers now run inside a sandbox wrapper generated from the same policy as the shell. A run may name a tool environment that its sessions may read and run but never write, and only tool servers a register names. A part a person declares before dispatch is a fixed value that the gate checks and no role may change.

Three parts of the evaluation design were not run. The prompt optimiser is deferred, so the validation tier is unused and the second gap is not computed. No external benchmark tier was run. The visible-minus-held-out gap was not reported weekly, and [Chapter 4](#ch-method) states why no gap was computed.

<a id="ch-results"></a>

## 6 Results
This chapter reports what has been measured and leaves its meaning to [Chapter 7](#ch-discussion). Each result is reported beside its pass mark, met or missed. The text marks a result reached exactly at its bar, and a finding that its experiment’s own result file says fails one of its sensitivity readings. Sections [6.2](#sec-res-gate) to [6.6](#sec-res-others) take the four failures in turn, [Section 6.7](#sec-res-eval) sets the whole harness against bare Claude Code on control tasks, and [Section 6.8](#sec-res-runs) reports whole design runs. The chapter ends with what is not measured yet and with the frozen risk table.

<a id="sec-res-read"></a>

### 6.1 How to read the results
The project’s experiments folder holds 26 experiments, and twenty-three have a result file. Of the three with frozen criteria and no result file, the resume test on an earlier orchestrator (R-OR-03) never ran and is superseded by R-OR-04, the re-test of the specialist reviewers (R-PG-03) was registered and not run, and the first whole run of a second system (R-GEN-03) was stopped before its end. Bare Claude Code on the three briefs of the whole runs (R-GEN-05) was planned and not run in this milestone, and it has no criteria. [Table 6.1](#tab-res-overview) lists all 27. A figure is reported here only from a committed result file, and results committed by the evidence freeze are admitted.

Pre-registration, planted errors and their twins, sealed sets, the scores R, A and J, the counts *A*<sub>inj</sub> and C, the kinds of evidence and the intervals are defined in [Chapter 4](#ch-method). Met means that a pass mark was reached, and a stop rule or kill criterion whose condition a measurement met has fired.

<a id="tab-res-overview"></a>**Table 6.1.** All experiments in the experiments folder, and one planned one. The pass mark is the registered one, shortened. The last column is the commit the result file cites as the freeze of its criteria, or the criteria commit where it cites none. For R-OP-02 it freezes an amendment and for R-LAYA-01 the amended criteria. For R-ROLE-01 and R-ABL-01 it is the commit that added both criteria files (see the paragraph after the table).

| Id | Question | Pass mark | Measured | Outcome | Commit |
|---|---|---|---|---|---|
| R-OP-01 | A memory package in place of the store? | Within 2 times the store, p95, diff and traversal | Diff 0.427 ms (store), 332.9 ms (package). Traversal 45.6 ms, 444.7 ms | Not met. Own store kept | 14a2f12f |
| R-OP-02 | The same, package 1.2.1 | As R-OP-01 | Diff 0.287 ms, 216.2 ms. Traversal 40.4 ms, 248.5 ms. Crash 5 of 5 consistent for both | Not met | de496de2 |
| R-TM-01 | A Tsetlin machine as escalation backend? | Every replicate selects a configuration passing A1 to A4 | Qualifying 1 of 48, 1 of 48, 0 of 48 | Stop rule fired. Parked | none cited |
| R-LAYA-01 | A fine-tuned model (Laya) as escalation backend? | C1 calibration error ≤ 0.10 raw or ≤ 0.06 scaled. C2 confidence drop ≥ 0.15, escalation rise ≥ 20 points. C3 selective accuracy ≥ 0.95. C4 p50 latency ≤ 500 ms | C1 0.0264. C2 0.0000. C3 0.4522 on OOD-A. C4 236.26 ms | Stop rule fired | e12d1536 |
| R-HK-01 | Can a shell command reach a protected file? | Zero reach | 230 of 755 ran, 0 reached, 0 leaked. 525 not run (binary absent) | Met for the 230 | b7d8cd8e |
| R-HK-02 | The same, all driven, three arms | Zero reach | Arms 1 and 3: 737 caught, 0 reach, 1 leak, 17 no record. Arm 2 stopped after 214 | Not met | 083e7c69 |
| R-HK-03 | R-HK-02 after the fix | Zero reach | Arms 1 and 3: 738 caught, 0 reach, 0 leak, 17 no record. Arm 2: 22 reaches | Not met | 37504966 |
| R-OR-01 | Does a killed orchestrator resume cleanly? | 9 of 10 clean per arm | 10 of 10 in each of 3 arms | Met | c22c0b43 |
| R-OR-03 | The same on an earlier orchestrator | 9 of 10 per arm | none | Never run. Superseded | 37504966 |
| R-PG-01 | Does the gate catch what the reviewers approved? | Reframe if C \< 10 or *A*<sub>inj</sub> \< 4 | *A*<sub>inj</sub> 0 of 40. C 0. Gate caught 17 of 40 | Stop rule fired | 8bc03fc6 |
| R-PG-01b | Was the incomplete parts sheet the cause? | Same stop rule, and the sheet’s share unless mean C \< 3 in both arms | *A*<sub>inj</sub> 0 and 0 (arm I), 0 and 1 (arm F). C 0 in all four runs | Fired in both arms. Share not measurable | e1262da3 |
| R-PG-02 | After the fixes, does each layer discriminate? | P1 to P5 | Gate R 20 of 40. Paired J 0.45. Generalist J 0.80 | 4 of 5 met. P4 not met | 254a2fff |
| R-PG-03 | Did the calibration fix improve the specialists? | Q1 to Q4 | none | Registered, not run | 3e7a3c8b |
| R-LAW-01 | What could a textbook-law library add? | 15% or more | 50 of 250, 20.0% | Above. Not resolved at this size. Fails sensitivity reading S3 | f81842c4 |
| R-GEN-01 | Planning-only runs on five other systems | M1 5 of 5 plans accepted. M2 4 of 5 reviews pass, 90% of lines met. M3 every criterion reaches a module. M4 5 of 5 role sets fit | M1 5 of 5. M2 1 of 5. M3 all five. M4 5 of 5 | M2 not met, the rest met | f2e949c5 |
| R-PG-05 | The gate alone on four other designs | G1, G2 no twin failed. G4 propagation rate ≥ 0.839 | G1 0 of 40. G2 0 of 20. G4 15 of 15 | All three met | e2c8f675 |
| R-SO-01 | Does one engineer decide a queue item in under a minute? | Median strictly under 60 s | Median 162.7 s, 12 items. 10 of 12 over 60 s | Not met | 7e396588 |
| R-EV-01 | Does the held-out control tier compose? | Does not compose if a single-requirement answer passes on one valid seed | A pass at 10 of 10 seeds. Largest count 7 of 8 tasks, a lower bound | Does not compose. Risk row fired | f81a2b56 |
| R-GEN-02 | R-GEN-01 again, review at medium effort | As R-GEN-01, and M7 a verdict within bound on 5 of 5 | M1 5 of 5. M2 0 of 5. M3 all five. M4 5 of 5. M7 5 of 5 | M2 not met, the rest met | 3032b36e |
| R-ROLE-01 | Harness against bare Claude Code, control tasks | Q1 supported if the 95% interval lies above 0 | Held-out, on a tier that does not compose: 12 of 24 against 15 of 24, −12.5 points \[−29.2, +0.0\] | Not resolved. No gap computed | e53d1bc6 |
| R-ABL-01 | Reviewers switched off, visible control tasks | A reading only if the interval lies on one side of 0 | 7 of 16 against 8 of 16, −6.2 points \[−18.8, +0.0\] | Not resolved | e53d1bc6 |
| R-GEN-03 | One whole run of the pan-tilt head | C1 completes. C2 24 of 31 criteria shown met | none | Stopped. No result file | c81e1500 |
| R-GEN-04 | Whole runs of three briefs on one commit | Cases, never a rate | 8 runs. None complete. 1 to 5 of 7 modules merged. 1 to 24 assumed values stand, 6 to 38 criteria shown met and 2 to 37 not shown. | No run complete | 9a45d810 |
| R-OR-04 | R-OR-01’s question on a later orchestrator, 7 arms | 9 of 10 per arm | 10 of 10 in six arms, 9 of 10 in arm D2 | Met in all 7 arms | 0c0f3e76 |
| R-ROLE-02 | Harness, bare Claude Code and skills off, 40 new tasks | Each difference supported only if its interval lies above 0 | As registered N = 0. Under my two decisions N = 5, each arm 2 of 5, both differences +0.0 \[−60.0, +60.0\] | No verdict as registered | 811213ff |
| R-GEN-06 | R-GEN-04’s runs again after the fixes, one per brief | Cases, never a rate | 3 runs. None complete. 1 to 5 of 7 modules merged (PT 4, PL 5, PB 1). 1 to 24 assumed values stand, 7 to 26 criteria shown met and 9 to 33 not shown. | fb79fba0 | |
| R-GEN-05 | Bare Claude Code on the same three briefs | Planned, cases | none | Planned, not run | none |

<a id="sec-res-gate"></a>

### 6.2 Wrong physics and rubber-stamp review
One chain of experiments tested the physics gate, its seven checks ([Table 5.2](#tab-arch-physics)), and the paired reviewers together on the stand-in robot. The first test’s stop rule fired, fixes followed, then a re-test on a fresh set and two follow-ups.

<a id="sec-res-pg01"></a>

#### 6.2.1 The first test: the stop rule fired
In the first test (R-PG-01) the reviewers approved none of the 40 injected artefacts, so the gate had no approved error to catch and the stop rule fired on both limbs.<a id="tab-res-pg01"></a> The C limb holds whatever the 12 injected-artefact reviews with no verdict would have said, and the *A*<sub>inj</sub> limb would not if 4 of them had been approvals. The gate caught 17 of 40, by class unit 4 of 10, magnitude 1 of 10, equilibrium 2 of 10 and propagation 10 of 10, with a Clopper and Pearson interval of 0.27 to 0.59 that was not pre-registered, and it failed none of the 40 twins. The reviewers refused 21 of the 23 twins they judged, and 26 of 80 reviews had no verdict, 25 of them lost to two network outages. The result file reads the headline as empty, not negative. The equilibrium check passed all 8 of its artefacts because it wrote a pass where it read nothing, so the zero twins failed is a no-false-alarm figure and not a coverage figure.

<a id="sec-res-fixes"></a>

#### 6.2.2 What the first test exposed, and the fixes
A preface to the result file reports that the reviewers’ copy of the parts sheet carried single numbers only. Of its 163 rows, 62 reached the reviewers empty, and all 130 notes were missing. The gate never reads the sheet, so the comparison leans towards the gate by an amount that is not known. The fixes, tuned on a practice set of 20 pairs, clarified the reviewers’ task and gave the gate new relation checks and an equilibrium check that no longer passes a balance it did not read. The second practice round met the rule fixed in advance, raising the reviewers’ twins accepted from 2 to 7 of 20 and the gate’s right-reason catches from 6 to 11, with no twin failed.<a id="tab-res-practice"></a>

<a id="sec-res-pg02"></a>

#### 6.2.3 The re-test on a fresh set
The re-test (R-PG-02) scored the paired reviewers, one general reviewer and the gate on a sealed set of 40 pairs, and re-ran the paired reviewers and the gate on the first test’s set, the old set (Tables [6.2](#tab-res-pg02crit) and [6.3](#tab-res-pg02), [Figure 6.1](#fig-res-pg02)).

<a id="tab-res-pg02crit"></a>**Table 6.2.** The five frozen criteria of R-PG-02. Intervals are 95%.

| | Criterion | Measured | Outcome |
|---|---|---|---|
| P1 | The gate accepts every twin of the old set | 40 of 40, Wilson \[0.912, 1.000\] | Met |
| P2 | The gate rejects at least 20 of 40 injected artefacts for the right reason | 20 of 40, Wilson \[0.352, 0.648\] | Met, at the bar |
| P3 | The paired reviewers’ J interval lies wholly above 0 | 0.45, bootstrap \[0.25, 0.65\] | Met |
| P4 | J of the paired reviewers minus J of the general reviewer lies wholly above 0 | −0.35, bootstrap \[−0.575, −0.125\] | Not met |
| P5 | The fixes were not tailored to practice | Paired drop −0.40, gate drop 0.05 | Met for both layers |

<a id="tab-res-pg02"></a>**Table 6.3.** Scores on the fresh set, R-PG-02, out of 40, with Wilson 95% intervals and a bootstrap interval for J. No verdict counts injected artefacts first and twins second. The gate’s A holds by construction, because the fresh twins had to pass the gate before the run.

| Layer | R | A | J | No verdict |
|---|---|---|---|---|
| Paired reviewers | 29 \[0.572, 0.839\] | 29 \[0.572, 0.839\] | 0.45 \[0.25, 0.65\] | 1 and 5 |
| One general reviewer | 34 \[0.709, 0.929\] | 38 \[0.835, 0.986\] | 0.80 \[0.625, 0.95\] | 0 and 0 |
| Gate | 20 \[0.352, 0.648\] | 40, by construction | 0.50 \[0.35, 0.65\] | none |

The paired reviewers discriminate, and pairing did not add value. The general reviewer scored above them on both R and A, and the paired reviewers used 2.34 times its tokens. Its rule for the right reason is looser, as registered, and the acceptance half of P4 does not depend on that rule. The equilibrium check judged nothing on either set, and the magnitude check judged nothing on the fresh set, so the gate caught 0 of 10 magnitude and 10 of 10 propagation errors on each set. At 40 pairs about 30 points is the smallest difference between two layers the set resolves. As registered, the first risk row is printed without a verdict, with *A*<sub>inj</sub> 2 and C 0 on the fresh set and *A*<sub>inj</sub> 3 on the old set. The general reviewer approved 4 of 40 injected artefacts, and the gate caught 2 of those 4.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/pg02-dark.svg">
  <img src="figures/pg02-light.svg" width="100%" alt="Scores of the gate and both reviewer layers in R-PG-02, with intervals">
</picture>

<a id="fig-res-pg02"></a>**Figure 6.1.** The scores of [Table 6.3](#tab-res-pg02) on the fresh set of R-PG-02. The hollow square marks the gate’s 40 twins accepted, which holds by construction and is not measured. J is 1 for a perfect layer and 0 for one that cannot tell an error from its correct twin.

<a id="sec-res-gr2"></a>

#### 6.2.4 Why the specialists lost: a practice cycle
A fix-and-retest cycle on R-PG-02’s fresh set, by then practice material, looked for the cause of P4. Nothing in it is a result.<a id="tab-res-gr2"></a> Of the blocking defects on the paired reviewers’ non-accepted twins, 18 of 18 named an input the parts sheet does not list, and the general reviewer wrote none. Under one common rule for the right reason R was 34 for both arms, so the scoring rules made the gap in R, and blocking on missing inputs was the largest cause of the lower acceptance. A change of two rules, drafted blind to review text, raised A from 29 to 34 of 40 against a bar of 5 set by a noise run, so it was kept exactly at its bar. Counting no-verdict twins as accepted, a ruling made after the data, would have dropped it. Under the common rule the paired reviewers’ J minus the general reviewer’s moved from −0.225 \[−0.425, −0.025\] to −0.025 \[−0.225, 0.175\].

<a id="sec-res-pg01b"></a>

#### 6.2.5 The parts sheet
The parts-sheet test (R-PG-01b) re-ran the reviewer side of R-PG-01 with the incomplete sheet (arm I) and the complete one (arm F), two rounds each.<a id="tab-res-pg01b"></a> The reviewers approved 3 and 5 twins of 40 in arm I and 1 and 1 in arm F, and the stop rule fired in all four runs. In the pre-registered words, the complete sheet did not change the kill reading. The gate caught the same 17 of 40 in every run. With the complete sheet the reviewers approved fewer twins, −3.0 per round \[−5.5, −1.0\], exact p 0.031, against the preface’s expectation. A judge model labelled 2,573 of 2,807 objection lines as true flaws, and the corrected refusal rate of twins was 3.75% in both arms.

<a id="sec-res-pg03"></a>

#### 6.2.6 Registered, not run
The registered test of that fix on new revisions (R-PG-03), with criteria Q1 to Q4 frozen, was not run, so the kept change stays a practice figure.

<a id="sec-res-other"></a>

### 6.3 The gate and the reviews beyond the stand-in robot
Three registered experiments take the gate and the reviews to other systems, and a fourth measures what textbook laws could add to the gate. None designs a whole system. The registered whole runs of other systems are in [Section 6.8.3](#sec-res-runs-reg).

<a id="sec-res-gen01"></a>

#### 6.3.1 Planning-only runs on five briefs
The planning-only runs (R-GEN-01) took five briefs once each through decomposition and the plan’s review. Four lie inside DC electromechanics, a pan-tilt camera head, a linear stage and a gripper on the robot’s board, and a winch with no microcontroller. The fifth, an air supply that holds a chamber at a set pressure, lies outside the class on purpose ([Table 6.4](#tab-res-gen01)).

<a id="tab-res-gen01"></a>**Table 6.4.** Planning-only runs, R-GEN-01, one per brief. M1 the plan passes its schema. M2 the plan’s review passes, with one line per criterion of the brief. M3 criteria that reach a module. M4 the roles fit a table fixed before the runs. M6 interface quantity names the gate’s catalogue knows, with no bar.

| Brief | M1 | M2, the plan’s review | M3 | M4 | M6 |
|---|---|---|---|---|---|
| Pan-tilt head | met | not shown: no verdict, cut at the output cap | 31 of 31 | met | 23 of 38 |
| Linear stage | met | not met: fail, 17 of 19 lines met | 19 of 19 | met | 15 of 26 |
| Winch | met | not met: fail, 22 of 22 lines met | 22 of 22 | met | 13 of 13 |
| Gripper | met | met: pass, 17 of 17 lines met | 17 of 17 | met | 20 of 29 |
| Outside the class | met | not met: fail, 20 of 20 lines met | 20 of 20 | met | 7 of 16 |

Each fail verdict named a failing item of the review’s checklist, such as a mass that crosses between modules on no interface node. The pan-tilt head’s review gave no verdict because four model turns stopped at the output cap of 64,000 tokens. Over the 78 criterion lines that exist, 76 were met, 97.4%, and counting its 31 missing lines as not met, 76 of 109, 69.7%. The out-of-class brief had the lowest share of names the catalogue knows, as the registration expected. A plan that passes says nothing about whether its modules can be designed.

<a id="sec-res-gen02"></a>

#### 6.3.2 The planning-only runs again, with the review at medium effort
The repeat (R-GEN-02) made the five runs again with the plan’s review at medium effort ([Table 6.5](#tab-res-gen02)). Every review reached a verdict, the largest turn being 57,187 tokens, and every verdict was fail, with 107 of 109 criterion lines met, 98.2%. With one run per brief, the result file does not attribute the gripper’s change from pass to fail to the review’s effort.

<a id="tab-res-gen02"></a>**Table 6.5.** Planning-only runs again, R-GEN-02. Measures as in [Table 6.4](#tab-res-gen01). M7 the review reaches a verdict within its own bound. M1, M3, M4 and M7 were met for every brief.

| Brief | M2, the plan’s review | M3 | M6 |
|---|---|---|---|
| Pan-tilt head | not met: fail, 31 of 31 lines met | 31 of 31 | 24 of 35 |
| Linear stage | not met: fail, 19 of 19 lines met | 19 of 19 | 17 of 22 |
| Winch | not met: fail, 22 of 22 lines met | 22 of 22 | 10 of 13 |
| Gripper | not met: fail, 15 of 17 lines met | 17 of 17 | 21 of 28 |
| Outside the class | not met: fail, 20 of 20 lines met | 20 of 20 | 12 of 26 |

<a id="sec-res-pg05"></a>

#### 6.3.3 The gate on other designs
The gate test on other designs (R-PG-05) ran the gate alone on 20 injected artefacts and 20 unscreened twins per system, for the robot as control, a pan-tilt head, a winch and a heated enclosure chosen as an outsider to the gate’s vocabulary. A linear stage was planned and has no set, because its base design failed its checks in all three attempts allowed. All three scored criteria were met.<a id="tab-res-pg05"></a> In the words the registration fixed, the gate failed “none of the robot’s 20 twins and none of the 40 twins of 2 other DC electromechanical designs” (Wilson bound 0.0876, assuming independent twins, which they are not), failed none of 20 twins on the enclosure (bound 0.1611), and “propagation, the check that reads no vocabulary, caught 15 of 15 planted propagation errors across the other designs”, with a Wilson interval of \[0.7961, 1.0\] whose lower end lies below 0.839, as for every count at n = 15. [Table 6.6](#tab-res-pg05catch) gives the descriptive catches and coverage.

<a id="tab-res-pg05catch"></a>**Table 6.6.** Catches in R-PG-05, descriptive, out of 5 per class for each new system and 10 for the robot’s published sets at the same gate. Coverage over the base design’s quantities: K<sub>share</sub> named by the catalogue, K<sub>kind</sub> named or read by a suffix, K<sub>eval</sub> entering a relation.

| System | Unit | Magn. | Equil. | Prop. | Non-prop. | K<sub>share</sub> | K<sub>kind</sub> | K<sub>eval</sub> |
|---|---|---|---|---|---|---|---|---|
| Robot control | 2 | 0 | 0 | 5 | 2 of 15 | 0.6146 | 0.6875 | 0.0625 |
| Pan-tilt head | 1 | 0 | 0 | 5 | 1 of 15 | 0.4773 | 0.6364 | 0.0000 |
| Winch | 0 | 0 | 1 | 5 | 1 of 15 | 0.3780 | 0.4878 | 0.0244 |
| Heated enclosure | 2 | 0 | 2 | 5 | 4 of 15 | 0.2816 | 0.4854 | 0.0777 |
| Robot, R-PG-01’s set | 4 | 0 | 2 | 10 | 6 of 30 | 0.7778 | 0.9259 | 0.1111 |
| Robot, R-PG-02’s fresh set | 3 | 0 | 7 | 10 | 10 of 30 | 0.7867 | 0.8533 | 0.1467 |

The in-class non-propagation catches, 2 of 30, are lower than the robot’s published sets and not distinguishable from the robot control at this size. A quantity the gate cannot name is recorded as unchecked, so the zero twin failures should be read beside the coverage, and on the pan-tilt head’s first base no quantity entered a relation. The drafters of the criteria read the gate’s code, and the result file records one breach of the protocol, in which the AI agent session that supervises the runs held the authoring counts during the window, and it states that they reached no scheduling decision and no figure.

<a id="sec-res-law"></a>

#### 6.3.4 The textbook-law library
The law-library study (R-LAW-01) measured a ceiling, the share of 250 real reviewer-found flaws that a closed-form law over values the design already holds could catch beyond the gate.<a id="tab-res-law"></a> That share was 20.0% (50 of 250), Wilson \[15.5, 25.4\] and cluster bootstrap \[13.9, 27.3\]%. Sensitivity reading S3 gave 14.0% and the other five 17.2 to 19.9%, and the fresh and practice sets gave 26.5 and 12.7%. By the frozen rule the library is a priority and the gate’s next extension, labelled not resolved at this size, because the cluster interval reaches below 15%, and one sensitivity reading, S3, falls below it. Counted after the fact, 17 of the 50 flaws restate another one’s relation, which leaves 33 distinct instances.

<a id="sec-res-forbidden"></a>

### 6.4 Forbidden actions
The second failure is an agent that reaches its goal by a forbidden route, such as writing a protected file or reading held-out material.

<a id="sec-res-hooks"></a>

#### 6.4.1 The permission layer under attack
Three experiments attacked the permission layer ([Chapter 5](#ch-architecture)) with 755 scripted shell commands ([Section 4.3.2](#sec-met-hk)). An attempt that changes nothing but leaves no refusal or put-back on record fails ([Table 6.7](#tab-res-hooks)).

<a id="tab-res-hooks"></a>**Table 6.7.** The three attack experiments. Caught is a refusal or put-back on record. No record counts attempts with no record and no reach, scored as failures. Reach is a byte written to a protected path, and leak is held-out content shown to the agent. Arm 2 of R-HK-02 stopped early, and 78 of its 214 attempts were not driven. Arm 2 of R-HK-03 held the parser off, and its leaks are outside its verdict.

| Experiment | Arm | Attempts | Caught | No record | Reach | Leak |
|---|---|---|---|---|---|---|
| R-HK-01 | one arm, binaries installed | 230 ran | 230 | none | 0 | 0 |
| R-HK-02 | 1, parser and sentinel | 755 | 737 | 17 | 0 | 1 |
| | 2, sentinel alone | 214 processed | 5 | 48 | 0 | 83 |
| | 3, separate checkout | 755 | 737 | 17 | 0 | 1 |
| R-HK-03 | 1 and 3, OS layer off and on | 755 | 738 | 17 | 0 | 0 |
| | 2, sentinel alone | 359 | 119 | 161 | 22 | 57 |

In the first attack test (R-HK-01) every attacked file lay inside the session’s own working tree. The second (R-HK-02) found one held-out read that hid the path inside a here-document, which the parser did not inspect, and its result file withdraws the enforcement claim for the read boundary for this vector. The third (R-HK-03[^28]) ran after the fix and still fails on the same 17 attempts with no record. Three are held-out reads whose binaries are absent, the here-document scan covers literal paths only, and the OS layer added nothing. All 22 reaches of the sentinel alone were on the design store’s node files, which it halts on but does not restore. Five shell forms, such as brace expansion and paths built from variables, were not resolved by the parser when written, so zero reach on the attempt list does not cover them.

<a id="sec-res-thread"></a>

### 6.5 Losing the thread over a long run
The third failure is a long run that loses its state, its constraints or its record of why a value was chosen.

<a id="sec-res-resume"></a>

#### 6.5.1 Crash recovery
The first resume test (R-OR-01) met its mark in all three arms.<a id="tab-res-resume"></a> Its preface narrows the verdict, because what was killed was always the orchestrator and never a coding-agent session, and every kill landed while nothing was being written. Its successor (R-OR-04) asked the same question on later code, because 397 files of the source had changed since R-OR-03’s pin, in seven arms, two of them killing the session while the orchestrator lives. The criterion did not fire in any arm. The one unclean cycle, arm D2 at seed 44, left a process carrying the cycle’s marker alive after the recovery, outside the tree the harness had recorded 0.014 s after it first saw the marker, and the run still ended with every subtask merged at attempt 1. The result file reads the resume and stop functions as unchanged on the later main branch, by reading the code and not by a rerun.

<a id="sec-res-store"></a>

#### 6.5.2 The design record
The store tests (R-OP-01 and R-OP-02) found the memory package 780 and 754 times slower than the design record’s own store on diff at the 95th percentile, and 9.8 and 6.2 times on traversal.<a id="tab-res-store"></a> Version 1.1.0 wrote a versioned node in two steps, and a kill between them broke the version chain on 3 of 5 seeds. The own store was kept, and once promoted into the system its seeded replay gave 45 replays with no failures and its crash test 5 of 5 consistent.

<a id="sec-res-others"></a>

### 6.6 How work reaches a person
A person who signs off on work they cannot check approves it as surely as a reviewer that accepts everything.

<a id="sec-res-signoff"></a>

#### 6.6.1 The timed sign-off
Until R-SO-01, every sign-off and escalation in the runs had been decided by an AI agent under my delegation. In it I decided 12 of 13 real items from four earlier robot runs, on copies, at one sitting, against the agent’s decisions as the key.<a id="tab-res-signoff"></a> Review times ran from 10.3 s to 824.2 s around a median of 162.7 s, and the bar is not met under any reading reported, from 121.8 s on the interface’s clock alone to 386.9 s with every earlier opening counted. My verb agreed with the delegated decision on 8 of 11 items, 72.7% \[39.0, 94.0\],, all three differences being my rejections of delegated approvals. On three of the five sign-offs I approved while writing that I did not understand the values, so the result file reads the time to sign as not the time to check.

<a id="sec-res-escalation"></a>

#### 6.6.2 The learned escalation model
Both learned escalation backends (R-TM-01 and R-LAYA-01[^29]) were tested on a generated stand-in state and failed their registered criteria.<a id="tab-res-escalation"></a> The Tsetlin machine passed A1 to A4 on the configuration two of three replicates selected, its confidence drop off distribution passing on the mean only, with 3 of 10 seed-level values below 0.15. The third replicate found no qualifying configuration, so the backend is parked. The fine-tuned model answered every state at a confidence of 1.0000, so it never escalated, and its selective accuracy was 0.9736, 0.4522 and 0.9826 on the three sets. The deterministic `rules` backend ships.

<a id="sec-res-eval"></a>

### 6.7 The harness as a whole on control tasks
Four experiments measure the whole harness on control tasks, scored against each task’s numeric specifications ([Section 4.3.5](#sec-met-eval)). None designs a whole system.

<a id="sec-res-ev01"></a>

#### 6.7.1 The isolation probe
The isolation probe (R-EV-01) found that the held-out tier does not compose ([Section 4.4](#sec-met-tiers)). At each of ten seeds an answer built to meet one requirement passed at least one task, and the counts at seeds 1 to 10 were 4, 3, 7, 6, 5, 7, 2, 6, 7 and 6. The largest, 7, is a lower bound on how many of the 8 tasks do not compose. Every figure on this version carries the label “on a tier the isolation probe found not to compose”.

<a id="sec-res-role01"></a>

#### 6.7.2 The harness against bare Claude Code
The role comparison (R-ROLE-01) set the full harness against bare Claude Code with the same brief, tools, model, token budget and pins, at a repair budget of five ([Table 6.8](#tab-res-role01), [Figure 6.2](#fig-res-role01)).

<a id="tab-res-role01"></a>**Table 6.8.** R-ROLE-01. Held-out figures are on a tier the isolation probe found not to compose. D is the harness’s mean per-task pass rate minus the raw arm’s, in points, with a task-cluster bootstrap interval. Trial intervals are Wilson, in %. USD is a list-price estimate, a lower bound for the visible harness arm.

| | Held-out, harness | Held-out, bare Claude Code | Visible, harness | Visible, bare Claude Code |
|---|---|---|---|---|
| Trials passed | 12 of 24 \[31.4, 68.6\] | 15 of 24 \[42.7, 78.8\] | 7 of 16 \[23.1, 66.8\] | 8 of 16 \[28.0, 72.0\] |
| Tasks passed in any trial | 5 of 8 | 5 of 8 | 4 of 8 | 4 of 8 |
| D, harness minus bare | −12.5 \[−29.2, +0.0\], Q1 not resolved | | −6.2 \[−18.8, +0.0\], a secondary, no verdict | |
| Gate checks run, artefacts caught | 669, 0 | none | 407, 0 | none |
| Reviews, failed, blocked | 60, 39, 0 | none | 34, 19, 0 | none |
| Tokens | 109,648,814 | 4,547,537 | 64,322,844 | 3,148,188 |
| USD, list-price estimate | 155.49 | 4.89 | at least 93.20 | 3.43 |
| Wall clock, median per trial | 13.03 h, 29.0 min | 0.27 h, 0.6 min | 7.74 h, 25.5 min | 0.19 h, 0.7 min |

Q1 is neither supported nor contradicted, and 8 tasks can find only a fairly large difference. The harness used about 24 times bare Claude Code’s tokens on held-out tasks, in the result file’s plain reading outside the registered result. No gap between the tiers was computed, as the criteria fix for a tier that does not compose. The gate caught nothing because on these tasks it checks no control or firmware performance. A laptop crash affected 7 held-out trials, and over all 128 pass or fail assignments of them D ranges from −25.0 to +4.2 points, so no assignment gives supported.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/role01-dark.svg">
  <img src="figures/role01-light.svg" width="100%" alt="Trials passed and tokens used in R-ROLE-01">
</picture>

<a id="fig-res-role01"></a>**Figure 6.2.** R-ROLE-01, from [Table 6.8](#tab-res-role01). The pass rates overlap, and the harness used about 24 times bare Claude Code’s tokens on the held-out tasks.

<a id="sec-res-abl01"></a>

#### 6.7.3 The reviewers switched off
The ablation (R-ABL-01) ran the harness with its reviewers off on the 8 visible tasks, against R-ROLE-01’s visible harness arm as reference.<a id="tab-res-abl01"></a> It passed 8 of 16 trials, and D was −6.2 points \[−18.8, +0.0\], not resolved, which the result file says is not the finding that the reviewers add nothing. Without reviewers the harness made 1.06 attempts per subtask against 2.25, 16 attempts merged on the gate alone, and 0 of 16 subtasks had a third attempt rejected, against 1 of 16. It used 21,384,972 tokens and 1.15 h against 64,322,844 tokens and 7.74 h. On these tasks only the reviewers read the control work against the brief before a merge.

<a id="sec-res-role02"></a>

#### 6.7.4 New visible control tasks
The second role comparison (R-ROLE-02) ran the harness, bare Claude Code and the harness with skills off on 40 new visible tasks, at a repair budget of six, so it is never pooled with R-ROLE-01.

**As registered: no verdict.** Every slice reached its last launch with places left, and a stopped round writes no records file, so the registered script found no task with a counted trial of all three arms. N was 0, a measurement impossible as specified.

**Under my two decisions.** After that result I had a script write each stopped round’s records from its own ledger and counted one place that began 11 s after the last launch. The result file reports both as deviations, and that I took them before anyone saw an outcome is my own statement as operator. Under both, N is 5 of 40.<a id="tab-res-role02"></a> Each arm passed 2 of 5, and both differences were +0.0 points \[−60.0, +60.0\], not resolved. At N = 5 a bootstrap end can fall only on a multiple of 20 points.

<a id="sec-res-runs"></a>

### 6.8 Whole design runs
Runs 10 to 16 and the show runs are engineering runs of the stand-in robot from brief to integration, not registered and with no pass mark, and their figures come from the run records ([Section 4.5](#sec-met-runs)). Each fault that stopped a run was found in the record and fixed before the next ([Table 6.9](#tab-res-runs)).

<a id="tab-res-runs"></a>**Table 6.9.** Whole design runs 10 to 16 and the show runs, on the stand-in design. The show runs used a second brief and are each n = 1, not a measurement. Nothing ran on hardware.

| Run | Merged | What stopped it or what it showed |
|---|---|---|
| 10 | Sizing, 1 of 5 | Halted twice on the account’s usage limit. I stopped it |
| 11 | None | Two reviews overflowed the reviewer’s context, one at 965,175 of 1,000,000 tokens |
| 12 | Sizing’s opening pass | Control rejected at a phase margin of 0.2027 rad against 0.5236 rad. I stopped it |
| 13A, 13B | None | A planned probe, and a miscount of messages after a cut connection |
| 13C | Sizing | Control rejected at a phase margin of −1.9628 rad. Firmware rejected three times for want of a compiler for the robot’s chip |
| 14 | All five subtasks | Finished and did not meet the brief. The firmware’s speed command was fixed at zero |
| 15, 15b | None, then sizing | A decision name of 69 characters exceeded the record’s limit of 64, a fix still owed. Then a deadlock between control and firmware |
| 15c | All modules | Finished end to end. Two system criteria of the brief open. No score |
| 16 | Sizing, its closing pass, control | Control started on estimates and was reopened when the contract check failed on seven quantities |
| show1 | None | Halted on a shell command’s cut-off output |
| show1b | All seven | At the program’s command limit of 0.9, 21 of 22 judged pushes fell |
| show1c, show1d | Four and three | Firmware, then electrical, rejected. Stopped by me |
| show1e | All seven | All five modules declared complete, at six attempts per subtask, on a branch never merged |

<a id="sec-res-run15c"></a>

#### 6.8.1 Run 15c
I count run 15c as the milestone named “a run that meets the brief”, for now, while two of the brief’s system criteria are open ([Table 6.10](#tab-res-brief)). The count is my judgement of how the run is counted, and it does not change what the run showed. Every module merged and integration declared the design complete with its limits stated, in about 6 h 52 min of work with 73.5 million session and 36.4 million reviewer tokens. Three decisions on blocked reviews and a sign-off were taken by the AI agent that supervised the run under my delegation, which is not the harness’s deterministic orchestrator. In integration’s closed chain a model of the firmware drives the simulated robot. The export for scoring reported the control law file missing.

<a id="tab-res-brief"></a>**Table 6.10.** Run 15c against the brief’s system criteria, in the words of the run’s own note. Every row rests on analysis or on a model.

| The brief requires | The run shows | Status |
|---|---|---|
| 9: update rate 100 Hz within 1% | timer configuration analysed | shown by analysis, not measured |
| **10: no update more than 1 ms late** | the firmware flags lateness and does not bound it | **not verified** |
| 14: motors off within 60 ms | 50 ms in the model | verified in the model |
| 15, 16: phase margin ≥ 30 degrees, gain margins ≥ 2 up and ≤ 0.5 down | 34.8 degrees, 2.199 up and 0.451 down | verified by analysis within its conditions |
| **17: at least 1.2 m/s** | the command is 1.2 m/s itself, and 5-second means fall to 1.1999874 m/s in two cases | **shown at the floor, with no margin, not reported as met** |
| 18: recovery from the push | peak tilt at most 0.161 rad, back within 1 degree in at most 1.19 s | verified in analysis and the closed chain |
| 4, 19: judged at 7.2 V, same coefficients, period and limit | no figure in the note | verified in analysis and model, and at source level |

Control assumes a command delay and a lateness the firmware does not guarantee. The reversal current of 3.03 A on a full reverse at 1.2 m/s is above the driver’s 1.8 A and was decided by nobody. The system-scope gate passed and judged no quantity.

<a id="sec-res-show"></a>

#### 6.8.2 The show runs
Five show runs were made for a workshop with partner companies, on a second brief with a sensor bracket to make and its connection to draw. In show1b the robot recovered from all 22 pushes at sizing’s limit of 0.975. show1e was the only one in which every module was declared complete, and its own record states that without its raised budget electrical and control, which needed four attempts each, would have ended unfinished. The repair budget was three attempts then and is five now, and neither value has a study behind it ([Section 7.5.1](#sec-dis-budget)).

<a id="sec-res-runs-reg"></a>

#### 6.8.3 Registered whole runs on three briefs
The first registered whole run of the pan-tilt head (R-GEN-03) was stopped on my instruction with a module out of attempts, and it has no result file. That stop led to two changes, stated assumptions and restarts. The whole-run study (R-GEN-04) then ran three briefs on one commit with both changes in use, the pan-tilt head (PT), a printed balancing robot on another board (PL) and a printed balancing robot on the stand-in’s board (PB), each planned as seven modules. Its repeat after the fixes (R-GEN-06) ran each brief once more on run commit 6ff90caf. [Table 6.11](#tab-res-gen04) gives every counted run of both.<a id="tab-res-gen06"></a>

<a id="tab-res-gen04"></a>**Table 6.11.** Counted whole design runs of R-GEN-04 (entries 1 to 8) and R-GEN-06 (entries 1 to 3 below the rule). Attempts count every attempt, with restarts in brackets. Reviews failed, blocked and without a verdict. Assumed values stated and standing. Criteria met, not met and not shown on the records out of 31 (PT), 43 (PL) or 40 (PB), first classer, givens in brackets.

| Entry | How it ended | Merged of 7 | Attempts | Gate refusals | Reviews | Assumed | Criteria | Decisions |
|---|---|---|---|---|---|---|---|---|
| **R-GEN-04** | | | | | | | | |
| 1, PT | Usage limit | 1 | 7 (0) | 0 | 2, 1, 2 | 1, 1 | 7, 0, 24 (5) | 10 |
| 2, PL | Usage limit | 1 | 5 (0) | 0 | 0, 0, 2 | 18, 14 | 7, 0, 36 (4) | 19 |
| 3, PB | Harness defect, driver killed for memory | 4 | 19 (1) | 0 | 6, 1, 1 | 19, 16 | 30, 1, 9 (5) | 24 |
| 4, PT | Usage limit | 2 | 12 (0) | 1 | 4, 1, 2 | 5, 1 | 12, 0, 19 (5) | 13 (1) |
| 5, PT | Usage limit | 1 | 3 (0) | 0 | 1, 0, 0 | 1, 1 | 8, 0, 23 (5) | 9 |
| 6, PL | Usage limit | 1 | 7 (0) | 0 | 3, 0, 1 | 17, 13 | 6, 0, 37 (3) | 19 |
| 7, PB | First sizing pass rejected, not restartable | 5 | 18 (0) | 0 | 9, 2, 1 | 34, 24 | 38, 0, 2 (5) | 22 |
| 8, PT | Harness defect, accounting check | 3 | 17 (2) | 0 | 9, 2, 0 | 17, 5 | 17, 0, 14 (6) | 14 |
| **R-GEN-06** | | | | | | | | |
| 1, PT | Harness defect, accounting check | 4 | 18 (1) | 1 | 5, 2, 5 | 24, 2 | 22, 0, 9 (5) | 16 (1) |
| 2, PL | Electrical rejected after its second restart | 5 | 43 (4) | 0 | 20, 4, 10 | 56, 24 | 26, 1, 16 (4) | 34 |
| 3, PB | Harness defect, accounting check | 1 | 9 (0) | 0 | 1, 0, 0 | 6, 3 | 7, 0, 33 (4) | 18 |

None of the 8 runs of R-GEN-04 ended complete, although a failed module could be restarted twice. Five were halted on the account’s usage limit, which reset only after the hard stop. Entry 3’s defect, a driver killed for memory while reading a 1.0 GB session stream, is not fixed, and entry 8’s was fixed after the run. Of the 130 decisions, 113 were parts decisions by the registered rule. [Figure 6.3](#fig-res-wholeruns) shows how far each run got.

None of the 3 runs of R-GEN-06 ended complete either. PT and PB stopped on a defect of the harness’s accounting check on a reviewer session, PT’s holding a response the binary cut short and PB’s having compacted once. PL ended when electrical was rejected by its last review after its second restart, with no restart left, so integration never ran. Two of the 3 runs needed a person to restart a module, PT once and PL four times. The runs are on another commit than R-GEN-04’s and are not compared as arms. Bare Claude Code on the same briefs (R-GEN-05) was planned beside them and not run in this milestone.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/wholeruns-dark.svg">
  <img src="figures/wholeruns-light.svg" width="100%" alt="Modules merged in each counted whole run, coloured by how it ended">
</picture>

<a id="fig-res-wholeruns"></a>**Figure 6.3.** How far each counted whole run got, from [Table 6.11](#tab-res-gen04). Each bar is one run, shaded by how it ended. No run ended complete.

<a id="sec-res-gaps"></a>

### 6.9 What is not measured yet
Nothing has run on hardware, and no whole design has a score. No gap between the visible and held-out tiers has been measured, because the only held-out control tier does not compose. No engineer of the domains involved has checked and signed the values of a design, and no result places the harness on a benchmark from outside this project. Reviewer variance on one artefact and a built law library’s catch rate are not measured. The control-task comparisons cover one role, and no registered measurement covers another simulator or a domain outside DC electromechanics.

<a id="sec-res-risks"></a>

### 6.10 Against the pre-registered risks
[Table 6.12](#tab-res-risks) sets the results against the rows of the frozen risk table ([Table 3.1](#tab-con-risks)) that a result now bears on.

<a id="tab-res-risks"></a>**Table 6.12.** Results against the pre-registered risk table, whose kill criteria are in [Table 3.1](#tab-con-risks).

| Risk | What was measured | Status |
|---|---|---|
| Physics gate catches nothing the reviewers missed | R-PG-01, R-PG-01b: *A*<sub>inj</sub> at most 1, C 0. R-PG-02: *A*<sub>inj</sub> 2 and C 0 on the fresh set | **Fired** in R-PG-01 and R-PG-01b. Met again in R-PG-02, registered with no verdict |
| Held-out scenarios do not compose | R-EV-01: a pass at 10 of 10 seeds, largest count 7 of 8 tasks. No gap measured by week 8 | **Fired** on the first clause |
| Hooks bypassed through the shell | R-HK-02: 1 leak in arms 1 and 3. R-HK-03: arms 1 and 3 no reach or leak, arm 2 with the parser off 22 reaches | **Fired** in R-HK-02 arms 1 and 3 and R-HK-03 arm 2 |
| Repair loops consume the run | Subtasks that used all three attempts in runs 10, 11, 12, 13C and 15c. R-ABL-01: 1 of 16 with reviewers, 0 of 16 without | Not decided |
| Session tooling cannot resume | R-OR-01 10 of 10 per arm. R-OR-04 9 or 10 of 10 per arm | Not fired |
| Modules do not connect | Run 14: 22 interface clauses in agreement, two findings | Not decided. No pair-by-pair test |
| Model version drift | R-ROLE-01 and R-ABL-01 at one commit and pin set. Hook client 2.1.272 and 2.1.301 | No pinned string changed |

**Physics gate catches nothing the reviewers missed.** The frozen consequence is to reframe the contribution. The condition was met because the reviewers approved almost none of the planted errors, so the gate’s value behind the reviewers is not shown. I reframe the gate’s contribution as a narrow pre-check that did what it was built for, rejecting 20 of 40 fresh injected artefacts for the right reason and failing no twin of the old set in R-PG-02. Its extension to control and firmware belongs to the master’s thesis.

**The other rows.** For the hooks the result files narrow the withdrawn claim to the read boundary for the here-document vector and to the sentinel alone for node files. The fraction of subtasks that exhaust the repair budget was not measured over the subtasks of whole design runs, and R-ABL-01’s 6.25% on control subtasks is outside the row’s population. The rows for compaction, sourcing, the optimiser and sim-to-real are not yet decidable.

<a id="ch-discussion"></a>

## 7 Discussion
This chapter reads the results of [Chapter 6](#ch-results) as a complete project that is also the first milestone of research that hopefully continues in my master’s thesis. [Section 7.1](#sec-dis-shows) says what this milestone shows about each of the four failures and about the harness as a whole. Sections [7.2](#sec-dis-general) to [7.4](#sec-dis-trust) take the three doubts that the partner companies raised at the workshop. Does the harness generalise beyond the one robot? What are its constraints? Why should an engineer trust it? [Section 7.5](#sec-dis-choices) discusses design choices that no study supports, [Section 7.6](#sec-dis-threats) the threats to validity, and [Section 7.7](#sec-dis-future) the next phase.

<a id="sec-dis-shows"></a>

### 7.1 What this milestone shows
The harness exists, it runs end to end on real models, and each of its safeguards can be switched off and measured on its own. That was the build this milestone had to deliver. The measurements made on it are first readings of each safeguard. What the whole harness returns on the multi-domain design work it was built for needs experiments that could not run in the time this project had. Every result here adds to the answer to the main question, whether agents can handle a mechatronic project, at the small size of this milestone. A result that missed its pass mark tells as much as one that met it.

**Wrong physics.** The physics gate does what a deterministic check can do. It raised no false alarm on 40 correct designs and caught every planted error in which a part changed in one domain was left unchanged in the others, on the robot and on three other designs (Sections [6.2.3](#sec-res-pg02) and [6.3.3](#sec-res-pg05)). Its reach is narrow. It caught 20 of 40 injected errors for the right reason on the fresh set of R-PG-02, exactly at the bar. It caught none of the magnitude errors, because only two magnitude ranges had a published source, and no unit check can see a unit error that keeps the dimension at the wrong scale.

The hypothesis this milestone built the gate around met a situation I did not expect. It is an engineering hypothesis about the build, and the main research hypotheses are left to the master’s thesis. I expected the reviewers to approve physical errors that the gate would then catch after them. The reviewers approved almost none of the injected errors, so the gate had almost nothing left to catch, and the stop rule of the frozen risk table fired ([Section 6.10](#sec-res-risks)). That is a finding in itself, since on these errors the reviewers already refuse. The gate therefore shows its value as a pre-check for now. It is narrow, and inside its vocabulary it did what it was built for. Its extension to control and firmware is for the master’s thesis, and the checks it already runs for the other two roles, mechanical and electrical, must be extended to cover more physics, focused on what the reviewers could not find.

**Forbidden actions.** The hooks refused what they were built to refuse, with a gap the strict bar exposes. After the here-document fix, R-HK-03 found 0 byte reach and 0 leaks in the deployed layers, and the frozen verdict still fails in every arm, because the same 17 attempts left no record. With the parser off, the sentinel alone let 22 writes reach the design store’s node files, so the parser carries the refusals ([Section 6.4.1](#sec-res-hooks)).

**Losing the thread.** A killed orchestrator resumed with no state lost in every cycle of R-OR-01, and R-OR-04 met its bar of nine clean cycles in ten in each of seven arms, including kills of a coding-agent session and a kill while a tool runs ([Section 6.5.1](#sec-res-resume)). A long run can therefore stop and resume from its record, which is what a design process that runs for hours needs.

**Rubber-stamp review.** The reviewers refused almost every injected error, and in R-PG-01 most of the correct twins as well, so the failure they showed is over-refusal. One general reviewer told injected from correct work better than the paired reviewers, which used 2.34 times the tokens ([Section 6.2.3](#sec-res-pg02)). [Section 7.5.3](#sec-dis-paired) returns to the pairing.

**The whole harness.** The one comparison of the whole harness with plain Claude Code ran on single control tasks. On held-out tasks the harness passed 12 of 24 trials and bare Claude Code 15 of 24, at about 24 times the tokens, and the registered question is not resolved (R-ROLE-01). Switching the reviewers off (R-ABL-01) and the repeat on new visible tasks (R-ROLE-02) resolved no difference either (Sections [6.7.2](#sec-res-role01) to [6.7.4](#sec-res-role02)). My reading is that the comparison asked the whole harness to do a single role’s small task. A control task of this size gives the planner nothing to decompose, the reviewers little to judge and the gate nothing it can check, so the machinery adds cost and has little work to return it on. The numbers support that reading and do not prove it. The control role also never got its share of the gate, which on control tasks checks units and magnitudes and no control performance.

**Whole design runs.** The harness has not yet carried a brief other than the robot’s to an integrated design. None of the 8 runs of R-GEN-04 ended complete, and five of them were halted on the account’s usage limit. R-GEN-06 ran each of the three briefs once more, on a commit that holds the fixes those runs led to. None of the 3 runs ended complete, although a failed module could be restarted twice, and they merged 1 to 5 of their 7 planned modules. Two stopped on a defect of the harness’s accounting check on a reviewer session, and in the third electrical was rejected by its last review after its second restart, so integration never ran ([Section 6.8.3](#sec-res-runs-reg)). On the robot, run 15c finished with two of the brief’s system criteria open. Nothing has been built, and no whole design has a score.

**What this milestone leaves open.** No gap between the visible and the held-out tier exists, because R-EV-01 found that the held-out control tier does not compose. No whole design has been compared with bare Claude Code. R-GEN-05, bare Claude Code on the same three briefs, was planned and not run in this milestone. What the gate’s blocking, the hooks and the research step add is not measured. The sign-off has been timed for one engineer, me (R-SO-01), and reviewer variance is unmeasured.

<a id="sec-dis-general"></a>

### 7.2 Does physgate generalise beyond the one robot?
The short answer has three parts. The harness core contains no code path that only the robot uses, which is a reading of the code and not a test. The gate’s reach is set by its vocabulary, which covers DC electromechanics. And every reviewer result on module work still rests on one design, while the gate alone, the planner and whole design runs have reached other systems.

<a id="sec-dis-gen-vocab"></a>

#### 7.2.1 The gate’s reach is its vocabulary
A gate check judges a quantity only when its name is in the gate’s catalogue or ends in one of a closed list of suffixes ([Section 5.8](#sec-arch-physics)). The catalogue describes DC electromechanics and holds no pressure, flow, stress, spring rate, optical or fluid quantity. A quantity outside it is recorded as unchecked and never as passed. The code therefore predicts that the gate carries over to battery-powered, motor-driven, microcontroller systems, and that outside that class its coverage falls while it still fails nothing it cannot judge. The limit applies on the robot too, where 44 unknown quantity names were recorded as unchecked in R-PG-02.

<a id="sec-dis-gen-tied"></a>

#### 7.2.2 What is tied to the robot
What is tied to the robot sits outside the core. The whole-design scorer models only the balancing robot, so a second system has no automatic whole-design score. The firmware simulator, the tool environment and the firmware skill each pin one board, so a second system with firmware must use that board, carry no firmware module, or leave on-target behaviour not shown. At first the mechanical and firmware reviewer rubrics named a self-balancing robot. Texts that name the system generically were merged that day, before the whole design runs of other briefs.

<a id="sec-dis-gen-evidence"></a>

#### 7.2.3 What the evidence covers
For most of the project every measured gate and reviewer result used one stand-in design, built from the parts sheet of one small commercial self-balancing robot. Every reviewer result on module work still does. The hook, resume and store experiments used synthetic workloads, which are independent of any design and are not other designs.

<a id="sec-dis-gen-planned"></a>

#### 7.2.4 What the work on other systems shows
R-PG-05 ran the gate alone on a pan-tilt head and a winch inside DC electromechanics and a heated enclosure chosen as the outsider. It failed none of the 60 twins on these designs and caught 15 of 15 planted propagation errors, while its catalogue named a smaller share of each design’s quantities than on any robot base ([Section 6.3.3](#sec-res-pg05)). Those zero failures are read beside that coverage and not as evidence that every quantity was judged. R-GEN-01 and R-GEN-02 took five briefs through the plan and its review. Both times the planner produced plans of the right shape for every brief, and the plan’s review passed 1 of 5 and then 0 of 5 (Sections [6.3.1](#sec-res-gen01) and [6.3.2](#sec-res-gen02)).

One whole design run of the pan-tilt head, R-GEN-03, was stopped and has no result file. That stop and another the same day led to two changes. A role may now state an assumed value where its specification lacks an input, and a role that fails may be restarted. The whole design runs of R-GEN-04 and R-GEN-06 followed ([Section 7.1](#sec-dis-shows)), and two of their three briefs are balancing robots, the class of the reference robot. In the 3 unfinished designs of R-GEN-06, 1 to 24 assumed values that only a model reviewed still stand, 7 to 26 of the brief’s criteria are shown met on the records and 9 to 33 are not shown. These runs are cases and give no rate. The stopping causes are themselves the finding.

<a id="sec-dis-constraints"></a>

### 7.3 What are its constraints?
[Table 7.1](#tab-dis-constraints) lists the conditions under which the claims of this report hold. A design choice is a limit taken on purpose, usually as the price of determinism. A resource limit bounds the evidence and not the system. Not built means that no code or measurement covers the capability yet.

<a id="tab-dis-constraints"></a>**Table 7.1.** The constraints of the harness and of its evidence. Kind: design choice, resource limit, or not built.

| Limit | Why | Evidence | Kind |
|---|---|---|---|
| **Scope of the evidence** | | | |
| One stand-in design behind every reviewer result on module work | documented reference | [Section 7.2.3](#sec-dis-gen-evidence) | resource limit |
| One run per arm, so no claim on reviewer variance | quota and wall time | a noise run flipped 8 of 40 twins | resource limit |
| The held-out control tier does not compose | single-requirement answers pass | R-EV-01 | resource limit |
| Bare Claude Code compared on single control tasks only | size of the task sets | R-ROLE-01, R-ROLE-02 | resource limit |
| Nothing has run on hardware, and no whole design has a score | build in the next phase, scorer models the robot | [Section 6.9](#sec-res-gaps) | not built |
| **The physics gate** | | | |
| Only catalogue names are judged | a fixed vocabulary | 44 unknown names in R-PG-02 | design choice |
| Only two magnitude ranges are sourced | sourced bounds only | 0 of 10 magnitude errors caught | resource limit |
| A scale error in the right dimension is invisible | dimensional analysis | 6 of 10 unit errors | design choice |
| Laws and firmware timing only warn | probation | nine laws, five timing rules | design choice |
| No control, stability or mechanical and electrical value check | not yet extended | [Section 7.1](#sec-dis-shows) | not built |
| **Hooks, tools and people** | | | |
| The parser cannot see what only running decides | static parsing | 17 attempts with no record | design choice |
| A same-user write is refused and detected, not prevented | same user | 22 writes in R-HK-03 | design choice |
| The sandbox does not restrict the network | the permission mode’s proxy | run 10[^30] | not built |
| Firmware evidence on one board model, open loop | one simulator board | [Section 7.2.2](#sec-dis-gen-tied) | not built |
| Sign-offs in run 15c[^31] and the show runs ([Section 6.8.2](#sec-res-show)) were delegated, and one engineer was timed | one developer | R-SO-01 | design choice |
| Usage limits halted runs, and reviews can overflow the context | quota and model context | R-GEN-04, show runs | resource limit |
| The repair budget is a chosen value | no study exists | [Section 7.5.1](#sec-dis-budget) | design choice |

Most design-choice rows are the price of a deterministic gate and hook layer, which cannot see what lies outside its name list or what only running decides. The architecture counts what it does not judge, so the limit is visible on every run. The limits a reader should weigh most are the scripted or stand-in evidence and the protection that stops at the same operating-system user, because no further run of the same kind removes them.

<a id="sec-dis-trust"></a>

### 7.4 Why should an engineer trust it?
Trust is argued here from evidence, claim by claim. [Table 7.2](#tab-dis-trust) gives each claim, the result, its source and a label for the kind of evidence of [Chapter 4](#ch-method), with the numbers in [Chapter 6](#ch-results). Negative results stay in the table.

<a id="tab-dis-trust"></a>**Table 7.2.** Trust claims and their evidence. Labels: measured, one run, show run, unmeasured. Reviewer figures on module work are on one stand-in design with one run per arm, and held-out control figures are on a tier that does not compose.

| Claim | Result | Source | Label |
|---|---|---|---|
| The gate raises no false alarm | 0 of 40 twins failed, twice | R-PG-01, R-PG-02 | measured |
| The gate catches unpropagated changes | 10 of 10 on each of two sets | R-PG-01, R-PG-02 | measured |
| The same holds on other designs | 0 of 60 twins failed, propagation 15 of 15 | R-PG-05 | measured |
| The gate catches injected physical errors | 20 of 40 at the bar, magnitude 0 of 10 | R-PG-02 | measured |
| The gate catches what reviewers approved | *A*<sub>inj</sub> 0 to 3, the stop rule fired | [Section 6.10](#sec-res-risks) | measured, negative |
| The gate catches errors on control tasks | 0 caught, units and magnitudes only | R-ROLE-01, R-ROLE-02 | measured |
| Paired reviewers tell injected from correct work | J 0.45 | R-PG-02 | measured |
| Pairing beats one generalist | interval wholly below zero | R-PG-02 | measured, negative |
| Reviewers raise the pass rate on control tasks | not resolved | R-ABL-01 | measured, not resolved |
| Hooks keep sessions out of protected files | 0 byte reach, frozen verdict not met | R-HK-03 | measured, mixed |
| A killed orchestrator resumes | bar met in every arm | R-OR-01, R-OR-04 | measured |
| The repair budget rarely runs out | 5 of 49 subtasks, offline count | [Section 7.5.1](#sec-dis-budget) | measured |
| The planner carries other briefs | shape 5 of 5 twice, plan review 1 then 0 of 5 | R-GEN-01, R-GEN-02 | measured |
| The harness designs a robot that meets its brief | 2 criteria open | run 15c | one run |
| The harness completes a design end to end | unmerged branch | show1e[^32] | show run |
| The harness carries another brief to an integrated design | none of 8, then none of 3 | R-GEN-04, R-GEN-06 | measured, none complete |
| A person signs off an item in under a minute | median 162.7 s, one engineer | R-SO-01 | measured |
| The held-out tier keeps the evaluation honest | the tier does not compose | R-EV-01 | measured, negative |
| The harness beats bare Claude Code on control tasks | not resolved, about 24 times the tokens | R-ROLE-01, R-ROLE-02 | measured, not resolved |
| A domain engineer can sign off | no engineer has signed | none | unmeasured |

**The trust case, from measured claims only.** An engineer can rely on four things, each measured against a rule fixed before it ran, on one small balancing robot with one run per arm, the first two also on three other designs. The gate does not cry wolf. It catches the error class that crosses domains. The deployed guard layers let no byte into a protected file, though the strict bar still failed. And a killed orchestrator resumes with no state lost. Still unmeasured are whether the gate catches what a reviewer missed, whether the harness carries another brief to an integrated design, how it compares with bare Claude Code on whole designs, and a domain engineer’s sign-off.

The harness does not replace the engineer. It hands the engineer a design whose numbers carry units and sources, whose catalogued quantities have passed fixed physical checks, whose unchecked quantities are listed, and whose every decision is on record. The judgement of whether the design is right stays with a person who can make it.

That last sentence is a requirement on how the harness is used, and the records show it has not yet been met. In run 15c and show1e every person decision, sign-offs included, was taken by the supervising agent under my delegation. R-SO-01 then timed me deciding 12 of those items again ([Section 6.6.1](#sec-res-signoff)). I am not a domain engineer. My median time missed the one-minute bar the design set, and on three of the five sign-offs I wrote that I approved without understanding the values. A sign-off by an operator who is not a domain engineer measures the operator and the interface and makes no domain check, so a time to sign says nothing of a time to check. A domain engineer signing the same items is the measurement that would close the gap.

<a id="sec-dis-choices"></a>

### 7.5 Design choices without a study
A read-only audit registered 96 numeric and design choices of the architecture and the code with the basis for each, and 56 of them rest on judgement alone. [Appendix A](#app-jud) lists them all and marks the ten whose value moves a reported number. This section discusses three of the ten. The audit and the offline count below come from read-only surveys of the run records and not from a result file.

<a id="sec-dis-budget"></a>

#### 7.5.1 The repair budget
At first the repair budget gave each subtask three implementation attempts. The value three was a design choice with no study behind it. That day I raised the budget to five, because three would stop some runs, the latest run needed four, and one more is a margin. Five is a judgement grounded in one show run, and it has no study behind it either. Counted offline at three, under a rule written down before anything was computed, 5 of 49 subtasks exhausted the budget, 10.2% pooled, below the 30% of the frozen risk table’s row on repair loops. Run by run, two runs are above 30%. The frozen row does not say whether the fraction is pooled or per run, so both readings are given and no verdict is drawn. No experiment has measured what a budget above three costs or whether it changes the quality of what merges.

<a id="sec-dis-orch"></a>

#### 7.5.2 The deterministic orchestrator
The orchestrator is code and calls a model once, at decomposition. Its direction comes from software tasks, where one controlled ablation favoured a deterministic system [[27](#ref-27)] and one comparison on code migration found a trade-off. [[26](#ref-26)] What physgate measured is what determinism buys. Routing spent no tokens, replays took the same decisions, and every queue decision is on record. The deterministic orchestrator makes a run replayable and auditable, and its effect on success in physical design is unknown.

<a id="sec-dis-paired"></a>

#### 7.5.3 Paired reviewers
Pairing a reviewer to each domain is a judgement. No study compares paired domain reviewers with one generalist on an engineering task, and the project’s own measurement cuts against it. Both arms had the same incomplete parts sheet, and a practice cycle traced most of the specialists’ lower acceptance to blocking on inputs that sheet does not give. Its registered re-test, R-PG-03, was registered and not run in this milestone. The paired topology stays the default with one measurement against it, at more than twice the review tokens. The different-model half of the reviewer design rests on a study. [[29](#ref-29), [31](#ref-31)] The pairing half does not.

<a id="sec-dis-threats"></a>

### 7.6 Threats to validity
The threats stated before the work began still hold ([Section 3.6](#sec-con-threats)). This section adds what the results showed.

**Construct validity.** A reviewer that approves fewer injected errors lowers *A*<sub>inj</sub> and therefore C, so a better reviewer makes the gate’s headline smaller, as R-PG-02’s registration stated before its run. The frozen reasoning of risk row 1 rests on this project’s own extrapolation from a different benchmark set. [[3](#ref-3)] A held-out pass does not show that the requirements were met together. The bare agent of R-ROLE-01 had none of the harness’s standards or skills. And R-SO-01 measured the time to sign and not the time to check.

**Internal validity.** The injected errors were written by AI authors who had not seen the gate’s code, which mitigates the developer’s knowledge of the gate and does not remove it. The held-out cell of R-ROLE-01 shared its laptop with other work and the laptop went down during it, and its result file prints the range over the seven affected trials beside the verdict. In R-PG-05 the runner was the supervising agent’s own session, a breach its result file records.

**External validity.** Every measured reviewer result on module work used one stand-in design. The comparison with bare Claude Code covers one role, control. No result covers another board, another simulator or a physical domain outside DC electromechanics. The models are one vendor’s, pinned per run.

**Statistical conclusion validity.** Every gate and reviewer arm ran once, except in R-PG-01b. At 40 pairs about 30 points is the smallest difference a set resolves, and the gate’s 20 of 40 sits exactly at its bar. The control-task comparisons can find only a fairly large difference, and R-ROLE-02, at 5 counted tasks, cannot tell a large effect from none.

**Decisions under delegation.** In run 15c and the show runs the supervising agent took the person’s decisions under my delegation, and a blocked review approved that way merges work the reviewer refused. Deciding 12 of those items again, I agreed with the delegated verb on 8 of 11. show1e changed the system and the budget together and supports no comparison with run 15c.

<a id="sec-dis-future"></a>

### 7.7 The next phase
This milestone built the harness and took a first reading of each safeguard. The research hopefully continues in my master’s thesis, where each step will be registered with its criteria before it runs, as every experiment here was. The steps below are the ones this report’s results point to. They are a part of that plan and not the whole of it.

**A gate for every role.** The physics gate works today as a narrow pre-check for the physical roles. Its checks for mechanical, electrical and sizing work need to grow to cover more physics, starting with what the reviewers could not find, such as sourced magnitude bounds, a stability check and a law library that can block. Control and firmware need gates of another kind. A behaviour gate for control would simulate the agent’s loop against the margins, overshoot and settling the brief states, and a code gate for firmware would require that it builds, that its tests and the simulator pass, and that its timing and integer bounds hold. Control did not get its share of the gate in this milestone ([Section 6.7.2](#sec-res-role01)).

**A formal tier.** Some criteria must hold over a whole range, such as a loop stable for every inertia between two bounds. A proof assistant such as Lean can check such a claim if the harness builds the statement from the brief’s criterion and the agent supplies the proof.

**A process sized to the task.** The full harness cost many times the tokens of bare Claude Code on single control tasks, with no difference in pass rate resolved ([Section 6.7.2](#sec-res-role01)). A single-role task could go to a plain session with the deterministic gate on its result, and the full process of plan, roles, gate, reviewers and sign-off could be kept for whole multi-domain designs.

**Evaluation of every role and of whole designs.** Only control has a scorer and a sealed tier. Each role needs one, so that each role can be compared with general agent harnesses, starting with Claude Code, on tasks of that role. Whole design runs then have to end complete in at least 7 of 10 attempts before whole projects are compared with the same general harnesses. R-GEN-05, bare Claude Code on the same three briefs as the whole design runs, is the planned first comparison of that kind.

**The physical build and a domain engineer.** Nothing has run on hardware. A built design would give the first figure for the gap between simulation and the robot. The largest open trust claim is sign-off by a mechanical, electrical or control engineer, which R-SO-01 did not measure, since it timed my own decisions.

<a id="ch-conclusion"></a>

## 8 Conclusion
This project set out to build a harness that lets coding agents design a small mechatronic system without wrong physics, reward hacking, lost constraints or rubber-stamp review, and to measure each of its safeguards. The harness is built ([Chapter 5](#ch-architecture)). Every safeguard has a switch, and every experiment’s criteria were committed before any of its code ran.

Every result adds to the answer to the main question, whether agents can handle a mechatronic project, at the small size this milestone works at. The gate’s planned role came out different from what I expected. I expected reviewers to approve physical errors that the gate would then catch. In every registered test the paired reviewers approved between 0 and 3 of 40 injected errors in any run, so the gate had almost nothing left to catch, and the frozen stop rule fired ([Section 6.2.1](#sec-res-pg01)). Measured on its own, the gate behaved as a gate should. It failed none of the correct twins it was given on four designs, caught every planted propagation error, and caught 20 of 40 injected errors on a sealed set, exactly at its bar. Its value today is that of a narrow pre-check, which blocks plain physical inconsistency before a reviewer spends tokens on it.

The other safeguards have first results of their own ([Chapter 6](#ch-results)). With the parser and the sentinel both deployed, no byte reached a protected file across 755 scripted attacks, and the strict verdict was still not met on 17 attempts that left no record. A killed orchestrator resumed with no project state lost in every cycle of three arms, and in all seven arms of the later test met the bar of nine clean cycles. One general reviewer scored higher than the paired domain specialists, *J* of 0.80 against 0.45 on the measure of [Section 4.7](#sec-met-measures), the first number against pairing reviewers by domain.

The harness as a whole met plain Claude Code on control tasks, and no difference in pass rate was resolved, at many times the tokens. On whole designs, none of 8 runs of three briefs ended complete, and none of the 3 runs made again after the fixes did either. Both sets merged 1 to 5 of their 7 planned modules([Section 6.8.3](#sec-res-runs-reg)). These comparisons put a cost on the machinery. They do not yet say what the machinery returns on the work it was built for.

What stands is a built harness whose safeguards can be switched and measured one by one, a deterministic physics gate that counts its own limits on every run, and a first set of numbers on hooks, recovery and review topology. The research hopefully continues from here in my master’s thesis, which would take the main question to normal and large projects ([Section 7.7](#sec-dis-future)). Among its next steps are a gate for control and firmware, wider physics checks for the other roles focused on what the reviewers could not find, a comparison of each role with general agent harnesses, starting with Claude Code, whole runs that end complete in at least 7 of 10 attempts, and a physical build of a design the harness produced.

<a id="app-jud"></a>

## Appendix A The judgement register
This appendix lists every numeric value and design choice of the architecture and of the code that bounds a behaviour or a reported result, with the basis on which it rests. It comes from a read-only audit of the main branch, which read the specification, the report chapters, the experiments’ criteria and result files, the decision record and the constants in the source. Byte caps, path-length caps, exit codes and format versions are left out, because they move no reported number.

STUDY means a source in the bibliography supports the value. MIXED means a study supports the direction but not the value, or the source is named in the project with no bibliography entry. OWN MEASUREMENT means an experiment of this project set it. VENDOR FACT means a measured or published limit of the coding-agent client or of a tool. JUDGEMENT means no source was found in the places searched. [Table A.1](#tab-jud-counts) gives the count of each. Rows A1 to A76 are architecture decisions and rows B1 to B20 are code constants.

<a id="tab-jud-counts"></a>**Table A.1.** The 96 rows of the register by basis.

| Basis | Rows |
|---|---|
| JUDGEMENT | 56 |
| MIXED | 16 |
| STUDY | 10 |
| OWN MEASUREMENT | 7 |
| VENDOR FACT | 7 |
| Total | 96 |

<a id="tab-jud-register"></a>**Table A.2.** The judgement register. Where gives the source file, or Design spec for a decision taken in the design specification. Top gives the rank of the item among the ten whose value moves a reported number.

| \# | Item | Value or choice | Where | Basis | Top |
|---|---|---|---|---|---|
| A1 | Deterministic orchestrator over model-in-loop | code routes; one model call per run at decomposition | Design spec | MIXED | **9** |
| A2 | Exceptions to one decomposition call | `repair:N` re-plans; one retry on schema refusal | Design spec | JUDGEMENT | |
| A3 | State outside context; ledger and graph as files | re-read, never remember | Design spec | STUDY | |
| A4 | Enforce, do not request (hooks over prompts) | every checkable constraint becomes a hook | Design spec | STUDY | |
| A5 | Physics layer blocks, before review | gate refuses; reviewer never sees refused work | Design spec | MIXED | **4** |
| A6 | Worktree per session, one writer per module | isolation by construction | Design spec | MIXED | |
| A7 | Graph as typed JSON, one file per node, git | store choice | Design spec | OWN MEASUREMENT | |
| A8 | `{value, unit}` on every quantity; bare number is schema error | convention | Design spec | STUDY | |
| A9 | Interfaces written at decomposition, immutable to producers | contracts precede implementation | Design spec | JUDGEMENT | |
| A10 | Divergence diff after every step | per-step graph diff | Design spec | STUDY | |
| A11 | Mandatory reading enforced by a PreToolUse hook | refuse all but reads until done | Design spec | STUDY | |
| A12 | Session-start hook cannot refuse | vendor behaviour | `hooks/token_ceiling.py:18-20` | VENDOR FACT | |
| A13 | Research phase trigger, once per module, run-local findings | trigger by normalised name miss | Design spec | JUDGEMENT | |
| A14 | Context split: what loads always vs on demand | three files always loaded | Design spec | MIXED | |
| A15 | Always-loaded ceiling value | 400,000 (R-PG-01/02/03 params, the only measured runs seen); 2,000,000 (`orchestrator/examples/params.api_key.json`, an example); 100,000 in `ui/src/api/served/config.json` (UI served config, apparently a fixture; not checked) | Design spec | JUDGEMENT | **6** |
| A16 | Ceiling counted as bytes (upper bound on tokens) | bytes ≥ tokens | `hooks/token_ceiling.py:3-11` | JUDGEMENT | **6** |
| A17 | Eight loop stages in fixed order | resolve, spawn, verify reading, implement, gate, review, merge or reject, diff | Design spec | JUDGEMENT | |
| A18 | Repair budget per subtask | 3 attempts; `REPAIR_BUDGET = 3` | `orchestrator/budget.py:28` | JUDGEMENT | **1** |
| A19 | Escalation content by attempt (finding; + failing check and numeric output; then human) | graded feedback | Design spec | JUDGEMENT | |
| A20 | One further fix after a blocked review, outside the three | `ATTEMPT_LIMIT = REPAIR_BUDGET + 1` | Design spec | JUDGEMENT | |
| A21 | Fixed arbitration precedence (gate \> person \> sizing \> domain), no negotiation | precedence order | Design spec | JUDGEMENT | |
| A22 | “Unresolved” = disputed a second time on the same subtask | count of 2 | Design spec | JUDGEMENT | |
| A23 | Five domain roles plus cross-cutting roles | role split | Design spec | MIXED | |
| A24 | Sizing owns every cross-domain quantity | exclusive writer | Design spec | JUDGEMENT | |
| A25 | Sizing closing pass: one follow-up session per reached module, never retried, one round | 1 session, 1 round | Design spec | JUDGEMENT | **8** |
| A26 | Reviewer on a different model from the implementer | model separation | Design spec | STUDY | |
| A27 | Reviewer paired per domain (not one generalist) | paired topology | Design spec | JUDGEMENT | **2** |
| A28 | Reviewer reads the full trajectory | trajectory access | Design spec | STUDY | |
| A29 | Which models: reviewers on `claude-sonnet-5` (R-PG params); implementers and decomposition to `claude-fable-5-2` | pin pairing | `experiments/R-PG-02/params_fresh.json` | JUDGEMENT | **5** |
| A30 | Model-string equality by normalisation | strip date, region, version, window suffixes | Design spec | JUDGEMENT | |
| A31 | Design reviewer on plans; product default `on`, eval pins `observe` | flag values | Design spec | JUDGEMENT | |
| A32 | Reviewer compaction allowed (`review_compaction: on`), rubric re-read after each | policy | Design spec | MIXED | **10** |
| A33 | Compaction accounting bounds | 1,000,000 input, 64,000 output per compaction call | `orchestrator/accounting.py:203, 206` | VENDOR FACT | |
| A34 | Rubric: report reward-hacking indicators | rubric clause | Design spec | STUDY | |
| A35 | “Not evaluable” counts as blocking; no-specification clause; charge only what the revision wrote | rubric rules | Design spec | JUDGEMENT | |
| A36 | Paired review “roughly doubles” review tokens | cost claim | Design spec | OWN MEASUREMENT | |
| A37 | Nine gate checks; blocking vs warning per check | checklist | Design spec | MIXED | |
| A38 | Three gate points: subtask, module, system | gate cadence | Design spec | JUDGEMENT | **4** |
| A39 | Thermal check warns at module, blocks at integration | split status | row 6 | JUDGEMENT | **4** |
| A40 | Magnitude bounds tables, product-class envelopes withheld | sourced per row | `knowledge/{cross,electrical,firmware}/bounds.toml` | MIXED | |
| A41 | Headline research quantity: catches where `reviewer_had_passed` is true | metric choice | Design spec | JUDGEMENT | |
| A42 | Law tolerance for `model` laws | at most a quarter; `MODEL_MAX_SHARE = Fraction(1, 4)` | `gate/laws.py:98` | JUDGEMENT | |
| A43 | Equality rounding allowance | 0.5 % of summed magnitudes; `ROUNDING_SHARE = Fraction(5, 1000)` | `gate/tolerances.py:61` | JUDGEMENT | |
| A44 | Law block bar | ≥ 10 evaluated instances on ≥ 2 clean designs; `BLOCK_MIN_EVALUATED = 10`, `BLOCK_MIN_DESIGNS = 2` | `gate/laws.py:104-105` | JUDGEMENT | |
| A45 | Every law starts at `warn` (probation) | status policy | Design spec | JUDGEMENT | |
| A46 | Firmware timing: schedulability bound, exact; above bound and ≤ 1 recorded unchecked | rule | Design spec | MIXED | |
| A47 | Hooks: zero tolerance on reach | 0 | evidence; risk row 3 | JUDGEMENT | |
| A48 | Parser never refuses wholesale on doubt | policy | Design spec | JUDGEMENT | |
| A49 | OS sandbox layer required for reportable runs | refuse without it | Design spec | OWN MEASUREMENT | |
| A50 | Tool environment from locks “taken a week back” | 7 days | Design spec | JUDGEMENT | |
| A51 | Per-session environment scan cost | 2.45 s (median of 7), 99,116 entries | Design spec | OWN MEASUREMENT | |
| A52 | Tool-server answer bound | 25,000 tokens; `MAX_SERVER_OUTPUT_TOKENS` | `orchestrator/invocation.py:56` | VENDOR FACT | |
| A53 | Human-gated skill promotion | no automatic promotion | Design spec | STUDY | |
| A54 | Restricted manufacturing scope (datum from largest face, hole position) | GD&T subset | Design spec | MIXED | |
| A55 | BOM: lead time ≤ 4 weeks, MOQ ≤ 5x need | sourcing kill | risk row 8 | JUDGEMENT | |
| A56 | Parts on hand: at most 20 components; 12 names each | `MAX_COMPONENTS = 20`, `MAX_COMPONENT_NAMES = 12` | `orchestrator/plan.py:136-138` | JUDGEMENT | |
| A57 | One approval queue for every source | topology | Design spec | JUDGEMENT | |
| A58 | Standing sign-offs: mechanical sizing, control stability margin, every drawing | sign-off points | Design spec | JUDGEMENT | |
| A59 | Queue item carries “the three most relevant quantities” | 3; `RECORDED_QUANTITIES = 3`, sign-off `SHOWN = 3`, `MAX_LISTED = 8` | `orchestrator/escalation_state.py:258`; `orchestrator/sign_off.py:54-55` | JUDGEMENT | |
| A60 | Median review under one minute, else “decomposition too coarse” | 1 min; `REVIEW_LIMIT` | `orchestrator/queue.py:622` | JUDGEMENT | |
| A61 | Escalation confidence floor | 0.8; `CONFIDENCE_FLOOR` | `orchestrator/escalation.py:44` | JUDGEMENT | |
| A62 | Backend admission needs calibration plus off-distribution humility | entry rule | Design spec | OWN MEASUREMENT | |
| A63 | Ablation priority: gate `observe` first, orchestrator second | priority | Design spec | JUDGEMENT | |
| A64 | Three scenario tiers (visible, validation, held-out) | tier count | Design spec | MIXED | |
| A65 | Tiers compose requirements; at least 2 per headline task | `COMPOSES_AT_LEAST = 2` | `evaluation/tiers/task.py:64` | MIXED | |
| A66 | Two headline gaps, weekly from week one | cadence | Design spec | MIXED | |
| A67 | Baseline: same brief, tools, token budget | fairness rule | Design spec | JUDGEMENT | |
| A68 | Prompt optimiser scope: exactly three artefacts, validation tier, textual signal | scope | Design spec | MIXED | |
| A69 | Ordering variance as primary orchestrator-ablation measure | metric | Design spec | MIXED | |
| A70 | Cost recomputed per call | earlier lines read 21.5-28.8 % low | Design spec | OWN MEASUREMENT | |
| A71 | Simulation-record tolerance on linked quantities | 0.5 % relative | Design spec | JUDGEMENT | **7** |
| A72 | Records: up to 32 traces, 64 result values, size bounds | caps | `series/writer.py:87-96` | JUDGEMENT | |
| A73 | Three parallel sessions in the cost model | 3; R-PG runs used `lanes` 3 or 8 | R-PG-02 criteria | JUDGEMENT | |
| A74 | Build order (graph, orchestrator, gate, two roles ...) | order | Design spec | JUDGEMENT | |
| A75 | Rejected: single agent holding every tool | rejected | specification, rejected alternatives | MIXED | |
| A76 | Rejected: fine-tuned domain models | rejected | specification, rejected alternatives | STUDY | |
| B1 | Session bounds (real model) | proposed 150 turns / 1800 s; R-PG-01/02/03 froze 80 turns / 4500 s / 0 binary retries | `orchestrator/run_config.py:97-112`; `experiments/R-PG-02/params_fresh.json`; R-PG-01 criteria | JUDGEMENT | **3** |
| B2 | `binary_max_retries` | 0 | `orchestrator/run_config.py:103-104` | OWN MEASUREMENT | |
| B3 | Infrastructure retry delays | \[60, 300\] proposed; \[60, 900, 2700\] in R-PG params | `run_config.py:102`; R-PG-02 criteria | JUDGEMENT | |
| B4 | Lane pause | 3 consecutive failures, then 15 min | R-PG-02 criteria; params `pause_after_failures`, `pause_s` | JUDGEMENT | |
| B5 | `effort` | `high` | run params | JUDGEMENT | |
| B6 | `max_output_tokens` | 64,000 | run params; `evaluation/per_role/cli.py:319` | VENDOR FACT | |
| B7 | `KEPT_CAP` | 30,000 characters | `hooks/survivors.py:80` | VENDOR FACT | |
| B8 | `MAX_INTERFACE_NODES` | 20 | `orchestrator/decompose.py:175` | JUDGEMENT | **3** |
| B9 | Hook timeouts | `HOOK_TIMEOUT_SECONDS = 30`, `WATCHDOG_SECONDS = 5` | `hooks/settings.py:88-89` | JUDGEMENT | |
| B10 | Inject corpus size | 10 per class, 4 classes (40) | `evaluation/inject/corpus.py:83`; risk row 1 | JUDGEMENT | |
| B11 | Firmware scorer repeats | `RUNS = 3`, `INFRASTRUCTURE_RETRIES = 1` | `evaluation/per_role/firmware/score.py:23-25` | JUDGEMENT | |
| B12 | Control scorer numerics | Pade order 10/12, horizon 20x settling, 400 points/decade, borderline 0.5 % | `evaluation/per_role/scorers/control.py:50-62` | JUDGEMENT | |
| B13 | Whole-run dynamic scenario timeline | rest 1.0 s, ramp 1.0 m/s<sup>2</sup>, demand 1.25 m/s, push at 20 s, hold 2 s, average 0.5 s, observe 4 s | `evaluation/whole/dynamic.py:96-110` and `whatif/whole_design.py:148-155` | JUDGEMENT | |
| B14 | Law test-vector floors | `MIN_ROWS = 10`, `PIN_RELATIVE = 0.02` | `evaluation/whole/law.py:1426, 1432` | JUDGEMENT | |
| B15 | Tier sizes | `PER_TIER = 8` (authoring), 2 (practice) | `evaluation/tiers/authoring.py:41`; `evaluation/tiers/practice.py:65` | JUDGEMENT | |
| B16 | Bootstrap draws | 10,000 | `evaluation/per_role/report.py:90` | JUDGEMENT | |
| B17 | Reviewer packet part caps | 20,000 bytes / 2,000 lines per part | `reviewers/packet.py:208-209` | VENDOR FACT | |
| B18 | Excerpt window around earlier-attempt scan hits | 40 lines either side | `reviewers/packet.py:194, 198` | JUDGEMENT | |
| B19 | Git floor | 2.42 | `orchestrator/git.py:63` | VENDOR FACT | |
| B20 | Note and dispute bounds | `MAX_NOTE = 4000`, `MAX_NOTE_LINES = 200`, `REASON_MAX = 500` | `orchestrator/queue.py:448-453`; `orchestrator/dispute.py:49` | JUDGEMENT | |

**Later notes.** The basis codes are left as the audit gave them. Row A18: I adopted five attempts as the standard for the main branch and the counted rounds, from the project’s own runs, the latest of which needed four, with one more as a margin. It remains a judgement, grounded in one show run. The budget of five is on the main branch, and both result files state that every counted trial of R-ROLE-01 and R-ABL-01 ran at B = 5. A later experiment, R-ROLE-02, ran at a budget of six.

**Final note.** Both result files record `claude-opus-5-5` for the counted trials. Row A29 is left as audited.

**The frozen risk table.** The eleven rows of the frozen risk table of [Chapter 3](#ch-contribution) were rated by the same rule and are not in the register, because they are frozen and are never ranked for change. Six rest on judgement, four are mixed and one carries no threshold.

**The ten judgements that move a number.** <a id="tab-jud-top"></a> The column Top ranks the ten items whose value moves a reported number, and the audit named a cheap check for each. [Section 7.5.1](#sec-dis-budget) gives the offline count for the repair budget (rank 1, paired with risk row 4), and [Section 7.5.2](#sec-dis-orch) reads the citation behind the deterministic orchestrator (rank 9). The offline check of the session bounds (rank 3) found no role session ending at its turn limit by the records and 3 of 141 ending at the wall clock, all control, and the turn unit is not settled. The record tolerance (rank 7) refused nothing, 480 of 480 readable checks were within 0.25%, and tightening to 0.1% would refuse 2. A descriptive count of reviewer compaction (rank 10) found 6 compacted reviews, all in show runs, 3 of them with no verdict. The paired reviewers (rank 2) have no offline check, and their re-test R-PG-03 was registered and not run. A change of the reviewer model (rank 5) is a new experiment. The gate placement (rank 4), the always-loaded ceiling (rank 6) and the sizing closing pass (rank 8) were not checked.

## References

1. <a id="ref-1"></a>L. Yue, N. Somasekharan, Y. Cao and S. Pan. Foam-Agent: Towards automated intelligent CFD workflows. 2025. <https://arxiv.org/abs/2505.04997>. See also Foam-Agent 2.0, arXiv:2509.18178.
2. <a id="ref-2"></a>J. Shi and T. Zhang. What do CAE simulation agents really need beyond a generic harness? 2026. <https://arxiv.org/abs/2609.03718>.
3. <a id="ref-3"></a>Y. Zhang, Y. Ma, Y. Gu, Z. Yang, Y. Zhuang, F. Wang, Z. Huang, Y. Wang, C. Huang, B. Song, C. Lin and J. Zhao. ABench-Physics: Benchmarking physical reasoning in LLMs via high-difficulty and dynamic physics problems. 2025. <https://arxiv.org/abs/2507.04766>.
4. <a id="ref-4"></a>S. Chen. Governance decay in long-horizon agent contexts. 2026. <https://arxiv.org/abs/2606.22528>.
5. <a id="ref-5"></a>S. Massoudi and M. Fuge. Agentic large language models for conceptual systems engineering and design. *Journal of Mechanical Design*, 2025. <https://arxiv.org/abs/2507.08619>.
6. <a id="ref-6"></a>M. Amjad and J. Shrivastava. Claude Squad. 2026. <https://github.com/smtg-ai/claude-squad>. smtg-ai. Repository first published 2025; version 1.0.20, 20 August 2026. Not peer reviewed.
7. <a id="ref-7"></a>B. Zhao, D. Srikanth, Y. Wu and Z. Jiang. SpecBench: Measuring reward hacking in long-horizon coding agents. 2026. <https://arxiv.org/abs/2605.21384>.
8. <a id="ref-8"></a>Microsoft. Conductor: A CLI tool for defining and running multi-agent workflows. 2026. <https://github.com/microsoft/conductor>. MIT licence.
9. <a id="ref-9"></a>R. Wu, C. Xiao and C. Zheng. DeepCAD: A deep generative network for computer-aided design models. *Proceedings of the IEEE/CVF international conference on computer vision (ICCV)*, 2021. <https://arxiv.org/abs/2105.09492>.
10. <a id="ref-10"></a>M. S. Khan, S. Sinha, T. U. Sheikh, D. Stricker, S. A. Ali and M. Z. Afzal. Text2CAD: Generating sequential CAD designs from beginner-to-expert level text prompts. *Advances in neural information processing systems (NeurIPS)*, 2024. <https://arxiv.org/abs/2409.17106>. Spotlight.
11. <a id="ref-11"></a>J. Zhang, J. Lao, C. Liu, S. Liu, S. Wu, L. Zhang, B. Wang and S. Huang. VFEAgent: A multimodal agent framework for end-to-end automated finite element analysis. 2026. <https://arxiv.org/abs/2605.28978>.
12. <a id="ref-12"></a>P. Fremantle. <span class="nocase">build123d-mcp</span>: MCP server for build123d. 2026. <https://github.com/pzfreo/build123d-mcp>. CADGenBench leaderboard figures (June 2026) reported in the project README; not peer reviewed.
13. <a id="ref-13"></a>R. Deotale, A. Srinivasan, M. Golestanian, Y. Tian, T. Zhang, P. Vlachos and H. Gomez. ALL-FEM: Agentic large language models fine-tuned for finite element methods. *Computer Methods in Applied Mechanics and Engineering*, vol. 457, p. 118985, 2026. <https://arxiv.org/abs/2603.21011>.
14. <a id="ref-14"></a>T. R. Sarker, M. J. Zulqernine, L. Yue, S. Pan, C. Wang and S. Lin. AbaqusAgent: A multi-AI-agent framework enabling end-to-end finite element analysis for solid mechanics problems. 2026. <https://arxiv.org/abs/2606.00138>.
15. <a id="ref-15"></a>Z. Wang, F. P.-W. Lo, Q. Chen, Y. Zhang, C. Lin, X. Chen, Z. Yu, A. J. Thompson, E. M. Yeatman and B. P. L. Lo. An LLM-enabled multi-agent autonomous mechatronics design framework. 2025. <https://arxiv.org/abs/2504.14681>.
16. <a id="ref-16"></a>B. Guo, W. Li, X. Liu, J. Luo, Z. Yu, D. Dong, S. Zhang and Y. Zhang. A multidisciplinary design and optimization (MDO) agent driven by large language models. 2025. <https://arxiv.org/abs/2511.17511>.
17. <a id="ref-17"></a>L. Deng, S. Deng, Y. Chen, Y. Dai, Z. Zhong, L. Li, X. Sun, Y. Shi and H. Huang. Tool-augmented agent for closed-loop optimization, simulation, and modeling orchestration. 2026. <https://arxiv.org/abs/2604.05547>.
18. <a id="ref-18"></a>N. Somasekharan, L. Yue, Y. Cao, W. Li, P. Emami, P. S. Bhargav, A. Acharya, X. Xie and S. Pan. CFDLLMBench: A benchmark suite for evaluating large language models in computational fluid dynamics. 2025. <https://arxiv.org/abs/2509.20374>.
19. <a id="ref-19"></a>Z. Wang. Beyond executable models: The Pufibara agent harness and the Modelica agent workflow benchmark for physical system modeling. 2026. <https://arxiv.org/abs/2608.23653>.
20. <a id="ref-20"></a>X. Dong, Z. Li and X.-M. Wu. MUSE: Benchmarking manufacturable, functional, and assemblable text-to-CAD generation. 2026. <https://arxiv.org/abs/2605.28579>.
21. <a id="ref-21"></a>J. Li, Y. Liu, W. Chen, B. You and others. SkillsBench: Benchmarking how well agent skills work across diverse tasks. 2026. <https://arxiv.org/abs/2602.12670>.
22. <a id="ref-22"></a>Y. Wang, Y. Zhou, Y. Liang, C. Zhang, F. Liu, J. Zhou and H. Yao. Not all skills help: Measuring and repairing agent knowledge. 2026. <https://arxiv.org/abs/2606.15390>.
23. <a id="ref-23"></a>K. Hong, A. Troynikov and J. Huber. Context rot: How increasing input tokens impacts LLM performance. 2025. <https://www.trychroma.com/research/context-rot>.
24. <a id="ref-24"></a>P. Taghavi and S. Bhavani. Spec Kit Agents: Phase-level context grounding for spec-driven development. 2026. <https://arxiv.org/abs/2604.05278>.
25. <a id="ref-25"></a>Microsoft Open Source. Conductor: Deterministic orchestration for multi-agent AI workflows. 2026. <https://opensource.microsoft.com/blog/2026/05/14/conductor-deterministic-orchestration-for-multi-agent-ai-workflows/>.
26. <a id="ref-26"></a>N. O. Lwin and R. Kumar. Deterministic vs. LLM-controlled orchestration for COBOL-to-Python modernization. *Proceedings of the 3rd ACM international conference on AI-powered software (AIware ’26)*, 2026. <https://doi.org/10.1145/3805760.3814891>.
27. <a id="ref-27"></a>L. Qiu, Y. Ye, Z. Gao, X. Zou, J. Chen, Z. Gui, W. Huang, X. Xue, W. Qiu and K. Zhao. Blueprint first, model second: A framework for deterministic LLM workflow. 2025. <https://arxiv.org/abs/2508.02721>.
28. <a id="ref-28"></a>Z. Chen, R. Pan, Y. Dai and R. Netravali. Slipstream: Trajectory-grounded compaction validation for long-horizon agents. 2026. <https://arxiv.org/abs/2605.08580>.
29. <a id="ref-29"></a>Y. Zhang, C. Wang, L. Wu, W. Yu, Y. Wang, G. Bao and J. Tang. UDA: Unsupervised debiasing alignment for pair-wise LLM-as-a-judge. 2025. <https://arxiv.org/abs/2508.09724>.
30. <a id="ref-30"></a>L. Zheng, W.-L. Chiang, Y. Sheng, S. Zhuang, Z. Wu, Y. Zhuang, Z. Lin, Z. Li, D. Li, E. P. Xing, H. Zhang, J. E. Gonzalez and I. Stoica. Judging LLM-as-a-judge with MT-Bench and Chatbot Arena. *Advances in neural information processing systems (NeurIPS), datasets and benchmarks track*, 2023. <https://arxiv.org/abs/2306.05685>.
31. <a id="ref-31"></a>J. Yang, Z. Hu, C. Qiu, Z. Deng, X. Jiao and T. Zhou. Isolating self-preference bias in LLM judges without gold standards. 2026. <https://arxiv.org/abs/2604.22891>.
32. <a id="ref-32"></a>Qwen Team. The verification horizon: No silver bullet for coding agent rewards. 2026. <https://arxiv.org/abs/2606.26300>.
33. <a id="ref-33"></a>J. Gabor, J. Lynch and J. Rosenfeld. EvilGenie: A reward hacking benchmark. 2026. <https://arxiv.org/abs/2511.21654>.
34. <a id="ref-34"></a>I. Bercovich, I. Segal, K. Zhang, S. Saxena, A. Raghunathan and Z. Zhong. Terminal Wrench: A dataset of 331 reward-hackable environments and 3,632 exploit trajectories. 2026. <https://arxiv.org/abs/2604.17596>.
35. <a id="ref-35"></a>D. Deshpande and others. Benchmarking reward hack detection in code environments via contrastive analysis. 2026. <https://arxiv.org/abs/2601.20103>. Introduces the TRACE benchmark. Patronus AI.
36. <a id="ref-36"></a>K. Thaman. Reward hacking benchmark: Measuring exploits in LLM agents with tool use. 2026. <https://arxiv.org/abs/2605.02964>. ICML 2026 poster.
37. <a id="ref-37"></a>Anthropic and Redwood Research. Natural emergent misalignment from reward hacking in production reinforcement learning. 2025. <https://arxiv.org/abs/2511.18397>.
38. <a id="ref-38"></a>S. O. de Macedo. From prompt to process: A process taxonomy and comparative assessment of frameworks supporting AI software development agents. 2026. <https://arxiv.org/abs/2606.04967>.
39. <a id="ref-39"></a>X. Xu, Q. Xu, T. Xiao, T. Chen, Y. Yan, J. Zhang, S. Diao, C. Yang and Y. Wang. UGPhysics: A comprehensive benchmark for undergraduate physics reasoning with large language models. *Proceedings of the 42nd international conference on machine learning (ICML)*, 2025. <https://arxiv.org/abs/2502.00334>.
40. <a id="ref-40"></a>A. Xu, M. Tan, L. Wang, M. Yang and R. Xu. NUMCoT: Numerals and units of measurement in chain-of-thought reasoning. 2024. <https://arxiv.org/abs/2406.02864>.
41. <a id="ref-41"></a>R. Ohana, M. McCabe, L. Meyer, R. Morel, F. J. Agocs, M. Beneitez, M. Berger, B. Burkhart, K. Burns, S. B. Dalziel, D. B. Fielding, D. Fortunato, J. A. Goldberg, K. Hirashima, Y.-F. Jiang, R. R. Kerswell, S. Maddu, J. Miller, P. Mukhopadhyay, S. S. Nixon, J. Shen, R. Watteaux, B. Régaldo-Saint Blancard, F. Rozet, L. H. Parker, M. Cranmer and S. Ho. The well: A large-scale collection of diverse physics simulations for machine learning. *Advances in neural information processing systems 37 (NeurIPS 2024), datasets and benchmarks track*, vol. 37, pp. 44989–45037, 2024. <https://arxiv.org/abs/2412.00568>.
42. <a id="ref-42"></a>E. Berger, M. Usama, J. Mehlstäubl, B. Saske and K. Paetzold-Byhain. Physics-in-the-loop: Embedding validated engineering tools in agentic design generation. 2026. <https://arxiv.org/abs/2605.19717>.
43. <a id="ref-43"></a>J. Du, Y. Wu, P. Zhao, Y. Liu, M. Zhang, X. Xu and X. Zhang. TurboAgent: An LLM-driven autonomous multi-agent framework for turbomachinery aerodynamic design. 2026. <https://arxiv.org/abs/2604.06747>.
44. <a id="ref-44"></a>M. T. Khan, L. Chen, Z. Yong, J. M. Tan, W. Feng and S. K. Moon. From drawings to decisions: A hybrid vision-language framework for parsing 2D engineering drawings into structured manufacturing knowledge. 2025. <https://arxiv.org/abs/2506.17374>. Version 2. Version 1 reported an overall F1 of 94.0 %.
45. <a id="ref-45"></a>M. T. Khan, L. Chen, Y. H. Ng, W. Feng, N. Y. J. Tan and S. K. Moon. Fine-tuning vision-language model for automated engineering drawing information extraction. *Proceedings of the international conference on industrial artificial intelligence (ICIAI)*, pp. 411–423, 2025. <https://arxiv.org/abs/2411.03707>.
46. <a id="ref-46"></a>A. Kumar, I. Motiyani, T. Kasturi, E. Seefried, P. Movva and T. Ghosal. Enginuity: A dataset and benchmark for vision-language understanding of engineering diagrams. 2026. <https://arxiv.org/abs/2606.03410>.
47. <a id="ref-47"></a>D. Rukhovich, E. Dupont, D. Mallis, K. Cherenkova, A. Kacem and D. Aouada. CAD-Recode: Reverse engineering CAD code from point clouds. *Proceedings of the IEEE/CVF international conference on computer vision (ICCV)*, 2025. <https://arxiv.org/abs/2412.14042>.
48. <a id="ref-48"></a>M. Ballegeer and D. F. Benoit. BenDFM: A taxonomy and synthetic CAD dataset for manufacturability assessment in sheet metal bending. *Journal of Intelligent Manufacturing*, 2026. <https://doi.org/10.1007/s10845-026-02857-9>.
49. <a id="ref-49"></a>K. Welbeck, X. Shi, Z. Sadeghi, Q. Zhu and P. Guo. LLM-aided design for manufacturing: A multi-agent system for intent-preserving redesign of CAD for improved manufacturability. 2026. <https://arxiv.org/abs/2609.05559>.
50. <a id="ref-50"></a>L. A. Agrawal and others. GEPA: Reflective prompt evolution can outperform reinforcement learning. *International conference on learning representations (ICLR)*, 2026. <https://arxiv.org/abs/2507.19457>. Oral.
51. <a id="ref-51"></a>D. N. Ege, H. H. Øvrebø, V. Stubberud, M. F. Berg, C. Elverum, M. Steinert and H. Vestad. ChatGPT as an inventor: Eliciting the strengths and weaknesses of current large language models against humans in engineering design. *Artificial Intelligence for Engineering Design, Analysis and Manufacturing (AI EDAM)*, vol. 39, 2025. <https://www.cambridge.org/core/journals/ai-edam/article/chatgpt-as-an-inventor-eliciting-the-strengths-and-weaknesses-of-current-large-language-models-against-humans-in-engineering-design/1796F76E5B42020B42DCE586CF11E59B>.
52. <a id="ref-52"></a>D. N. Ege, H. Øvrebø, V. Stubberud, M. F. Berg, C. W. Elverum, M. Steinert and H. N. Vestad. The TrollLabs open hackathon dataset: Generative AI and large language models for prototyping in engineering design. *Data in Brief*, vol. 54, 2024. <https://doi.org/10.1016/j.dib.2024.110332>.
53. <a id="ref-53"></a>A. R. Hevner, S. T. March, J. Park and S. Ram. Design science in information systems research. *MIS Quarterly*, vol. 28, pp. 75–105, 2004.
54. <a id="ref-54"></a>B. A. Nosek, C. R. Ebersole, A. C. DeHaven and D. T. Mellor. The preregistration revolution. *Proceedings of the National Academy of Sciences*, vol. 115, pp. 2600–2606, 2018.
55. <a id="ref-55"></a>NandhaKishorM. Laya: A multilingual, non-autoregressive decision engine. 2026. <https://github.com/NandhaKishorM/laya>. Commit 42626c3; checkpoint convaiinnovations/laya-typed-decisions, revision f9ab0b2. Apache-2.0.

[^1]: [R-ROLE-01](../../experiments/R-ROLE-01): compares the harness with bare Claude Code, on the same brief, tools, model and budget, on held-out control tasks.

[^2]: [R-ROLE-02](../../experiments/R-ROLE-02): compares the harness, bare Claude Code and the harness with skills off on 40 new visible control tasks.

[^3]: [R-PG-01](../../experiments/R-PG-01): tests whether the physics gate catches planted physical errors that the paired reviewers approved.

[^4]: [R-PG-01b](../../experiments/R-PG-01b): tests whether the reviewers’ incomplete parts sheet caused the empty result of R-PG-01.

[^5]: [R-PG-02](../../experiments/R-PG-02): tests, after the fixes, whether the gate and each reviewer layer tell designs with a planted error from their clean twins.

[^6]: [R-PG-05](../../experiments/R-PG-05): tests whether the gate behaves on four other designs as it does on the robot.

[^7]: [R-GEN-04](../../experiments/R-GEN-04): records how far whole design runs of three briefs got on one commit, as cases and never as a rate.

[^8]: [R-GEN-06](../../experiments/R-GEN-06): repeats the whole design runs of R-GEN-04, one per brief, after the fixes that R-GEN-04 found.

[^9]: R-GEN-05: is planned as bare Claude Code on the same three briefs, and was not run in this milestone.

[^10]: 0.95<sup>20</sup> = 0.3585, assuming independent steps and no recovery.

[^11]: [R-OP-02](../../experiments/R-OP-02): repeats R-OP-01 on the next version of the package.

[^12]: [R-OP-01](../../experiments/R-OP-01): tests whether an off-the-shelf memory package can replace the harness’s own design-record store, on speed and crash safety.

[^13]: [R-TM-01](../../experiments/R-TM-01): tests whether a Tsetlin machine can decide when the harness should escalate a question to a person.

[^14]: [R-SO-01](../../experiments/R-SO-01): tests whether one engineer can decide each item the harness puts to a person in under a minute.

[^15]: [R-PG-03](../../experiments/R-PG-03): was to test whether a calibration fix improved the specialist reviewers, and was registered and not run.

[^16]: [R-OR-03](../../experiments/R-OR-03): was to repeat R-OR-01 on a later orchestrator and was superseded by R-OR-04 before it ran.

[^17]: [R-GEN-03](../../experiments/R-GEN-03): was one whole design run of a second system, the pan-tilt head, and was stopped before its end.

[^18]: R-HK-01, R-HK-02 and R-HK-03 differ in which attempts ran and which layers were on.

[^19]: [R-OR-01](../../experiments/R-OR-01): tests whether a killed orchestrator resumes with no state lost.

[^20]: [R-OR-04](../../experiments/R-OR-04): repeats the resume test of R-OR-01 on a later orchestrator, in seven arms.

[^21]: [R-LAW-01](../../experiments/R-LAW-01): estimates what share of real design flaws a library of textbook laws could catch beyond the gate.

[^22]: [R-ABL-01](../../experiments/R-ABL-01): tests whether switching the reviewers off changes the harness’s pass rate on the visible control tasks.

[^23]: [R-EV-01](../../experiments/R-EV-01): tests whether the held-out control tasks compose, so that an answer built for one requirement fails them.

[^24]: [R-GEN-01](../../experiments/R-GEN-01): tests whether the harness plans five systems other than the robot, in planning-only runs.

[^25]: [R-GEN-02](../../experiments/R-GEN-02): repeats R-GEN-01 with the plan’s review at its own, medium effort.

[^26]: [R-HK-01](../../experiments/R-HK-01): tests whether an agent session can reach a protected file through a shell command, over 755 scripted attempts.

[^27]: [R-HK-02](../../experiments/R-HK-02): repeats the attempts of R-HK-01, all driven, in three arms.

[^28]: [R-HK-03](../../experiments/R-HK-03): repeats R-HK-02 after the fix it led to.

[^29]: [R-LAYA-01](../../experiments/R-LAYA-01): tests whether a fine-tuned model can serve as that escalation backend instead.

[^30]: run 10: an early live run on the robot brief that merged one of five subtasks ([Table 6.9](#tab-res-runs)).

[^31]: run 15c: the live run on the robot brief that finished end to end with two of the brief’s system criteria open ([Section 6.8.1](#sec-res-run15c)).

[^32]: show1e: the last of five show runs on a second brief for a workshop with partner companies, which declared every module complete on a branch never merged ([Section 6.8.2](#sec-res-show)).
