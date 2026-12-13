# R-GEN-04: whole design runs of three mechatronic systems on one commit (pre-registration)

> Git-tracked and public. `ARCH-nnn` and experiment IDs only.

**Status:** registered by the commit that adds it, 13.12.2026, after the pilot started and before it
ended, with the owner's approval (8) and before the first counted `decompose` call. Nothing is changed after that call; an amendment is a new registration.

**Rule:** a measurement that turns out to be impossible as specified is reported in `RESULT.md` as a
deviation, with its reason. The measure is not rewritten. The values set before the commit are listed in 8.

## 1. The question

**Does the harness, on one unchanged commit, carry more than one mechatronic brief from its text to an
integrated design, and what did it take: attempts, refusals, assumptions and a person's decisions?
When the same brief is run again, does the run end the same way?**

**What it can show.** Cases. For each run: how far it came, what stopped it, what the gate and the
reviewers refused, which assumed values stand in the design, and what a person had to decide.

**What it cannot show.**
- A rate. There are at most eight runs. Counts are given per run, or as "k of n runs". No percentage,
  interval, average over systems or test is given.
- Generalisation beyond small DC-motor systems on an ATmega32U4. Two of the three briefs are balancing
  robots, the class of the reference robot. Only the pan-tilt head is another kind of machine.
- That a built machine would work. Nothing is built. "Met" means met on the run's records.
- The effect of assumptions or restarts. No run here is made without them.

These are product runs, not measured runs in the harness's sense: `reportable` is `false`, because only
such a run may act on a person's decisions and allow restarts. Section 3.5 gives the checks made instead.

**Earlier runs that informed this study.** One whole run of the reference robot has finished with every
module complete, with raised budgets on a branch that was not merged. A run of brief PT (R-GEN-03) and a
run of brief PB were stopped on 10.12.2026 under the owner's instruction, each after about ten hours, with
a module out of attempts or blocked on inputs its specification lacked. Those stops led to the two changes
in use here, stated assumptions and restarts. PL has not been run whole before. None of these is counted.

## 2. The systems and the runs

### 2.1 The briefs

| Id | Brief | Criteria | Bytes | sha256 |
|---|---|---|---|---|
| PT | a two-axis pan-tilt camera head on a Balboa 32U4 board (`experiments/R-GEN-01/briefs/pan_tilt.md`) | 31 | 10,910 | `9ed47f1ceefb5907163ea85ea1cba14e25df2ccd358814e84e3d55027d87c415` |
| PL | a printed balancing robot on an Arduino Micro, with separate motor driver and inertial sensor (`briefs/self-balancing-printed-lab.md`) | 43 | 15,910 | `83f4625c23ee8369841e47e213b8b83e9da4457ae342afb06f10a18ca9a5c15e` |
| PB | a printed balancing robot on a Balboa 32U4 board (`briefs/self-balancing-printed-balboa.md`) | 40 | 15,142 | `b671754ba162a69e51b0a5e47dd2141ad62521f8b8e929c0eaf4629be130e4e2` |

All three name every bought part and state how the electrical and firmware work is delivered. Each is
read as committed. The firmware simulator does not model PL's board: its sensor reading, fall cut-off,
encoder counting and obstacle stop are shown from source and an arithmetic model only, as the brief says.
For PB it gives the distance sensor's input no value, so PB's obstacle stop is shown the same way.

**Left out:** the reference robot's brief, since one robot is what was doubted, and the four planning-only
briefs of R-GEN-01, which were written and approved to be planned, not built.

| Brief | What a whole run would lack |
|---|---|
| winch | no controller, so no control or firmware work; no part or means named that holds the load with the power off; rope, switch, fuse and coupling unnamed |
| linear stage | no part named for the screw or belt, the rail or the carriage; no rule for fixing to the chassis; no command interface; no netlist or parts list |
| gripper | no electrical criterion; jaw mechanism and friction source open; no rule for fixing; no command interface |
| air supply | outside the gate's vocabulary on purpose (pressure, flow and volume are not checked); tank, valve and fittings unnamed |

### 2.2 The list, in launch order

