<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/wordmark-dark.svg">
  <img src="docs/readme/wordmark-light.svg" width="420" alt="physgate">
</picture>

**A harness that takes a coding agent through a whole mechatronic design project,<br>and checks the physics with ordinary code before anything is reviewed or merged.**

[![checks](https://github.com/yasinhessnawi1/physgate/actions/workflows/check.yml/badge.svg?branch=master)](https://github.com/yasinhessnawi1/physgate/actions/workflows/check.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-00687e)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-00687e)](pyproject.toml)

[How it works](#how-it-works) · [Robot A in 3D](#robot-a-in-3d) · [Results](#results-so-far) · [Paper and report](#paper-and-report) · [Getting started](#getting-started) · [Licence](#licence)

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/readme/robot-a-still-dark.webp">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/readme/robot-a-still-light.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/robot-a-dark.webp">
  <img src="docs/readme/robot-a-light.webp" width="600" alt="Robot A, a small two-wheeled balancing robot. It turns once, then assembles itself from printed parts, motors, battery, boards and cables.">
</picture>

<sub>Robot A, a balancing robot that agents designed under physgate from a written brief. It has not been built in hardware.<br>The printed parts are the run's own. Bought parts are drawn from their data sheet dimensions, and the assembly order was added after the run.</sub>

</div>

## What it does

physgate splits a written brief into modules, runs one agent session per task, and checks the work with a deterministic physics gate before an AI reviewer on a different model sees it. Ordinary code decides what runs next and what is merged.

It targets small DC electromechanical systems, such as a pan-tilt camera head or a two-wheeled balancing robot. This repository holds the harness, its tests, the design briefs, the operator interface, and the registered experiments with their criteria, results and evidence.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/tiles-dark.svg">
  <img src="docs/readme/tiles-light.svg" width="100%" alt="Results at a glance. 40 of 40 correct revisions of one robot accepted by the gate. 20 of 40 planted errors caught by the gate on an unseen set. 0 of 755 bypass attempts reached a protected path in the latest test. 2 of 3 whole designs finished in the third study, after 0 of 8 and 0 of 3. 9 of 10 or better clean resumes after a kill, in every arm. 24 times the tokens of bare Claude Code on single tasks, with no resolved gain.">
</picture>

It was built in the course IKT464 Advanced ICT Project at the University of Agder, within SFI CELECT, and it continues as research.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/loop-dark.svg">
  <img src="docs/readme/loop-light.svg" width="100%" alt="The control loop. Brief, plan, implement, physics gate, review and merge, then integration. The gate and the reviewer send findings back to the implementer. Work that runs out of attempts goes to an approval queue. The gate reads the design state.">
</picture>

<sub>Dashed boxes run a language model. Every other box is ordinary code, apart from the approval queue, where a person or fixed rules decide, and integration, where a role session also takes part.</sub>

1. **Decomposition.** One model call turns the brief into modules, each assigned to a role. From then on, code schedules the work.
2. **Implementation.** Each task runs in a fresh Claude Code session in its own git worktree. Hooks refuse forbidden actions before they run, such as writing to the gate, to frozen results or to another role's data.
3. **Gate.** The physics gate checks the numbers the session wrote. Work it refuses goes back with the findings and never reaches a reviewer.
4. **Review.** A reviewer paired to the role reads the session's full record on a different model from the implementer, against that role's rubric.
5. **Merge or repair.** Accepted work is merged by code. Rejected work gets a limited number of repair attempts, then goes to one approval queue where a person decides. The harness can also run without a person, and fixed rules then take those decisions.
6. **Integration.** When all modules are in, the gate checks the whole design and the integration role declares whether the brief is met.

### The design-state graph

Every quantity in the design is stored with a value, a unit, a source and the role that wrote it, in JSON files under version control. Edges say which quantities constrain others, so the gate can follow a change across domains.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/graph-dark.svg">
  <img src="docs/readme/graph-light.svg" width="100%" alt="A motor is swapped and its stall current changes. The gate follows the edges to the current budget, the loop gain and the mount inertia, and refuses the change until each has been updated or its owner has said why it does not change.">
</picture>

### What the gate checks

The gate is ordinary code and calls no model.

| Check | On failure |
| --- | --- |
| 1 Unit consistency | Blocks |
| 2 Magnitude against a sourced bounds table | Blocks |
| 3 Static equilibrium and load path | Blocks |
| 4 Power balance | Blocks |
| 5 Energy and mass conservation | Blocks |
| 6 Thermal budget | Warns on a module, blocks at integration |
| 7 Propagation of changes across domains | Blocks |
| 8 Closed-form textbook laws | Warns while a law is on probation |
| 9 Firmware timing budget | Warns |

A quantity the gate has no name for, or a relation it cannot join, is recorded as unchecked and never counted as a pass.

### Roles

| Role | What it owns |
| --- | --- |
| Sizing | Every quantity shared between domains, such as motor choice and current budget |
| Mechanical | Geometry, mounting and printed parts |
| Electrical | Components, wiring and the power budget |
| Control | Plant model, controller and stability margins |
| Firmware | Drivers, the real-time loop and its timing |
| Integration | Interfaces between modules, end-to-end behaviour and the completion declaration |

### Switches

The gate, the reviewers, the hooks and the skill files can each be switched off, so an experiment can measure what each one adds. The switches are listed in [`src/physgate/flags.py`](src/physgate/flags.py), and every run records its settings.

The full design, one numbered decision at a time, is in the [architecture specification](.docs/02-architecture-specification.md).

## Robot A in 3D

Robot A is one of the two designs that finished in [the third study](experiments/R-GEN-07). It has five kinds of printed part. Select one to turn it around in GitHub's 3D viewer.

<p align="center">
<a href="docs/robot-a/frame.stl"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/part-frame-dark.png"><img src="docs/readme/part-frame-light.png" width="150" alt="Frame, a printed part of Robot A"></picture></a>
<a href="docs/robot-a/battery_tray.stl"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/part-battery-tray-dark.png"><img src="docs/readme/part-battery-tray-light.png" width="150" alt="Battery tray, a printed part of Robot A"></picture></a>
<a href="docs/robot-a/motor_mount.stl"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/part-motor-mount-dark.png"><img src="docs/readme/part-motor-mount-light.png" width="150" alt="Motor mount, a printed part of Robot A"></picture></a>
<a href="docs/robot-a/sensor_bracket.stl"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/part-sensor-bracket-dark.png"><img src="docs/readme/part-sensor-bracket-light.png" width="150" alt="Sensor bracket, a printed part of Robot A"></picture></a>
<a href="docs/robot-a/wheel.stl"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/part-wheel-dark.png"><img src="docs/readme/part-wheel-light.png" width="150" alt="Wheel, a printed part of Robot A"></picture></a>
</p>

The operator interface has its own 3D side. It shows a finished run's parts, its drawings and schematics, and a build guide that plays the assembly one step at a time. See [Open the operator interface](#open-the-operator-interface).

> [!WARNING]
> Nobody has printed or built this robot, and no engineer has signed it off. Its mechanical module was merged by a fixed rule over a rejecting review. The open points are in [the study's result](experiments/R-GEN-07/RESULT.md).

## Results so far

Each experiment fixed its question and measures before it ran, with a pass mark where one was set. Results that missed their mark are reported with the rest.

### How far whole designs get

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/runs-dark.svg">
  <img src="docs/readme/runs-light.svg" width="100%" alt="Fourteen whole design runs in three studies, each shown out of seven modules. First study: 1, 1, 4, 2, 1, 1, 5 and 3 modules merged, none complete. Second study: 4, 5 and 1, none complete. Third study: the pan-tilt head and Robot A complete with 7 of 7, Robot B 5 of 7.">
</picture>

<sub>Counts are modules merged at the end of each run. The studies differ in commit, settings and reviewer instructions, so they are not arms of one experiment. In the third study, one module of Robot A merged by rule over a rejecting review.</sub>

### What the gate and the reviewers catch

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/classes-dark.svg">
  <img src="docs/readme/classes-light.svg" width="100%" alt="Planted errors caught for the right reason, out of 10 per class. Physics gate: unit 3, magnitude 0, equilibrium 7, propagation 10. Paired reviewers: 9, 4, 7, 9. One general reviewer: 9, 7, 10, 8.">
</picture>

<sub>From [R-PG-02](experiments/R-PG-02), on the unseen set. The general reviewer was scored with a looser rule, which raises its counts. The gate caught the equilibrium errors through its other checks.</sub>

### In words

- **Gate:** it accepted all 40 correct twins of one robot design (the same revisions without the planted error) and caught every planted cross-domain error, and did the same on three other designs. On an unseen set with four kinds of error it caught 20 of 40, and its reach over unit and magnitude errors is narrow.
- **Reviewers:** one general reviewer scored higher than the paired specialists, 0.80 against 0.45 where 1 is perfect. The reviewers approved so few planted errors that the gate had little left to catch after them.
- **Hooks:** in the latest test of 755 bypass attempts, none reached a protected path through the full set of hooks. The registered bar was still missed.
- **Resuming:** killed runs resumed cleanly in at least 9 of 10 cycles in every arm.
- **Whole designs:** 2 of 3 runs finished complete in the third study. None of the 8 and 3 runs in the two earlier studies did.
- **Single control tasks:** the harness showed no resolved gain over bare Claude Code and used about 24 times the tokens.

## Paper and report

### ICMRE 2027 paper

The full text is in [`docs/paper`](docs/paper/README.md).

*Gates, Reviewers and Whole Runs: Coding Agents for Mechatronic Design Projects*, by Yasin Hessnawi, Ole Tobias Næss, Linga Reddy Cenkeramaddi and Daniel Hagen. The paper was submitted to the 13th International Conference on Mechatronics and Robotics Engineering (ICMRE 2027) on 23 December 2026 and has not been peer reviewed yet.

The paper numbers its experiments E1 to E10. Each one maps to these folders:

| Paper | Question | Experiment folders |
| --- | --- | --- |
| E1 | Does the gate catch planted errors that reviewers approved? | [`R-PG-01`](experiments/R-PG-01) |
| E2 | E1's reviewer side again, one arm with the complete parts sheet | [`R-PG-01b`](experiments/R-PG-01b) |
| E3 | Does the gate reject for the right reason? Do paired reviewers beat one general reviewer? | [`R-PG-02`](experiments/R-PG-02) |
| E4 | Does the gate carry over to three other designs? | [`R-PG-05`](experiments/R-PG-05) |
| E5 | Do the hooks stop bypass attempts? | First test [`R-HK-01`](experiments/R-HK-01), second [`R-HK-02`](experiments/R-HK-02), third [`R-HK-03`](experiments/R-HK-03) |
| E6 | Does a killed run resume with no state lost? | Three arms [`R-OR-01`](experiments/R-OR-01), then seven arms [`R-OR-04`](experiments/R-OR-04) |
| E7 | Does a decomposition plan pass schema, tracing and review? | First time [`R-GEN-01`](experiments/R-GEN-01), second [`R-GEN-02`](experiments/R-GEN-02) |
| E8 | How far do whole design runs get, and what stops them? | First study [`R-GEN-04`](experiments/R-GEN-04), second [`R-GEN-06`](experiments/R-GEN-06), third [`R-GEN-07`](experiments/R-GEN-07) |
| E9 | Does the harness beat bare Claude Code on single control engineering tasks? | Held-out tasks [`R-ROLE-01`](experiments/R-ROLE-01), probe of those tasks [`R-EV-01`](experiments/R-EV-01), reviewers off [`R-ABL-01`](experiments/R-ABL-01), 40-task test [`R-ROLE-02`](experiments/R-ROLE-02) |
| E10 | Can an engineer decide queue items quickly? | [`R-SO-01`](experiments/R-SO-01) |

In every folder, `CRITERIA.md` holds what was fixed before the run and `RESULT.md` holds what came out.

### IKT464 project report

The full text is in [`docs/report`](docs/report/README.md). It uses the folder names directly, so R-PG-02 in the report is `experiments/R-PG-02`.

| Report chapter | Where to look |
| --- | --- |
| 1 Introduction, 2 Literature Review | No code. The design follows from the four failures that chapter 2 sets out. |
| 3 Contribution and Risk | Each experiment's `CRITERIA.md` holds the criteria it was registered with, written before it ran. |
| 4 Method | `experiments/<id>/CRITERIA.md` and the launch and scoring scripts next to it. Scenario tiers are in `src/physgate/evaluation/tiers`. |
| 5 Architecture | `src/physgate`, one package per part (see Repository layout, further down). |
| 6 Results | `experiments/<id>/RESULT.md` and the evidence beside it. Every number in a results table comes from one of these folders. |
| 7 Discussion, 8 Conclusion | The same `RESULT.md` files. Nothing new is measured in these chapters. |

The third study of whole design runs, `R-GEN-07`, finished after the report was written. It is in the paper and not in the report.

<details>
<summary><b>Experiments outside the paper</b></summary>
<br>

| Folder | What it is |
| --- | --- |
| [`R-LAW-01`](experiments/R-LAW-01) | Estimates what share of real design flaws a library of textbook laws could catch beyond the gate |
| [`R-OP-01`](experiments/R-OP-01), [`R-OP-02`](experiments/R-OP-02) | Test whether a ready-made memory package can replace the harness's own design store |
| [`R-TM-01`](experiments/R-TM-01), [`R-LAYA-01`](experiments/R-LAYA-01) | Test two learned models for deciding when to ask a person. Neither was adopted |
| [`R-GEN-03`](experiments/R-GEN-03) | One whole run of the pan-tilt head, registered and stopped before its end |
| [`R-OR-03`](experiments/R-OR-03) | A resume test that R-OR-04 superseded before it ran |
| [`R-PG-03`](experiments/R-PG-03) | A test of retuned reviewers, registered and not run |

</details>

## Getting started

You need Python 3.12 and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/yasinhessnawi1/physgate.git
cd physgate
uv sync
uv run physgate --help
```

### Run the checks

```sh
scripts/check.sh
```

This runs the tests, the type checker, the linter and the interface's own checks, and stops at the first failure. Name a gate to run only that one, for example `scripts/check.sh lint`. The interface checks also need Node 22 and pnpm.

### Start a design run

A design run calls a hosted model and costs tokens. It needs Claude Code and either a Claude subscription token or an API key. [`.env.example`](.env.example) lists the variable names, and [`src/physgate/orchestrator/examples`](src/physgate/orchestrator/examples) has a parameters file for each.

```sh
uv run physgate decompose briefs/balboa-32u4.md --seed 1 --run-id my-run \
  --params <params.json> --target <repository> --run-dir <run folder> \
  --install <hooks folder> --review-root <review folder>

uv run physgate run --run-dir <run folder> --target <repository> \
  --install <hooks folder> --review-root <review folder>
```

`physgate resume` takes up a run that stopped, and `physgate queue list` shows the decisions waiting for a person.

When `run` or `resume` ends with the whole design merged and passed, a process of its own writes the run's build guide. It changes nothing of the run.

- **What it costs.** It uses the same AI account as the run. One real guide took 4 calls and 2.98 USD. No further call is made once its calls have used 1,000,000 tokens; `--build-guide-tokens N` sets another number, which the run keeps for later commands.
- **How to switch it off.** Give `--no-build-guide` to `run` or `resume`. The run keeps that choice for later commands.
- **When none is made.** `physgate autopilot` makes one only with `--build-guide`, and without it the run keeps a no for later commands. A run whose record says it is reportable, an ablation, held to held-out material or run without a blocking gate gets none. An experiment that is started with plain `run` or `resume` commands looks like any other run, so give it `--no-build-guide`.
- **What waits meanwhile.** The writer takes some minutes, an hour at most. Until it ends, these are refused for that run: `resume`, `autopilot`, a restart or a re-plan of a module, making its drawings, schematic pictures, firmware images or 3D models, and listing drawings to release or failing parts list lines in its queue. Ask again when it has ended.
- **Where it works.** In a folder of its own in `physgate-guides`, beside the folder the runs are in, with its log next to it. To stop it, end the process whose id the command printed.

### Make a build guide by hand

One guide is tried by itself for each run, once. To write one yourself, or to try again:

```sh
uv run physgate build-guide write --run-dir <run folder> --work-dir <new folder> \
  --tokens 1000000 --seed 1
```

The work folder must be new, on the same disk as the run, and outside the folder the runs are in. `--fit-report` and `--simulation-report` add what those separate checks found.

### Open the operator interface

```sh
(cd ui && pnpm install)
scripts/build-ui.sh
uv run physgate ui --root <folder with runs>
```

The interface runs on your own machine only and shows the runs under the folder you name. The Mac app is described in [`desktop/README.md`](desktop/README.md).

<details>
<summary><b>Repository layout</b></summary>
<br>

| Part | Where |
| --- | --- |
| Orchestrator, task ledger, repair budget, approval queue | [`src/physgate/orchestrator`](src/physgate/orchestrator) |
| Design-state graph and interface contracts | [`src/physgate/state`](src/physgate/state), [`src/physgate/contracts`](src/physgate/contracts) |
| Hooks and mandatory reading | [`src/physgate/hooks`](src/physgate/hooks) |
| Operating-system sandbox for shell commands | [`src/physgate/oslayer`](src/physgate/oslayer) |
| Physics gate and its checks | [`src/physgate/gate`](src/physgate/gate) |
| Paired reviewers | [`src/physgate/reviewers`](src/physgate/reviewers) |
| Roles | [`src/physgate/roles`](src/physgate/roles) |
| Parts lists, drawings, schematics and build guides | [`src/physgate/build`](src/physgate/build) |
| Simulation records and what-if reruns | [`src/physgate/series`](src/physgate/series), [`src/physgate/whatif`](src/physgate/whatif) |
| Evaluation, baselines and scenario tiers | [`src/physgate/evaluation`](src/physgate/evaluation) |
| Standards, skill files, bounds, laws and rubrics | [`knowledge/`](knowledge) |
| Design briefs | [`briefs/`](briefs) |
| Planted-error sets for the gate tests | [`corpora/injected-errors`](corpora/injected-errors) |
| Experiments | [`experiments/`](experiments) |
| Tool environment for the agent sessions | [`toolenv/`](toolenv) |
| Operator interface and Mac app | [`ui/`](ui), [`desktop/`](desktop) |
| Tests and check scripts | [`tests/`](tests), [`scripts/`](scripts) |

The gate, hooks, orchestrator, state and evaluation packages have a README of their own.

</details>

## Rerunning an experiment

Read the experiment's `CRITERIA.md` first, then its launch script. Results depend on the model version and client that each run recorded, so a rerun on another version is a new measurement and does not reproduce the old one.

The files under `experiments/` are frozen as they were when they produced their numbers. The linter, formatter and type checker skip them on purpose.

## Limits

- The counts are small, and most reviewer tests use one design.
- Reviewers and implementers come from one model vendor.
- No design has been built in hardware, and no domain engineer has signed one off.
- The gate's vocabulary covers DC electromechanics. It does not judge control performance.
- AI coding agents wrote the harness's code under the author's direction.

## Licence

physgate is released under the [MIT licence](LICENSE), copyright 2026 Yasin Hessnawi. You may use, change and share it, also commercially, as long as you keep the copyright notice and licence text.

The licence covers the project's own work. The parts below are not under it and keep their own terms:

| Part | Where | Licence |
| --- | --- | --- |
| The ICMRE 2027 paper: text, tables and figures | [`docs/paper`](docs/paper/README.md) | All rights stay with its four authors. Ask them before you reuse it |
| KiCanvas and the works inside it | [`ui/src/vendor/kicanvas`](ui/src/vendor/kicanvas) | MIT, with [its own notices](ui/src/vendor/kicanvas/LICENSE.md) |
| Lucide icons | [`ui/src/design/icons`](ui/src/design/icons), [`desktop/status/icons`](desktop/status/icons) | [ISC, with parts under MIT](ui/src/design/icons/LICENSE.txt) |
| Instrument Sans and JetBrains Mono fonts | [`desktop/status/fonts`](desktop/status/fonts), and bundled in the built interface | [SIL Open Font License 1.1](ui/src/design/licences) |
| IBM Plex fonts | [`desktop/intro/public/fonts`](desktop/intro/public/fonts) | [SIL Open Font License 1.1](desktop/intro/public/fonts/OFL.txt) |
| three.js, Online 3D Viewer, fflate, regexp-to-ast, Chevrotain | Bundled in the built interface | [MIT, and Apache 2.0 for Chevrotain](ui/src/models3d/licences) |
| Bypass attempts derived from the GTFOBins catalogue | [`experiments/R-HK-01/attempts.jsonl`](experiments/R-HK-01/attempts.jsonl) | GPL-3.0, as [GTFOBins](https://github.com/GTFOBins/GTFOBins.github.io) |

Quotations and figures from standards, data sheets and product pages, in `knowledge/`, `briefs/`, `corpora/` and `experiments/`, belong to their publishers and are cited where they appear. Packages installed from the lock files have their own licences.
