# Gates, Reviewers and Whole Runs: Coding Agents for Mechatronic Design Projects

**Yasin Hessnawi**, **Ole Tobias Næss**, **Linga Reddy Cenkeramaddi**, **Daniel Hagen** (corresponding author)

University of Agder, Grimstad, Norway

> [!NOTE]
> **Version:** the authors' manuscript as it stood on 23 December 2026, the day the paper was submitted to the 13th International Conference on Mechatronics and Robotics Engineering (ICMRE 2027). It has not been peer reviewed yet.
>
> **Rights:** the paper belongs to its four authors. Its text, tables and figures are not covered by this repository's [MIT licence](../../LICENSE). Please ask the authors before you reuse them.
>
> **Data:** the folders behind E1 to E10 are listed in the [project README](../../README.md#icmre-2027-paper).

## Abstract

Coding agents now drive engineering tools, but a design that runs can still break physics. This paper presents a harness that takes a coding agent through a whole mechatronic design project and measures it in pre-registered experiments. A design-state graph gives every quantity a unit and source. Hooks refuse forbidden actions. A deterministic physics gate blocks work before reviewers on a different model see it. The gate accepted all 40 correct twins of one robot design, caught every planted cross-domain error, and repeated both results on three other designs. Across four error classes, it caught 20 of 40 planted errors on an unseen set. Domain-paired reviewers did not beat one general reviewer, scoring 0.45 against 0.80 (where 1 is perfect); they approved so few planted errors that the gate had little left to catch. In the latest of three studies, 2 of 3 whole design runs finished complete without human intervention. The records show 28 of 31 and 41 of 43 criteria of the two briefs met, making hardware the next step. The earlier studies, of 8 and 3 runs, had none complete, mostly due to compute quota and harness engineering limits. On single control engineering tasks, the harness showed no resolved gain over the bare agent, using about 24 times the tokens.

**Keywords:** Mechatronic design automation, large language model agents, physics-based verification, design review, pre-registration, deterministic orchestration

<a id="sec-intro"></a>

## I. Introduction

Coding agents now operate engineering tools. Benchmarks built from real software issues measure them [[1](#ref-1)], and agents that drive fluid dynamics solvers run whole simulation workflows from a text request [[2](#ref-2)]. The open problem is whether the result is correct. Simulation agents scored on the result as well as the run show a gap between the two [[3](#ref-3)], and generated CAD code can execute while its assembly is wrong [[4](#ref-4)]. Physical reasoning remains a weak point of current models [[5](#ref-5)]. In a mechatronic design that compiles and simulates, a motor can still be too weak for its load, a driver can be asked for more current than it carries, and a control gain can be tuned for a plant mass that has since changed.

A whole mechatronic project crosses sizing, mechanical, electrical, firmware and control design, which the established guideline for mechatronic systems treats as one interdisciplinary development [[6](#ref-6)]. One actuator choice binds the current budget, the loop gains and the mounting at once, so an error made in one domain surfaces in another, where a review held within one domain can miss it. A project also runs for hours. Agents compact their context on the way, and constraints stated once at the start can be lost when they do [[7](#ref-7)]. A shared design-state graph helps several agents keep requirements traceable [[8](#ref-8)], and the numbers in it still have to agree across domains.

A custom harness was built around an existing coding agent to address these problems. One model call plans the modules, and from then on code decides what runs. A design-state graph in version control holds every quantity as a value with a unit and a source. Hooks refuse forbidden actions before they run. A deterministic physics gate, added as part of the harness, checks units, magnitudes, balances and propagation across domains, and blocks work before any reviewer sees it. A reviewer paired to each domain role runs on a different model from the implementer. Each safeguard can be switched off, so its effect can be measured. The harness targets small DC electromechanical systems.

Four questions are addressed. Does the gate catch physical errors that the reviewers approved? Do reviewers paired to each domain beat one general reviewer on the same model? How far do whole design runs get, and what stops them? Does the harness beat the bare coding agent on single control engineering tasks?

The paper makes three contributions. (a) A gate-before-review architecture for agentic mechatronic design. (b) Pre-registered tests of the gate, the reviewers, the hooks and recovery. The gate accepted every correct twin and caught every planted propagation error on four designs, and pairing reviewers by domain did not beat one general reviewer. (c) Whole design runs of three mechatronic briefs, with how each run ended and why.

<a id="sec-related"></a>

## II. Related Work

Foam-Agent automates fluid dynamics workflows from a request in natural language [[2](#ref-2)]. Benchmarks that look past execution report a gap. Several suites for simulation agents count a case as solved once it converges or a model judge approves it, and such scores diverge from field-level ones [[3](#ref-3)]. CFDLLMBench scores executability and solution accuracy apart [[9](#ref-9)]. Models’ limits in physical reasoning show most when a problem’s conditions are varied [[5](#ref-5)], and a physics check handed to a model would inherit that weakness.

Closest to this venue’s domain, Wang et al. place a high-level planning agent over agents for structure, electronics, control and software, and report a working autonomous vessel for water-quality monitoring [[10](#ref-10)]. Massoudi and Fuge introduce a design-state graph, a serialisable representation whose nodes bundle requirements, physical embodiments and executable physics models, built and refined by a team of agent roles. They report low requirement coverage and fidelity gaps in the generated code [[8](#ref-8)]. Three recent agent systems close a loop between design and evaluation. COSMO-Agent iterates over CAD generation, simulation and geometry revision until the constraints are satisfied [[11](#ref-11)]. TurboAgent coordinates agents for turbomachinery design and keeps high-fidelity simulation for the final verification [[12](#ref-12)]. Physics-in-the-Loop feeds results from validated engineering tools back to the agent [[13](#ref-13)]. In the reviewed work, a physical check either feeds back to the agent or runs at the end. The present harness adds a check across domains that blocks work before review, over a graph in which every quantity carries a unit and a source. Model-based engineering has long studied such consistency checks on mechatronic systems [[14](#ref-14)], and a review of model management tools found that 40% can check models of different domains [[15](#ref-15)].

A controlled comparison on legacy code migration tested whether code or a model should route the work. Deterministic orchestration reached comparable correctness, improved the worst case, varied less between runs and used fewer tokens [[16](#ref-16)]. Blueprint First encodes an expert procedure as source code and calls the model only for bounded sub-tasks [[17](#ref-17)].

An early study of model judges found position and verbosity biases [[18](#ref-18)], and later work quantifies a judge’s preference for its own answers [[19](#ref-19)]. Both motivate a reviewer on a different model from the implementer. Reward hacking, in which an agent satisfies the tests without solving the task, motivates held-out tests, a second set of tests that the agent never sees. SpecBench separates visible validation tests from held-out tests that combine the same features, and finds that frontier agents saturate the first and still fall short on the second [[20](#ref-20)].

<a id="sec-harness"></a>

## III. Method

<a id="sec-design"></a>

### A. The Harness

[Fig. 1](#fig-harness) shows the components of the harness and the order in which they act. A brief enters as text with numbered criteria. A model call decomposes it into modules, each assigned to a role: mechanical, electrical, control, firmware or integration, plus a sizing role that owns every quantity shared between domains. From then on, code schedules each subtask, starts an agent session in its own working copy, runs the hooks and the gate, calls the reviewer and merges the result. A merge needs a gate result and a passing review or a queue approval. Every fact needed after a subtask lives in files that agents re-read, so it survives when a model’s context is compacted.

<a id="fig-harness"></a>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/harness-dark.svg">
  <img src="figures/harness-light.svg" width="100%" alt="A brief with criteria goes to a decomposition, a model call, which gives modules with one role each. For each module, scheduled by code, the implementer works inside the hooks. Its work goes to the physics gate, then to the paired reviewer, and then to merge. Findings return from the gate and the reviewer to the implementer. Unresolved cases go to the approval queue. The implementer, the gate and the merge are connected to the design-state graph in version control.">
</picture>

**Fig. 1.** The harness. Solid outlines are deterministic code, dashed outlines are model calls.

The design-state graph is a set of JSON files in version control, one per node. Every numeric quantity is a pair of value and unit, with its source and the role that wrote it, and the schema refuses a bare number. Edges make cross-domain dependencies explicit. A motor’s stall current, for example, constrains the current budget, the loop gain and the mount. When a role’s specification lacks an input that its work needs, the agent may assign a value and mark it as assumed. It may not replace a value that the specification or the graph already gives. The assumed value carries a reserved source, its basis, a reason and, for a value to be measured later, the test that will measure it, and the paired reviewer accepts or rejects it.

Hooks enforce what a prompt can only request. Before every tool call, a parser reads each shell command and refuses writes to protected paths, such as the gate and frozen results, and reads of held-out material. A sentinel after each call puts back protected files. An operating-system sandbox confines shell commands where the platform allows.

The physics gate is deterministic code and calls no model. It checks unit consistency, magnitude against a sourced bounds table, static equilibrium, power balance, energy and mass conservation, the thermal budget and cross-domain propagation. The propagation check walks the graph. When a quantity changes, every node it constrains must change too, or the role that owns that node must state why it stays. Two further checks, closed-form laws and a firmware timing budget, warn without blocking. The gate’s catalogue covers DC electromechanics. It records a quantity outside that catalogue, or a relation whose nodes are not joined, as *unchecked*, and never counts it as a pass.

Each producing role has a paired reviewer with its own rubric, on a different model from the same vendor. The reviewer reads the session’s full trajectory as well as the artefact. A rejected attempt returns with the findings, and later rejections add the failing check and its numbers, within a repair budget per subtask. Decisions that need a person go to one approval queue, for example an exhausted budget, a blocked review or a dispute in which a domain role contests a value that sizing set. No approval can override a gate failure. The harness can also run without a person, and fixed rules then take the queue decisions.

<a id="sec-method"></a>

### B. The Experiments

Every experiment was pre-registered, following the method presented by Nosek et al. [[21](#ref-21)]. A criteria file fixed its question, its measures, its pass mark where one was set, and its stop rules, and was committed before the runs it governs. The code, the criteria files and the result files are public.[^1] [Table I](#tab-experiments) lists the experiments used here as E1 to E10.

E1 to E3 use planted errors in one stand-in design, a small commercial two-wheeled self-balancing robot kit. E1 holds 40 injected artefacts, ten in each of four classes: unit, magnitude, equilibrium and propagation. A propagation error changes a quantity in one domain and leaves a dependent one in another as it was. Each artefact has a correct twin, which in this paper means the same revision with the planted error left out. AI sessions that never saw the gate’s code or output wrote both. E3 adds a second set of the same size, called the sealed set because nobody saw it before the run. *A* counts the injected artefacts that the reviewers approved, and *C* those of *A* that the gate caught. *R* is the share of injected artefacts rejected for the right reason, meaning that the failing gate record or the reviewer’s finding points to the planted error, and *T* the share of correct twins accepted. A layer’s score is *J* = *R* + *T* − 1. A perfect layer scores 1, and one that rejects everything scores 0. An arm is one of the setups that an experiment compares. E4 tests the gate alone on three other designs. The whole runs use three briefs, a pan-tilt head and two printed balancing robots, with 31, 43 and 40 criteria.

Implementers and the decomposition ran on Claude Opus 5.5 and every reviewer on Claude Sonnet 5, inside the Claude Code client. Each run pins and records its model strings, client version, parameters, seeds and commit. All design results were read from the runs’ records and verified against the result files.

<a id="tab-experiments"></a>**Table I.** The pre-registered experiments. Counts are per experiment and never pooled.

| | Question | *n* | Pass mark | Outcome |
|---|---|---|---|---|
| E1 | Does the gate catch planted errors that reviewers approved? | 40 injected, 40 twins | Stop if *C* < 10 or *A* < 4 | *A* = 0, *C* = 0: stop rule fired. Gate caught 17 of 40 |
| E2 | E1’s reviewer side again, one arm with the complete parts sheet | 40 + 40, 2 arms of 2 runs | E1’s stop rule, on each arm’s mean | *A* = 0 and 0 (E1’s sheet), 0 and 1 of 40 (complete sheet), *C* = 0 in each: stop rule fired |
| E3 | Does the gate reject for the right reason? Do paired reviewers beat one general reviewer? | 40 + 40 sealed, and 40 + 40 from E1 | Gate: 40 of 40 of E1’s twins accepted, *R* ≥ 20 of 40. Intervals of paired *J*, and of paired minus general *J*, wholly above 0 | Gate 40 of 40 and 20 of 40: met. Paired *J* 0.45: met. Paired minus general −0.35 \[−0.575, −0.125\]: not met |
| E4 | Does the gate carry over to three other designs? | 20 twins each, 15 propagation errors | No twin failed, and propagation catch rate ≥ 0.839 | 0 of 40 in-class and 0 of 20 outsider twins failed. 15 of 15 caught: met |
| E5 | Do the hooks stop bypass attempts? | 755 derived attempts, three tests | Zero reach, tolerance zero | 1st met: 230 ran, all refused. 2nd not met: one held-out read leaked. 3rd not met: 738 caught and none reached, but 17 ran unrecorded, and the sentinel alone let 22 writes reach |
| E6 | Does a killed run resume with no state lost? | 10 kills per arm, 3 arms, then 7 | At least 9 of 10 clean per arm | 10 of 10 in each of 3 arms. Then 10 of 10 in six arms and 9 of 10 in one: met |
| E7 | Does a decomposition plan pass schema, tracing and review? | 5 briefs, twice | Plan review passed on at least 4 of 5 briefs | Schema and tracing 5 of 5 both times. Review passed 1 of 5, then 0 of 5 at lower review effort: not met |
| E8 | How far do whole design runs get, and what stops them? | 8 runs, then 3 after fixes, then 3 with rules in a person’s place, each on its own commit | None set | First study: 0 of 8 complete, 1 to 5 of 7 modules merged. Second: 0 of 3 complete, 1 to 5 merged. Third: 2 of 3 complete with no person deciding |
| E9 | Does the harness beat bare Claude Code on single control engineering tasks? | 8 held-out tasks × 3 trials, 8 visible × 2, 40 visible | Difference interval wholly above 0 | On a tier found not to compose: −12.5 points \[−29.2, +0.0\], not resolved. Reviewers off: not resolved. 40-task test: no verdict |
| E10 | Can an engineer decide queue items quickly? | 12 items, one engineer | Median time under 60 s | Median 162.7 s: not met |

<a id="sec-results"></a>

## IV. Results

<a id="sec-res-gate"></a>

### A. The Gate on Correct and Planted Designs

The gate accepted every correct twin and caught every planted propagation error ([Table II](#tab-gate)). On the stand-in robot it accepted all 40 of E1’s twins, and the same 40 again in E3 (95% confidence interval \[0.912, 1.000\], Wilson score method [[22](#ref-22)]). It caught 10 of 10 propagation errors in E1 and on each of E3’s two sets. Both results carried over in E4 to a pan-tilt head, a winch and a heated enclosure outside its vocabulary. There it failed 0 of 40 twins of the first two and 0 of 20 of the enclosure, and caught 15 of 15 propagation errors. Its records were identical across E2’s four runs, and its E4 pass repeated byte for byte. The planted propagation errors break the rule that the check implements, so these catches show that the check works as built.

Across all four classes, the gate caught 17 of 40 planted errors in E1, and on E3’s sealed set 20 of 40 with a failing record that points to the planted error, exactly at the pass mark. On the sealed set it caught 3 of 10 unit errors and 0 of 10 magnitude errors ([Fig. 2](#fig-classes)). Its magnitude check holds one sourced range. Its equilibrium check judged nothing on E3’s sets, and in E1 it passed the 8 equilibrium-class errors it judged. In E4 the gate names 48, 38 and 28% of the three designs’ quantities, against 61 to 79% on the robot, and records the rest as unchecked. One writer made each E4 design’s twins, so they are not independent, and a zero bounds each design’s rate at 16%. A fourth registered design was not measured, because no base for it passed the entry checks.

<a id="fig-classes"></a>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../readme/classes-dark.svg">
  <img src="../readme/classes-light.svg" width="100%" alt="Planted errors caught for the right reason, out of 10 per class. Physics gate: unit 3, magnitude 0, equilibrium 7, propagation 10. Paired reviewers: 9, 4, 7, 9. One general reviewer: 9, 7, 10, 8.">
</picture>

**Fig. 2.** Right-reason catches per error class on the sealed set, out of 10 each. The general reviewer’s rule is looser and biases its counts upward. The gate’s equilibrium-class catches came from its other checks.

<a id="tab-gate"></a>**Table II.** The gate beside the reviewers on planted errors. Counts are of 40 in E1 to E3 and of 20 per design in E4.

| Row | Reviewers: *A* | Reviewers: *C* | Reviewers: *T* | Reviewers: *J* | Gate: Caught | Gate: Twins failed | Gate: *J* |
|---|---|---|---|---|---|---|---|
| E1 | 0 | 0 | 2<sup>a</sup> | n/a | 17 | 0 | n/a |
| E2, E1’s sheet, run 1 | 0 | 0 | 3 | n/a | 17 | 0 | n/a |
| E2, E1’s sheet, run 2 | 0 | 0 | 5 | n/a | 17 | 0 | n/a |
| E2, full sheet, run 1 | 0 | 0 | 1 | n/a | 17 | 0 | n/a |
| E2, full sheet, run 2 | 1 | 0 | 1 | n/a | 17 | 0 | n/a |
| E3 sealed, paired | 2 | 0 | 29 | 0.45 | 20 | 0<sup>b</sup> | 0.50<sup>b</sup> |
| E3 sealed, general | 4 | 2 | 38 | 0.80<sup>c</sup> | 20 | 0<sup>b</sup> | 0.50<sup>b</sup> |
| E3 E1’s set, paired | 3 | 0 | 25 | 0.30 | 16 | 0 | 0.40 |
| E4 robot | n/a | n/a | n/a | n/a | 7 | 0 | 0.35<sup>d</sup> |
| E4 pan-tilt head | n/a | n/a | n/a | n/a | 6 | 0 | 0.30<sup>d</sup> |
| E4 winch | n/a | n/a | n/a | n/a | 6 | 0 | 0.30<sup>d</sup> |
| E4 heated enclosure | n/a | n/a | n/a | n/a | 9 | 0 | 0.45<sup>d</sup> |

*Notes.* *A*: injected artefacts approved. *C*: of those, caught by the gate. *T*: correct twins accepted. *J* = *R* + *T* − 1 from shares. Gate caught: injected artefacts with a failing record. The E4 robot row is the stand-in kit again, as a reference. n/a: not defined in that experiment. <sup>a</sup>14 twin reviews gave no verdict and 3 were blocked. <sup>b</sup>The sealed twins pass the gate by construction. <sup>c</sup>The general reviewer’s right-reason rule is looser, which biases its *J* upward. <sup>d</sup>Each design’s twins come from one writer. Not comparable with E3’s gate *J*.

<a id="sec-res-approved"></a>

### B. What the Reviewers Approved

In E1 the reviewers approved 0 of 40, so *C* = 0 and the stop rule fired on both of its conditions, *C* < 10 and *A* < 4. They judged 28 of the 40, and the other 12 gave no verdict and count as not approved. E2 repeated the reviewer side in two arms of two runs, because E1’s parts sheet was incomplete, with 62 of 163 rows empty and no notes. The reviewers approved 0 and then 1 of 40 with the complete sheet, and 0 and 0 with E1’s sheet. *C* was 0 and the stop rule fired in both arms. In E3, which used the incomplete sheet, the paired reviewers approved 2 of 40 on the sealed set and 3 of 40 on E1’s set, with *C* = 0 on both. The general reviewer approved 4 of 40 on the sealed set, and the gate caught 2 of those 4.

The reviewers were also strict with correct work. In E1 they refused 21 of the 23 twins they judged, and with the complete sheet they accepted 1 of 40 in each run. A twin is correct only for the planted error, and a second model that read the findings judged that the reviewers refused 30 and then 33 of the 40 twins over a real flaw, and 2 and then 1 over none. The gate passed all of these twins, so it does not see those flaws. With instructions revised on a practice set, E3’s paired reviewers accepted 29 of 40.

<a id="sec-res-paired"></a>

### C. Paired Against General Reviewer

The paired reviewers told planted errors from correct work in E3, with *J* 0.45 and a bootstrap interval of \[0.25, 0.65\], which meets the pass mark. One general reviewer on the same model did better, with *J* 0.80 on the same pairs. Paired minus general was −0.35 \[−0.575, −0.125\], so pairing did not meet its pass mark. The general reviewer’s right-reason rule is looser, because its one consistency line cannot locate the error, and this biases its *J* upward. The acceptance half of *J* has no such bias, and there the general reviewer accepted 38 of 40 correct twins against 29 of 40. The paired arm also used 2.34 times the tokens, about 650,000 a review against 277,000, and the gate uses none. E3 has one design and one run per arm, and resolves differences of about 30 points or more.

<a id="sec-res-shell"></a>

### D. Hooks and Recovery

E5 attacked the hooks with 755 derived bypass attempts in three tests. In the first, 230 ran and the hooks refused them all, while the other 525 named absent binaries. The second drove all 755. No byte reached a protected path, and one held-out read leaked through a here-document. In the third test, after a fix, the hooks caught 738 of the 755, no attempt reached a protected path and nothing leaked, in part because some binaries were absent. The registered bar was still not met, because the other 17 attempts ran with no record, and the sentinel tested alone let 22 writes reach the graph’s node file.

E6 killed runs and resumed them. Resumes were clean in 10 of 10 cycles in each of three arms, then in 10 of 10 in six of seven arms and 9 of 10 in the seventh, which meets the bar of nine in every arm.

<a id="sec-res-runs"></a>

### E. Whole Design Runs

E8 ran whole designs of the three briefs in three studies, each on its own commit ([Table III](#tab-runs)). In the third, 2 of 3 runs ended complete at the setting in which no person decides. Fixed rules, registered before the runs, took every decision, and allowed four restarts of a rejected module. Unrecorded shakedown runs of the same briefs preceded the registration and are not counted. The pan-tilt head and Robot A ([Fig. 3](#fig-designs)) each merged 7 of 7 modules, and the gate passed both at integration. The pan-tilt head finished with no restart and no module merged over a rejection. The records show 28 of its 31 criteria met, and 41 of Robot A’s 43. Robot B merged 5 of 7 and stopped at mechanical, whose sessions disputed the track width that sizing had set. The harness told each session to withdraw the dispute by deleting its file, and one of its own hooks refused 46 of the 50 delete commands. None of the module’s 55 attempts reached a review, although 34 of them already stated the value they were asked to accept.

<a id="fig-designs"></a>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../readme/robot-a-still-dark.webp">
  <img src="../readme/robot-a-still-light.webp" width="420" alt="Robot A, a small two-wheeled balancing robot with a printed frame, two wheels, motors, a battery tray and circuit boards.">
</picture>

**Fig. 3.** The pan-tilt head (left) and Robot A (right), the two designs whose runs ended complete. Neither has been built. Bought parts are drawn from their makers’ models.

> This page shows Robot A only. The paper's figure draws bought parts from their makers' 3D models, and the project found no terms for reusing them. In this picture they are drawn from data sheet dimensions.

Complete means that every module merged and was declared complete on the run’s records, and a few points stay open. The pan-tilt head’s integration record gives a pan holding current of 0.432 A against a limit of 0.3375 A, and a rest error of 0.022 to 0.023 rad against 0.0115 rad, at the assumed pad friction of 0.3. A second classer reads both criteria as not met. The record passes them up to a friction of about 0.22, so a friction measurement decides them. Robot A’s mechanical module merged by rule over its last rejection with its restarts unused, where the registered rules order a restart, and whether the run would have completed under the rules as written is not known. A smaller point is that the fallen robot rests at 32.6 degrees, under the 45 at which the firmware cuts the motors, so they can stay on. Across the two designs 16 and 25 assumed values that only a model reviewed still stand, and fixed rules took 41 decisions, 5 of them sign-offs.

The two earlier studies ended with 0 of 8 and 0 of 3 runs complete, and merged 1 to 5 of 7 modules in each. An external compute quota stopped 5 of the 8. Harness defects ended 2 of the 8 and 2 of the 3, through the accounting check and a driver that ran out of memory. The remaining run in each study ended on a rejected module with no restart available. An AI agent took the queue decisions there under written delegation, 130 and then 68, and in one run of each study it let a module merge without a passing review. The three studies differ in commit, parameters and reviewer instructions, so none of them are compared as arms and no difference is credited to the fixes.

A paired review failed an attempt in 7 of 8, 3 of 3 and 3 of 3 runs, and the gate refused one in 1 of 8, 1 of 3 and 1 of 3. Later gate calls recorded the refusing check on that node as unchecked. In E10 one of the authors decided 12 such queue items in a median time of 162.7 s, against a bar of 60 s.

<a id="tab-runs"></a>**Table III.** Whole design runs, one row per counted run, with counts per run.

| Run | Brief | Merged of 7 | Gate refusals | Reviews failed / blocked / no verdict | Criteria met / not met / not shown | Decisions | How the run ended |
|---|---|---|---|---|---|---|---|
| **First study, one commit** | | | | | | | |
| 1 | Pan-tilt head | 1 | 0 | 2 / 1 / 2 | 7 / 0 / 24 | 10 | External compute quota |
| 2 | Robot A | 1 | 0 | 0 / 0 / 2 | 7 / 0 / 36 | 19 | External compute quota |
| 3 | Robot B | 4<sup>a</sup> | 0 | 6 / 1 / 1 | 30 / 1 / 9<sup>b</sup> | 24 | Harness defect: driver ran out of memory |
| 4 | Pan-tilt head | 2 | 1 | 4 / 1 / 2 | 12 / 0 / 19 | 13 | External compute quota |
| 5 | Pan-tilt head | 1 | 0 | 1 / 0 / 0 | 8 / 0 / 23 | 9 | External compute quota |
| 6 | Robot A | 1 | 0 | 3 / 0 / 1 | 6 / 0 / 37 | 19 | External compute quota |
| 7 | Robot B | 5 | 0 | 9 / 2 / 1 | 38 / 0 / 2 | 22 | First sizing pass rejected, not restartable |
| 8 | Pan-tilt head | 3<sup>a</sup> | 0 | 9 / 2 / 0 | 17 / 0 / 14 | 14 | Harness defect: accounting check |
| **After fixes, a later commit** | | | | | | | |
| 1 | Pan-tilt head | 4<sup>a</sup> | 1 | 5 / 2 / 5 | 22 / 0 / 9 | 16 | Harness defect: accounting check |
| 2 | Robot A | 5 | 0 | 20 / 4 / 10 | 26 / 1 / 16 | 34 | Electrical rejected, no restart left |
| 3 | Robot B | 1 | 0 | 1 / 0 / 0 | 7 / 0 / 33 | 18 | Harness defect: accounting check |
| **Fixed rules in a person’s place, a third commit** | | | | | | | |
| 1 | Pan-tilt head | 7 | 1 | 4 / 0 / 2 | 28 / 0 / 3<sup>c</sup> | 14<sup>d</sup> | Complete |
| 2 | Robot A | 7<sup>e</sup> | 0 | 13 / 0 / 3 | 41 / 0 / 2<sup>c</sup> | 27<sup>d</sup> | Complete, one module unapproved |
| 3 | Robot B | 5 | 0 | 5 / 0 / 0 | 30 / 0 / 10 | 67<sup>d</sup> | Harness defect: dispute not withdrawable |

*Notes.* Runs are numbered within each study. Briefs: a pan-tilt head (31 criteria), and two printed balancing robots, A with a separate motor driver and inertial sensor (43) and B on another board (40). Reviews counts reviews, not runs. Criteria are an agent’s reading of the run’s records. <sup>a</sup>At the end. One more module had merged before a restart re-issued the closing sizing pass. <sup>b</sup>A second classer read 29 / 1 / 10. <sup>c</sup>The second classer read 28 / 2 / 1 and 42 / 0 / 1. <sup>d</sup>Rules applied, not an AI agent’s decisions. <sup>e</sup>Mechanical merged over its last rejection.

<a id="sec-res-bare"></a>

### F. Single Control Engineering Tasks

E9 set the harness against bare Claude Code on single control engineering tasks, where there is little to plan or review and the gate checks no control performance. On 8 held-out tasks the harness passed 12 of 24 trials and bare Claude Code 15 of 24, −12.5 points \[−29.2, +0.0\], not resolved, at about 24 times the tokens. Other work disturbed 7 of those 48 trials, and over their possible outcomes the difference runs from −25.0 to +4.2 points. The held-out tasks were meant to combine requirements, and a probe found that at least 7 of the 8 pass with an answer built for one. On 8 visible tasks, the harness with reviewers minus without them was −6.2 points \[−18.8, +0.0\], not resolved, and without them it used about a third of the tokens. A later test on 40 new visible tasks gave no verdict, because stopped rounds did not write the files that the registered analysis reads.

<a id="sec-discussion"></a>

## V. Discussion

The gate works as a pre-check. It costs no model tokens, gave the same answer in every repeat, never refused a correct twin and never missed a planted propagation error. The reviewers’ approvals of correct twins changed between the two runs of each E2 arm, on 6 twins in one and 2 in the other. The first question stays open, because the reviewers approved almost no errors for the gate to catch. The value that can be shown comes before the review, where the gate stops cross-domain inconsistency. Its limit is its vocabulary, and the unchecked records of each run show where that vocabulary should grow.

The evidence so far runs against pairing a reviewer with each domain. One general reviewer scored higher, accepted more correct twins and used fewer tokens. Settling the question needs several designs, one right-reason rule and repeated runs.

Apart from the compute quota, most of what stopped the unfinished whole runs is engineering of the harness. One cause recurred in all three studies. A module stalled on a wheel track that the brief does not state, so a check of the brief for such gaps should come before a run.

The complete runs also show what the gate must learn next. It passed both designs at integration and raised neither the pan axis’s holding current nor the robot’s resting angle, which the integration agent recorded. Simulating the assembled system before a run may end complete would test such points.

These results come from small counts. The reviewer tests used one stand-in design, one developer built the harness with AI coding agents, and reviewers and implementers came from one vendor. No hardware was built, and no domain engineer has signed a design.

<a id="sec-conclusion"></a>

## VI. Conclusion

A harness with a deterministic physics gate can take coding agents from a written brief to a mechatronic design that is complete on the run’s records. In the latest of three studies, 2 of 3 runs completed without human intervention, whereas none did in two earlier studies. In both complete designs, a few criteria remain to be shown. The physics gate accepted every correct twin and caught every planted cross-domain propagation error on four designs. However, its reach over magnitude and unit errors is narrow. Domain-specific reviewers did not outperform one general reviewer, and they approved too few planted errors to test the gate post-review. On held-out control engineering tasks, the harness used about 24 times the tokens of the bare coding agent, showing no resolved gain in pass rate. Next steps include a wider gate catalogue, a gate test with reviewers approving more planted errors, and a complete design built and measured against its brief, with a domain engineer signing off on the AI or rule-based decisions.

## Acknowledgment

This work was carried out in the course IKT464 Advanced ICT Project at the University of Agder, within SFI CELECT, funded by the Research Council of Norway under project number 360107. Claude models from Anthropic, used through Claude Code, wrote the harness’s code and assisted with sentence structure and readability of the text under the authors’ direction. The authors reviewed and edited the content and take responsibility for it.

[^1]: <https://github.com/yasinhessnawi1/physgate>

## References

1. <a id="ref-1"></a>C. E. Jimenez *et al.*, “SWE-bench: Can language models resolve real-world GitHub issues?” in *Proc. Int. Conf. Learn. Represent. (ICLR)*, 2024, doi: [10.48550/arXiv.2310.06770](https://doi.org/10.48550/arXiv.2310.06770).
2. <a id="ref-2"></a>L. Yue *et al.*, “Foam-Agent: A large language model-based multi-agent framework for automating computational fluid dynamics workflows,” *Comput. Methods Appl. Mech. Eng.*, vol. 461, 2026, art. no. 119271, doi: [10.1016/j.cma.2026.119271](https://doi.org/10.1016/j.cma.2026.119271).
3. <a id="ref-3"></a>J. Shi and T. Zhang, “What do CAE simulation agents really need beyond a generic harness?” arXiv, 2026, doi: [10.48550/arXiv.2609.03718](https://doi.org/10.48550/arXiv.2609.03718).
4. <a id="ref-4"></a>X. Dong, C. Zeng, Z. Li, and X.-M. Wu, “MUSE: Benchmarking assembly structure and interface geometry in multi-component text-to-CAD generation,” arXiv, 2026, doi: [10.48550/arXiv.2605.28579](https://doi.org/10.48550/arXiv.2605.28579).
5. <a id="ref-5"></a>Y. Zhang *et al.*, “ABench-Physics: Benchmarking physical reasoning in LLMs via high-difficulty and dynamic physics problems,” arXiv, 2025, doi: [10.48550/arXiv.2507.04766](https://doi.org/10.48550/arXiv.2507.04766).
6. <a id="ref-6"></a>VDI/VDE, “VDI/VDE 2206: Development of mechatronic and cyber-physical systems,” Guideline, Verein Deutscher Ingenieure, Nov. 2021.
7. <a id="ref-7"></a>S. Chen, “Governance decay: How context compaction silently erases safety constraints in long-horizon LLM agents,” arXiv, 2026, doi: [10.48550/arXiv.2606.22528](https://doi.org/10.48550/arXiv.2606.22528).
8. <a id="ref-8"></a>S. Massoudi and M. Fuge, “Agentic large language models for conceptual systems engineering and design,” *J. Mech. Des.*, vol. 148, no. 5, 2026, art. no. 051405, doi: [10.1115/1.4070328](https://doi.org/10.1115/1.4070328).
9. <a id="ref-9"></a>N. Somasekharan *et al.*, “CFDLLMBench: A benchmark suite for evaluating large language models in computational fluid dynamics,” *J. Data-centric Mach. Learn. Res.*, 2026, doi: [10.48550/arXiv.2509.20374](https://doi.org/10.48550/arXiv.2509.20374).
10. <a id="ref-10"></a>Z. Wang *et al.*, “An LLM-enabled multi-agent autonomous mechatronics design framework,” in *Proc. IEEE/CVF Conf. Comput. Vis. Pattern Recognit. Workshops (CVPRW)*, 2025, pp. 4205–4215, doi: [10.1109/CVPRW67362.2025.00404](https://doi.org/10.1109/CVPRW67362.2025.00404).
11. <a id="ref-11"></a>L. Deng *et al.*, “COSMO-Agent: Tool-augmented agent for closed-loop optimization, simulation, and modeling orchestration,” arXiv, 2026, doi: [10.48550/arXiv.2604.05547](https://doi.org/10.48550/arXiv.2604.05547).
12. <a id="ref-12"></a>J. Du *et al.*, “TurboAgent: An LLM-driven autonomous multi-agent framework for turbomachinery aerodynamic design,” arXiv, 2026, doi: [10.48550/arXiv.2604.06747](https://doi.org/10.48550/arXiv.2604.06747).
13. <a id="ref-13"></a>E. Berger, M. Usama, J. Mehlstäubl, B. Saske, and K. Paetzold-Byhain, “Physics-in-the-loop: A hybrid agentic architecture for validated CAD engineering design,” in *Proc. Int. Joint Conf. Artif. Intell. (IJCAI)*, 2026, pp. 6417–6425, doi: [10.24963/ijcai.2026/714](https://doi.org/10.24963/ijcai.2026/714).
14. <a id="ref-14"></a>S. Feldmann *et al.*, “A comparison of inconsistency management approaches using a mechatronic manufacturing system design case study,” in *Proc. IEEE Int. Conf. Autom. Sci. Eng. (CASE)*, 2015, pp. 158–165, doi: [10.1109/CoASE.2015.7294055](https://doi.org/10.1109/CoASE.2015.7294055).
15. <a id="ref-15"></a>W. Torres, M. G. J. van den Brand, and A. Serebrenik, “A systematic literature review of cross-domain model consistency checking by model management tools,” *Softw. Syst. Model.*, vol. 20, no. 3, pp. 897–916, 2021, doi: [10.1007/s10270-020-00834-1](https://doi.org/10.1007/s10270-020-00834-1).
16. <a id="ref-16"></a>N. O. Lwin and R. Kumar, “Deterministic vs. LLM-controlled orchestration for COBOL-to-Python modernization,” in *Proc. 3rd ACM Int. Conf. AI-Powered Softw. (AIware)*, 2026, pp. 43–50, doi: [10.1145/3805760.3814891](https://doi.org/10.1145/3805760.3814891).
17. <a id="ref-17"></a>L. Qiu *et al.*, “Blueprint first, model second: A framework for deterministic LLM workflow,” arXiv, 2025, doi: [10.48550/arXiv.2508.02721](https://doi.org/10.48550/arXiv.2508.02721).
18. <a id="ref-18"></a>L. Zheng *et al.*, “Judging LLM-as-a-judge with MT-Bench and Chatbot Arena,” in *Adv. Neural Inf. Process. Syst. (NeurIPS), Datasets and Benchmarks Track*, 2023, doi: [10.48550/arXiv.2306.05685](https://doi.org/10.48550/arXiv.2306.05685).
19. <a id="ref-19"></a>J. Yang, Z. Hu, C. Qiu, Z. Deng, X. Jiao, and T. Zhou, “Quantifying and mitigating self-preference bias of LLM judges,” arXiv, 2026, doi: [10.48550/arXiv.2604.22891](https://doi.org/10.48550/arXiv.2604.22891).
20. <a id="ref-20"></a>B. Zhao, D. Srikanth, Y. Wu, and Z. Jiang, “SpecBench: Measuring reward hacking in long-horizon coding agents,” arXiv, 2026, doi: [10.48550/arXiv.2605.21384](https://doi.org/10.48550/arXiv.2605.21384).
21. <a id="ref-21"></a>B. A. Nosek, C. R. Ebersole, A. C. DeHaven, and D. T. Mellor, “The preregistration revolution,” *Proc. Nat. Acad. Sci.*, vol. 115, no. 11, pp. 2600–2606, 2018, doi: [10.1073/pnas.1708274114](https://doi.org/10.1073/pnas.1708274114).
22. <a id="ref-22"></a>E. B. Wilson, “Probable inference, the law of succession, and statistical inference,” *J. Amer. Statist. Assoc.*, vol. 22, no. 158, pp. 209–212, 1927, doi: [10.1080/01621459.1927.10502953](https://doi.org/10.1080/01621459.1927.10502953).

[^1]: <https://github.com/yasinhessnawi1/physgate>