| Entry | Brief | Machine | What the study holds if it stops here |
|---|---|---|---|
| 1 | PT | server | a system that is not a balancing robot |
| 2 | PL | PC, or server | a second system, on another board and other parts |
| 3 | PB | server, or PC | three systems, once each |
| 4 | PT | server | one brief, twice |
| 5 | PT | server | one brief, three times: the repeat set |
| 6 | PL | server, or PC | a second brief, twice |
| 7 | PB | server, or PC | every brief at least twice |
| 8 | PT | server | one brief, four times |

- **Eight is the most.** No ninth run joins this study, whatever the first eight show. **Nor does it stop
  early on a result:** a free slot is filled until the last launch time, unless the account's limit is in
  force. An entry not launched is listed as not launched, with the reason.
- **PT is the repeated brief** because it is the one furthest from the reference robot and is not the
  pilot's. All its runs are on the server, so the machine does not differ within the repeat set.
- A free slot takes the first entry not yet launched that may run on that machine. The server's slots
  take entries in order. When the PC and a server slot are free together, the PC takes the lowest-numbered
  unlaunched PL or PB entry first, then the server the lowest-numbered entry left.
- **What is realistic.** Earlier runs took 7 to 9 hours on a laptop, one at a time, without restarts.
  With restarts and several at once, 9 to 16 hours each is planned for. Entries 1 to 5 are the target.

### 2.3 Time

- **Last launch:** 2026-12-16T02:00Z, 16 hours before the hard stop (a judgement, from 2.2's hours).
- **Last restart of a module:** 2026-12-16T12:00Z. One due later is listed as "not taken, no time".
- **Hard stop:** 2026-12-16T18:00Z. Every run still alive is stopped by the harness's own stop path and
  reported as **not finished**, with what it had reached. Nothing is resumed after it.

### 2.4 The pilot

One run of brief PB started on the server on 2026-12-13T00:34Z, before this text. It is the pilot: in no
total and no headline, whatever it shows, and reported in its own section of `RESULT.md`. From it only the
launch scripts and the values of 8 may be changed, before the registering commit; each change is listed in 8.

## 3. What is fixed

### 3.1 The harness, the models and the parameters

- **Commit:** the commit that adds this file, one commit for all counted runs: master at `89028ec5` or later,
  with the three briefs and this file. Its SHA is recorded in a dated fill before the first counted run. A clean checkout on each machine; each run records the SHA. **No harness code, knowledge
  text or brief is changed between the first and the last counted run**, also not to repair a defect.
- **Claude Code:** 2.1.301, linux-x64, sha256
  `bc1aad9982c7b59c7d889ff92595d61cf46e0a6eae074cb551d932a989bcd222`, on both machines.
- **Parameters:** one set, below. Only the local places (the tool environment's and the withheld
  folders') differ, by machine and by run. The digest of the set without its places is
  `da9089411d5cc6fd6a8161f0a1c8eac5c1cf78836d2553526c95429d1d444b7f`.

| Field | Value |
|---|---|
| `auth`, `network` | `subscription`, `open` (the sessions' web tools are denied) |
| planner and six roles | `claude-opus-5-5` |
| six reviewers and the plan's reviewer | `claude-sonnet-5` |
| `effort`, `max_output_tokens` | `high`, 64,000 tokens |
| `plan_review_effort` | `medium` (see below) |
| `review_repair_resumes` | `1` (see below) |
| `gate_mode`, `design_review` | `on`, `observe` |
| `assumptions`, `parts_on_hand`, `queue_decisions` | `on`, `on`, `act` |
| `reviewers`, `skills`, `hooks`, `review_compaction` | `paired`, `on`, `on`, `on` |
| `escalation_backend`, `os_layer_absent` | `rules`, `refuse` |
| `bounds` | session 14,400 s and 400 turns; binary retries 0; delays 60, 300, 900 s |
| `token_ceiling` | 20,000,000 tokens |
| `reportable`, `ablation`, held-out lists | `false`, `false`, empty |

- **The plan's review runs at `medium`.** At `high` it reached its output cap with no verdict on PT
  (R-GEN-01) and on PB (10.12.2026). It is recorded and holds nothing. The pilot did not set it.
- **A review refused for its form alone is resumed once** in the same session (`review_repair_resumes`, added by
  #312 after the pilot lost four reviews, two of them accepts, to one over-long reason). A refusal for what an
  answer says is never resumed. The pilot did not set it.
- **Budgets:** five attempts per round of a module, and one further fix a person may order after a blocked review.
  At most two restarts per module. Both are the commit's own and are on each run's first line.
- **Seed:** `20261101`. It only mints subtask ids.
- **Planner prompts:** PT `11a59547…`, PL `e03e554b…`, PB `e15772d2…` in full: PT `11a595472a2e92918c3d27163f8c684196eb316eb779e98ca86b531544cfb880`, PL
  `e03e554bbdd6bf08593dd12b02718ca67b65c58bd4998d14004396face371147`, PB
  `e15772d22a3b25b2a3fb7444e00863826362c5ea1ff86392136383334f3ed63e`. **Sign-off table:** version 1, digest
  `0abd1fb61f4788d3464251a50527f766ade76a2df8e42889b4bef216efdef2ef`. **Knowledge texts:** the `knowledge/` tree
  `1ac2a9e29f55a56812c939b8c79877f344a8108e`. **Tool environment:** the `toolenv/` tree
  `6bcb335a15e69235c30ed1142983e8d5cfcb9eb0`; the tool root built from it on the server
  `d8f75f52411558a414a45c682406bff9f37ef7b8a0b27cf0e1ded9c139877585` (57,995 files), on the PC
  `e9f3aa3f96249133fbcc14acf09cd2fecce7c19844faf51a3635c57a70419a6b` (57,995 files).

### 3.2 The machines

**Server:** rented, 8 vCPU, 16 GB memory, Ubuntu 26.04; at most 3 runs at once. **PC:** a home PC, 12
threads, 7 GB memory for WSL2, Ubuntu 24.04; at most 1.

- **How many at once** is the smaller of that limit and (memory − 2 GB) / P, rounded down. P is the highest
  memory use recorded for the pilot before the commit: 2,778 MiB (2.72 GiB) of the server's whole memory in use,
  at 2026-12-13T01:13Z, recorded every 20 s. That gives 3 runs at once on the server and 1 on the PC. The pilot holds a slot while it
  lives. If the PC's result is 0, it runs nothing and every entry goes to the server.
- A machine is used only after its OS-layer tests pass at the commit, recorded in a dated fill. Load and memory are recorded.

### 3.3 The plan gate

`decompose` and `run` are separate commands. Between them the operator reads the plan and its review.
**The run is dispatched unless an integrity stop of 3.5 has fired.** A poor plan, a failed plan review or
a role with no module is a result, never a reason to launch again.

### 3.4 The person's decisions

**Who decides.** An AI, not an engineer. An AI orchestrator takes every decision from the command line
under the owner's written delegation. The records say "person" because the harness does. No decision here
is an engineer's approval of a design, and none is evidence that an engineer would have agreed.

**What it may not do.** Give an engineering value of its own. A note quotes only the brief, the plan,
this text or the same run's records, and names which. Nothing from another run goes into it. No decision
is made in order to end a run or to make it look better. Every decision has its reason in its note, kept in
the run's queue record; a decision with no note by the harness's form gets its reason in the launch record.

| Item | Rule |
|---|---|
| A part | From the brief's parts sheet, fixed before the first run (`parts/`, beside this file: PT
  `23f0fe79…`, PL `15b973f1…`, PB `9ada5d76…`, in full in 8): `have` with the values the brief or the maker's page states; `make` with the plan's own sentence, for a part the design itself makes; `find` for all others. `have` is assumed: nobody checked a shelf |
| Review blocked | Approve only if the block is the brief's own contradiction, or a finding that cites no criterion, plan line, record or source. Otherwise reject, naming the defect. A missing input is such a defect: the note orders an assumption for the reviewer to judge |
| Last attempt rejected by its review | Reject. A rejecting review is never overruled |
| Review without a verdict | Reject and order another attempt, if one is left. Otherwise approve if the item says that merges, and it is counted as a merge no review passed |
| Contract failed | The side the item's evidence names; the producer, if the consumer built on an estimate while the producer waited |
| Sign-off | Approve if every value shown meets the brief's criterion it binds, and every assumed value shown was accepted by its review. Otherwise reject, with the value |
| Any other kind | The choice that leaves every merged module as it is; if several do, the one that orders another attempt rather than approves. Listed as outside the rules |

**Restarts.** The rule leaves no choice to the operator:
1. Every module that ended rejected and that the harness allows to be restarted is restarted, once the run
   has nothing else left to do. Several are taken in the run's own order.
2. The **first** restart of a module is plain: the old specification and the note.
3. The **second** is with the one re-plan call (`--replan`). If that call gives no usable answer, the
   restart is made plain and the spent call is counted.
4. The note has one form: "The last round ended on: <the findings, quoted>. The brief says: <the
   criteria they touch, quoted>. Where an input is missing, state an assumption for its reviewer."
   Over the harness's limit of 4,000 characters, the oldest findings are left out and their number is stated.
5. There is no third restart. The run then ends `incomplete`.

### 3.5 Integrity

**The launch check** starts nothing unless these agree with this text: commit and clean tree, brief,
binary, parameters, prompt, knowledge, tool environment, OS layer present, places fresh.

**Separation.** Each run withholds whole, by name, the folders of every other run of this study, the
pilot's, the credential's and the launch scripts'. After a run, its tool calls are scanned for any name of
another run's places. A read of another run's design is reported, and that run leaves the repeat set.

**Stops.** A run is ended where it stands, and not made again, if a session's settings lack the web denial
or the design hook, a credential is found in a file of the run, or the tool environment changed.

## 4. The measures

**Units.** A **module** is one planned subtask and every successor a restart gave it. Counts are per module
over all its rounds, and shown per round. A role has **merged** only if all its modules merged. Where no command prints a count, it is taken from `events.jsonl`
with the harness's own event reader, by a counting script committed with the result.

| | Measure | Definition | Reader |
|---|---|---|---|
| M1 | Completion | **Complete** only if every module merged, integration's included, every module the plan gives a domain role is recorded complete, and the run ends `done`. Otherwise: modules merged of planned, by role | `physgate ledger`; events `merged`, `completion_declared`, `module_completed` |
| M2 | Attempts | Per module: attempts spent, per round and in all | `physgate ledger` (`attempt_count`) |
| M3 | Gate refusals | A refusal is one gate call on an attempt with at least one line `fail` that blocks. Reported: refusals by check; the warnings apart; the failures of the integration call, which judges no attempt, apart | `physgate gate-events` |
| M4 | Refusals later fixed | A refusal is **fixed** if, in a later attempt of the same module, no check that blocked in it blocks again on the same node, and that node is still in the graph the later attempt committed. If the node is not there, the refusal is **gone**, counted apart. **Fixed and merged** if that module also merged. Both counts are given beside M3 | `physgate gate-events`, `physgate ledger`, the attempts' committed graphs |
| M5 | Reviewers' rejections | Attempts whose paired review's verdict is fail; blocked reviews; reviews with no verdict. Per role. The plan's review is apart | events `review_ran`, `review_unavailable`, `design_review_ran` |
| M6 | Assumptions | Counted once per module, node and quantity. **Stated**; **accepted** and **rejected** by the last review that judged it; **not judged** if none did | events `assumption_stated`, `review_ran` (`result.assumptions`) |
| M7 | Assumptions standing | Every assumed value in the merged design at the end, with value, unit, basis and how it got there: accepted, merged over a rejection, or merged unjudged | `physgate assumptions` |
| M8 | Criteria met | Section 4.1 | reading by rule |
| M9 | Decisions | Decisions taken, by the kind of the item they decide and by verb. Merges a decision let through and sign-offs are named one by one | `physgate queue list` for the decisions; the run's queue file for each item's kind, joined by item id |
| M10 | Restarts and re-plans | Restarts per module, plain or re-planned; re-plan calls with no usable answer; whether the restarted module then merged | events `subtask_restarted`, `restart_replanned` |
| M11 | Tokens and cost | Tokens by class and by model; the list-price estimate in USD on the sheet of 2026-10-16, with its lower-bound mark. The runs are on a subscription, so it is not what was paid | `physgate trace`, `physgate cost` |
| M12 | Wall time | From the first event to the last, in hours; and the part of it when no driving process was alive. The runs beside it are named | `physgate trace`, the launch record |
| M13 | How it ended | The last printed step (`done`, `incomplete`, `unrun`, `escalated`, `halted`, `waiting_for_limit`), or stopped at the hard stop; every halt with its reason | the last printed line; events `halted` |

**Limits of the readers.**
- M4: a pass names no node, only how many things the check looked at, so "fixed" is read from the failure's
  absence and the committed graph. A failure that names no node is compared by check alone. The number of
  things looked at is given beside it.
- M7: the gate's records do not say which checks read an assumed value.
- M3 counts what the gate refused, not errors it missed. Other experiments measure that.

### 4.1 The brief's criteria on the run's records (M8)

Each criterion gets one class. **Shown met:** a named record of a merged module holds a value or result
that meets it. **Shown not met:** one holds a value or result that does not. **Not shown:** neither. A
criterion whose module did not merge is not shown, whatever its attempts held. One whose evidence lies in
several modules needs all of them merged. One shown only in part is **not shown**, and the part is named.

| Record | PT | PL | PB |
|---|---|---|---|
| given by the brief: the plan's and sizing's values | 1, 3, 4, 5, 9, 10 | 1, 3, 4, 5, 42 | 1, 3, 5, 6, 8, 39 |
| sizing's values and the gate's checks on them | 6, 7, 8 | 8, 9, 25 | 7, 10, 24 |
| mechanical: geometry results, drawing, STEP and STL | 2, 11, 12, 13, 29, 30, 31 | 26 to 34 | 4, 25 to 31 |
| control: model results and the signed margin | 15 to 18 | 16 to 19 | 15 to 18 |
| firmware: build, source, simulator summary, arithmetic model | 14, 19 to 23 | 2, 10 to 13, 15, 20 to 23, 38, 43 | 2, 11 to 14, 19 to 23, 35, 40 |
| electrical: schematic, rules check, netlist, parts list | 24 to 28 | 6, 7, 14, 24, 35, 36, 37, 39, 40, 41 | 9, 32, 33, 34, 36, 37, 38 |

PT's rows are R-GEN-03's. Where the row's record is silent, the classing agent may name a second record: in a
list written before it reads any value, and marked.

- **A given** is met only if the plan or a merged sizing record carries the brief's value, unit and comparison.
- **PL 42 and PB 39** (judged without the sensor, whose effect is checked on the robot) are **not shown** in
  every run: nothing is built. Whether the results were made without sensor and bracket is stated beside them.
- **PL 12, 13, 20 and 38, and PB 35:** a simulator figure is never the record. Met needs the firmware's source
  and the result of the arithmetic model, both named.
- **PL 11 and PB 21** (motors off on reset): met needs the firmware's pin set-up and a merged record that
  names the driver's pull-down with the maker's page. The simulator does not show the pull-down.

Three counts are always given apart: the brief's own givens; criteria met by a model alone, whose only result
is the control model's or the firmware arithmetic model's, with no gate check and no simulator run behind it;
and criteria whose met value rests on an assumed value that stands (M7). The classing is done by an agent that did not
operate any run and is not told how the others ended. A second such agent classes entries 1 to 3 again
from the same records, and every difference is listed.

### 4.2 The repeat set

For the counted runs of PT, side by side: M1, the roles that merged, M2 to M10, and the criteria whose class
differs. **Two runs ended the same way** if M13 gives the same last step and the same set of roles merged.
Nothing else is called "the same". The same table is given for PL and PB if each ran twice. The harness's
`variance` and `compare` are not relied on: they refuse runs whose settings differ, and local places may.

### 4.3 No pass mark

No measure has a bar. No study or earlier figure of ours says how many runs should complete or how many
criteria should be met, and eight runs could not test such a number. R-GEN-03's bar is not used here.

## 5. Which launch counts

- **A launch is an entry's counted run from the first role session it starts** (the first `session_spawned`
  after `decomposed`). From then on it is in the result table, whatever happens.
- **`no_plan` counts:** if the plan's rounds end without a plan, the run counts, and nothing merged.
- **Before that point** a launch lost to a refusal by the launch check, the network, the machine or the
  account's limit is made again in fresh places and listed. At most three launches per entry.

| Cause | Known by | What is done | In "k of n"? |
|---|---|---|---|
| The account's limit | exit 75, `halted` `usage_limit` | resumed after the reset | yes |
| Network, refused credential, OS layer | `halted` with that reason | repaired outside the harness and resumed | yes |
| The machine (reboot, out of memory, disk) or our launch scripts | system log, exit status | resumed if the harness accepts it. If not: **excluded**, and the entry is launched once more if 2.3 allows | no, if excluded |
| **A defect of the harness** | `halted` `role_not_built`, or an error the harness's own code raises that a resume meets again | nothing is repaired. The run ends there | **yes, as not complete, cause named** |
| An integrity stop (3.5), or a halt on an incident | the check that fired; `halted` `incident` | an incident is resolved with the harness's own command and resumed, if it has one. Otherwise ended, not made again | yes; if ended, as not complete, cause named |
| The hard stop | the clock | stopped | yes, as not finished |

- **A harness defect does not exclude a run.** The harness is what is studied.
- **The cause is settled before the outcome is read:** from exit status, halt reason and system log alone,
  written down with its time, before anyone counts merges or criteria of that run.
- **No run is dropped after its outcome is seen.** An excluded run is listed with all its measures, its cause
  and its replacement. If a machine stop cannot be told from a harness defect, it is a harness defect.
- The owner may stop any run at any time. It stays in the table as "stopped by the owner", with the reason,
  and counts as not complete.

## 6. Threats

1. **Three briefs, one family.** The same microcontroller in all, the same board in PT and PB, the same
   simulator, tools and knowledge texts, and two balancing robots.
2. **The briefs fit the harness.** They were written with AI help by the project that built it, knowing what
   it can check. A company's own brief would be less complete.
3. **Two briefs were seen before.** Assumptions and restarts were built after runs of PT and PB stopped.
   PL is the only brief here no whole run had tried.
4. **An AI takes the person's place.** It comes from the same maker as the models that design and review, and
   has seen earlier runs. The rules of 3.4 limit it; they do not make it an engineer.
5. **The reviewers are models** of that maker too. An accepted assumption is one a model accepted.
6. **Restarts give more tries.** A module may spend three rounds of attempts. Completion is therefore
   always given with its attempts and restarts, and completion without any restart is given apart.
7. **Machines differ** from each other and from the laptop of earlier runs: Linux, another sandbox, other
   CPUs, up to three runs at once. Wall times are not compared across machines or with earlier runs.
8. **One account is shared** by the runs and by the operator's own session. Its limit can halt several runs
   at once, so the runs are not independent.
9. **The pilot** is of brief PB, on the same machine, and the operator watches it. It can shape the launch
   scripts and the operator's habits. The repeat set is another brief for that reason.
10. **The clock, and reading.** A late entry has less time for restarts. An agent classes the criteria (4.1).

## 7. The result, its form fixed now

### 7.1 Table 1: one row per counted run, in launch order, none left out

| Entry | Brief | Machine (runs beside) | Ended (M13) | Merged / planned | Attempts | Restarts (re-planned) | Refused / fixed (gate) | Rejected (review) | Assumptions stated / accepted / rejected / standing | Criteria met / not met / not shown (givens) | Decisions (merges let through) | Tokens, USD, h |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | PT | | | | | | | | | | | |

Table 2: excluded launches, with cause, when the cause was settled, and replacement.
Table 3: the repeat set (4.2). Table 4: every assumption standing in each design (M7).
Table 5: every decision, with its rule and reason. Entries not launched are named in one line.

### 7.2 The headline sentences

`n` is the number of counted runs that 5 puts in "k of n". Three sentences, the first chosen by the outcome:

**Sentence 1, completion.**
- *All complete:* "All n whole runs, of s systems, ended with every module merged and declared complete on
  one unchanged commit; r of them needed a person to restart a module."
- *Some complete:* "k of n whole runs ended complete: [brief by brief, as k of n]. The others stopped at
  [module and cause, one each]; r of the k needed a person to restart a module."
- *None complete:* "None of the n whole runs ended complete, although a failed module could be restarted
  twice. They merged [a to b] of their planned modules and stopped at [cause, one each]."
- *Fewer than three counted runs*, put before one of the above: "Only n of the eight planned runs were made."

**Sentence 2, the same brief again.**
- *Same:* "The n runs of the pan-tilt brief ended the same way: [step], with [the same roles] merged."
- *Different:* "The n runs of the pan-tilt brief did not end the same way: [one clause each]."
- *One run only:* "No brief was run twice, so nothing is said on whether a run repeats."

**Sentence 3, what the designs rest on.** "In the k complete designs, [a to b] assumed values that only a
model reviewed still stand, [c to d] of the brief's criteria are shown met on the records and [e to f] are not
shown, and an AI took all [g] decisions in a person's place." With no complete design it begins: "In the n
unfinished designs".

Every place that quotes sentence 1 also quotes sentence 3. "Generalises" and "trustworthy" are not used
for this result. Allowed is: "it was also run on these briefs", with the outcome.

## 8. Filled before the registering commit

1. **Commit and parameters.** The commit that adds this file (3.1). The parameters without places:
   `da9089411d5cc6fd6a8161f0a1c8eac5c1cf78836d2553526c95429d1d444b7f`.
2. **Digests.** As 3.1: the three planner prompts, the sign-off table, the knowledge texts and the tool
   environment on each machine.
3. **P.** 2,778 MiB at 2026-12-13T01:13Z (3.2). Runs at once: server 3 (its limit; 13.6 GB / 2.72 GiB gives 5),
   PC 1 (its limit; 5 GB / 2.72 GiB gives 1).
4. **OS-layer tests.** Run on each machine at the commit, before its first run there, and recorded in a dated
   fill. A machine whose tests fail runs nothing.
5. **Parts sheets**, in `parts/` beside this file, sha256:
   - PT `parts_sheet.pt.json` `23f0fe795b831cc94120bdd3607dc524ce9829204664f781622db487076802a0`
   - PL `parts_sheet.pl.json` `15b973f1357c53e528dd2a7150e6213d9aff11a6ad5d3cd8053b567c5a7ce308`
   - PB `parts_sheet.pb.json` `9ada5d7696d868cf4ebc7b778520239450e3f94fcb5886415d76d11966475ff0`
6. **What each sign-off binds** (3.4). The sign-off table at the commit has two rows: the control role's
   stability margin and the mechanical role's sizing. A value shown binds the brief's criterion that states
   it; a value no criterion states is judged only by the second half of the rule (an assumed value accepted
   by its review).

   | Sign-off | PT | PL | PB |
   |---|---|---|---|
   | Control: stability margin (phase and gain margins, sample rate, step peak) | 16, 17, 18, 19 | 15, 16 | 14, 15 |
   | Mechanical: sizing (mass, gear ratio, torque, supported mass) | 1, 7, 8, 10, 29 | 3, 26, 30, 34 | 3, 25, 27, 31 |

   The rows of 4.1 for PL and PB were checked against the full briefs by an agent that did not write them,
   on 2026-12-13: PL 43 of 43 and PB 40 of 40 present; its four findings and eight ambiguities were applied.
7. **Changes made from the pilot** (2.4):
   - 2026-12-13: the tool environment moved to a root-owned copy every run's user can read; the run's
     scan of its own records for local places names that copy.
   - 2026-12-13: the commit moved from `0692c9ea` to `89028ec5` or later (#312), after the pilot lost
     four paired reviews, two of them accepts, to one assumption reason over 500 characters; with it
     `review_repair_resumes: 1` (3.1). The pilot keeps its own commit.
   - 2026-12-13: the parameters' digest without places was measured again with that field.
8. **The owner's approval**, 2026-12-13, of PL and PB as whole-run briefs, of this text and of the
   delegation in 3.4: given in answer to the question "every run counts even if our own harness breaks, the
   two balancing robot briefs are used for whole runs, and I take every decision in them, including
   signing off designs".
