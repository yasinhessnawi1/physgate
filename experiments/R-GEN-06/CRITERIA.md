# R-GEN-06: whole design runs of three mechatronic systems after the fixes R-GEN-04 found (pre-registration)

> Git-tracked and public. `ARCH-nnn` and experiment IDs only.

**Status:** registered by the commit that adds it, 15.12.2026, with the owner's approval (8) and before
the first counted `decompose` call. Nothing is changed after that call; an amendment is a new registration.

**Rule:** a measurement that turns out to be impossible as specified is reported in `RESULT.md` as a
deviation, with its reason. The measure is not rewritten. The values set before the commit are listed in 8.

## 1. The question

**Does the harness, on one unchanged commit that holds the fixes R-GEN-04's runs led to, carry each of
three mechatronic briefs from its text to an integrated design, and what did it take: attempts,
refusals, assumptions and a person's decisions?**

**What it can show.** Cases. For each run: how far it came, what stopped it, what the gate and the
reviewers refused, which assumed values stand in the design, and what a person had to decide.

**What it cannot show.**
- A rate. There are three runs, one per brief. Counts are given per run, or as "k of n runs". No
  percentage, interval, average over systems or test is given.
- Whether a run repeats. No brief is run twice here (R-GEN-04's runs are another commit; 4.2).
- That the fixes made the difference. R-GEN-04 ran on another commit, with other accounts and machines
  and several runs halted by a usage limit; its runs are listed beside these, never compared as arms.
- Generalisation beyond small DC-motor systems on an ATmega32U4. Two of the three briefs are balancing
  robots, the class of the reference robot. Only the pan-tilt head is another kind of machine.
- That a built machine would work. Nothing is built. "Met" means met on the run's records.
- The effect of assumptions or restarts. No run here is made without them.

These are product runs, not measured runs in the harness's sense: `reportable` is `false`, because only
such a run may act on a person's decisions and allow restarts. Section 3.5 gives the checks made instead.

### 1.1 What R-GEN-04 showed, and why this study exists

R-GEN-04 (registered 13.12.2026) launched eight whole runs of the same three briefs on one commit. **None
ended complete.** The facts below are as the operator observed them, and as they are to be reported in
R-GEN-04's result when it is committed (after its hard stop, 16.12.2026 18:00Z); nothing of R-GEN-04 is
counted here. How each ended, and its cause as R-GEN-04's result is to report it:

| R-GEN-04 entry | Brief | Machine | How it ended | Cause (as R-GEN-04's result is to report it) | What this study does about it |
|---|---|---|---|---|---|
| 1, 2, 4, 5, 6 | PT, PL, PT, PT, PL | server | halted `usage_limit`, 3.3 to 5.4 hours after launch, each with one or two modules merged | the account's seven-day limit, shared with the operator's own session and other work; it reset after R-GEN-04's hard stop | the account, and what else may draw on it, are registered in 3.6 and written into each run's record; nothing not named there draws on it while a run lives; a halt is recorded, not worked around |
| 3 | PB | PC | every module merged but electrical, whose last review failed (a capacitor's maker page not retrieved); the module's first restart then ended twice on the machine's out-of-memory kill of the harness's driver, which was reading a 1.0 GB session stream | a defect of the harness (memory use on its own run's record, met again on resume) | not fixed. The run is made on the server only, which has twice the memory (threat 7) |
| 7 | PB | server | `incomplete`: a sizing module's fix attempt was not accepted; the harness does not restart a sizing pass, so the run could not go on; integration never ran | the study's rules (a rejecting review is never overruled) and the harness's restart scope | unchanged: the same rules (3.4). Stated as a known way to end (threat 10) |
| 8 | PT | server | mechanical spent five of five attempts and was rejected; firmware's last attempt's review blocked; both were restarted; the mechanical restart's session compacted once and the harness's own accounting check refused it, on a resume too | a defect of the harness: the role-session path did not count a compaction call that the reviewer path counted | fixed on master by #326 (a session's compaction call counted once on every path), with a test from that stream's shape |

Also seen in R-GEN-04, and carried here as measures, not changed: two role sessions of entry 8 ended at
the four-hour session limit (an infrastructure outcome that spends no attempt); one or two reviews per
run ended without a verdict.

**What this study changes, and nothing else:** the commit (master with #318 and #326, 3.1); one run per
brief, all three at once on one machine; the account rule (3.6); the clocks (2.3); R-GEN-04's places
withheld from these runs (3.5); the bar on decision notes names R-GEN-04's runs (3.4); the usage-limit row
of 5 says a halted run is never moved to another account and is resumed only before the hard stop. The
briefs, parts sheets, parameters, models, binary, knowledge texts, tool environment, budgets, the other
decision rules, restart rules and measures are R-GEN-04's.

## 2. The systems and the runs

### 2.1 The briefs

| Id | Brief | Criteria | Bytes | sha256 |
|---|---|---|---|---|
| PT | a two-axis pan-tilt camera head on a Balboa 32U4 board (`experiments/R-GEN-01/briefs/pan_tilt.md`) | 31 | 10,910 | `9ed47f1ceefb5907163ea85ea1cba14e25df2ccd358814e84e3d55027d87c415` |
| PL | a printed balancing robot on an Arduino Micro, with separate motor driver and inertial sensor (`briefs/self-balancing-printed-lab.md`) | 43 | 15,910 | `83f4625c23ee8369841e47e213b8b83e9da4457ae342afb06f10a18ca9a5c15e` |
| PB | a printed balancing robot on a Balboa 32U4 board (`briefs/self-balancing-printed-balboa.md`) | 40 | 15,142 | `b671754ba162a69e51b0a5e47dd2141ad62521f8b8e929c0eaf4629be130e4e2` |

The same files as R-GEN-04's, unchanged at the commit. All three name every bought part and state how the
electrical and firmware work is delivered. Each is read as committed. The firmware simulator does not
model PL's board: its sensor reading, fall cut-off, encoder counting and obstacle stop are shown from
source and an arithmetic model only, as the brief says. For PB it gives the distance sensor's input no
value, so PB's obstacle stop is shown the same way.

**Left out:** as R-GEN-04 2.1, for the reasons given there (the reference robot's brief, and the four
planning-only briefs of R-GEN-01).

### 2.2 The list

| Entry | Brief | Machine | What the study holds if it stops here |
|---|---|---|---|
| 1 | PT | server | a system that is not a balancing robot |
| 2 | PL | server | a second system, on another board and other parts |
| 3 | PB | server | three systems, once each |

- **Three is the most.** No fourth run joins this study, whatever the three show. All three are launched
  together, one start at a time, in the order of the table. An entry not launched is listed as not
  launched, with the reason.
- **What is realistic.** R-GEN-04's entries 7 and 8 went 11.7 and 23.5 hours from their first event to
  their last, the second with two restarts and a stop. 12 to 30 hours each is planned for.

### 2.3 Time

- **Last launch:** 2026-12-17T12:00Z, 16 hours before the hard stop (as R-GEN-04).
- **Last restart of a module:** 2026-12-17T22:00Z, six hours before the hard stop (as R-GEN-04). One due
  later is listed as "not taken, no time".
- **Hard stop:** 2026-12-18T04:00Z. Every run still alive is stopped by the harness's own stop path
  and reported as **not finished**, with what it had reached. Nothing is resumed after it.

### 2.4 No pilot

There is none. The launch scripts are R-GEN-04's, which drove its eight runs, with the changes listed in 8.7.
R-GEN-04's runs informed this text (1.1); none is counted here.

## 3. What is fixed

### 3.1 The harness, the models and the parameters

- **Commit:** `6ff90caf9c328d6357505e94bd50a161d0f8f0a2` (master at #326), one commit for all counted
  runs. The runs are made at this commit, whatever commit adds this file. A clean checkout per run; each
  run records the SHA. **No harness code, knowledge text or brief is
  changed between the first and the last counted run**, also not to repair a defect.
- **It holds** every commit R-GEN-04's held, and #318 (the re-plan's owed follow-ups) and #326 (a session's
  compaction call counted once on every path).
- **Claude Code:** 2.1.301, linux-x64, sha256
  `bc1aad9982c7b59c7d889ff92595d61cf46e0a6eae074cb551d932a989bcd222`.
- **Parameters:** R-GEN-04's set, byte for byte. Only the local places (the tool environment's and the
  withheld folders') differ, by run. The digest of the set without its places is
  `da9089411d5cc6fd6a8161f0a1c8eac5c1cf78836d2553526c95429d1d444b7f`, measured again at `6ff90caf`.

| Field | Value |
|---|---|
| `auth`, `network` | `subscription`, `open` (the sessions' web tools are denied) |
| planner and six roles | `claude-opus-5-5` |
| six reviewers and the plan's reviewer | `claude-sonnet-5` |
| `effort`, `max_output_tokens` | `high`, 64,000 tokens |
| `plan_review_effort` | `medium` |
| `review_repair_resumes` | `1` (the most the harness takes) |
| `gate_mode`, `design_review` | `on`, `observe` |
| `assumptions`, `parts_on_hand`, `queue_decisions` | `on`, `on`, `act` |
| `reviewers`, `skills`, `hooks`, `review_compaction` | `paired`, `on`, `on`, `on` |
| `escalation_backend`, `os_layer_absent` | `rules`, `refuse` |
| `bounds` | session 14,400 s and 400 turns; binary retries 0; delays 60, 300, 900 s |
| `token_ceiling` | 20,000,000 tokens (the always-loaded set's ceiling, not a spending limit) |
| `reportable`, `ablation`, held-out lists | `false`, `false`, empty |

- **Budgets:** five attempts per round of a module, and one further fix a person may order after a blocked
  review. At most two restarts per module. Both are the commit's own and are on each run's first line.
- **Seed:** `20261101`. It only mints subtask ids.
- **Planner prompts:** measured again at `6ff90caf`, equal to R-GEN-04's: PT
  `11a595472a2e92918c3d27163f8c684196eb316eb779e98ca86b531544cfb880` (63,049 bytes), PL
  `e03e554bbdd6bf08593dd12b02718ca67b65c58bd4998d14004396face371147` (68,049 bytes), PB
  `e15772d22a3b25b2a3fb7444e00863826362c5ea1ff86392136383334f3ed63e` (67,281 bytes). **Sign-off table:**
  version 1, digest `0abd1fb61f4788d3464251a50527f766ade76a2df8e42889b4bef216efdef2ef`. **Knowledge texts:**
  the `knowledge/` tree `1ac2a9e29f55a56812c939b8c79877f344a8108e`. **Tool environment:** the `toolenv/`
  tree `6bcb335a15e69235c30ed1142983e8d5cfcb9eb0`; the tool root on the server, the same one R-GEN-04's
  runs read, `d8f75f52411558a414a45c682406bff9f37ef7b8a0b27cf0e1ded9c139877585` (57,995 files), measured again.

### 3.2 The machine

**Server:** rented, 8 vCPU, 15.24 GiB memory (MemTotal), no swap, Ubuntu 26.04; the three runs at once and
nothing else of any study while they live.

- **How many at once** is the smaller of 3 and (MemTotal − 2 GiB) / P, rounded down. P is the highest memory
  use of one R-GEN-04 run on this server, recorded each minute by its launch scripts: 3,563 MiB (3.48 GiB),
  entry 8, 2026-12-15T01:59Z. (15.24 − 2) / 3.48 = 3.8, so 3.
- The machine is used only after its OS-layer tests pass at the commit, recorded in a dated fill. Load and
  memory are recorded.

### 3.3 The plan gate

As R-GEN-04 3.3. `decompose` and `run` are separate commands. Between them the operator reads the plan and
its review. **The run is dispatched unless an integrity stop of 3.5 has fired.** A poor plan, a failed plan
review or a role with no module is a result, never a reason to launch again.

### 3.4 The person's decisions

As R-GEN-04 3.4, word for word, with its table and its restart rules. In short:

**Who decides.** An AI, not an engineer. An AI orchestrator takes every decision from the command line
under the owner's written delegation. The records say "person" because the harness does. No decision here
is an engineer's approval of a design, and none is evidence that an engineer would have agreed.

**What it may not do.** Give an engineering value of its own. A note quotes only the brief, the plan,
this text or the same run's records, and names which. **Nothing from another run goes into it, R-GEN-04's
runs included.** No decision is made in order to end a run or to make it look better. Every decision has
its reason in its note, kept in the run's queue record; a decision with no note by the harness's form gets
its reason in the launch record.

| Item | Rule |
|---|---|
| A part | From R-GEN-04's parts sheets, unchanged (`experiments/R-GEN-04/parts/`: PT `23f0fe79…`, PL `15b973f1…`, PB `9ada5d76…`, in full in 8): `have` with the values the brief or the maker's page states; `make` with the plan's own sentence, for a part the design itself makes; `find` for all others. `have` is assumed: nobody checked a shelf |
| Review blocked | Approve only if the block is the brief's own contradiction, or a finding that cites no criterion, plan line, record or source. Otherwise reject, naming the defect. A missing input is such a defect: the note orders an assumption for the reviewer to judge |
| Last attempt rejected by its review | Reject. A rejecting review is never overruled |
| Review without a verdict | Reject and order another attempt, if one is left. Otherwise approve if the item says that merges, and it is counted as a merge no review passed |
| Contract failed | The side the item's evidence names; the producer, if the consumer built on an estimate while the producer waited |
| Sign-off | Approve if every value shown meets the brief's criterion it binds, and every assumed value shown was accepted by its review. Otherwise reject, with the value |
| Any other kind | The choice that leaves every merged module as it is; if several do, the one that orders another attempt rather than approves. Listed as outside the rules |

**Restarts.** As R-GEN-04 3.4, rules 1 to 5: every restartable module that ended rejected is restarted
once the run has nothing else left to do; the first restart is plain, the second with the one re-plan call;
the note has R-GEN-04's one form; there is no third restart.

### 3.5 Integrity

**The launch check** starts nothing unless these agree with this text: commit and clean tree, brief,
binary, parameters, prompt, knowledge, tool environment, OS layer present, places fresh.

**Separation.** Each run withholds whole, by name, the folders of the other two runs, the credential's and
the launch scripts', **and every place of R-GEN-04 on the same machine: its eight entries' folders (designs
of these same briefs, some owned by the same Unix user as a run here), its launch scripts, and the user's
own R-GEN-04 checkout.** After a run, its tool calls are scanned for any name of another run's places,
R-GEN-04's included. A read of another run's design is reported, with its session.

**Stops.** A run is ended where it stands, and not made again, if a session's settings lack the web denial
or the design hook, a credential is found in a file of the run, or the tool environment changed.

### 3.6 The account (new)

Registered: **form B** (form A struck), on one account for all three runs. The account, or one account
per run (two runs may share one), is named by its 8-hex prefix in the dated fill of the commit, with the
form. A run keeps the account it started on (the harness's rule): the choice is final per run.

- ~~**Form A: the account is this study's alone.**~~ (struck) While a run of this study lives, nothing else draws on
  its account: no other study's run, no operator session, no agent. The operator who takes the decisions
  of 3.4 works from a session on another account.
- **Form B: the account is shared, and what shares it is named here.** While a run of this study lives,
  its account carries, besides this study's runs, only: (ii) the runs of the study R-ROLE-02, named by
  its ID. (Choice (i), the operator's one session, is struck: the operator's session that reads the runs
  and takes the decisions of 3.4 is on another account.) Nothing else draws on it: no agent, no
  workflow, no other study. The dated fill lists each sharer with its start and end times, as far as
  they are known.
- In either form the launch scripts write the registered words into each run's record before the first
  model call, and neither start nor resume a run while they are not set.
- **A usage-limit halt is recorded, not worked around.** The run is resumed after the reset only if the
  reset falls before the hard stop; it is never moved to another account. The analysis is over what
  completed, with n stated. Under form B a halt is reported with what else drew on the account in the
  hours before it, as far as known, and is not put down to this study's runs alone.

## 4. The measures

As R-GEN-04 4, M1 to M13, with their readers and the limits of the readers, unchanged.

### 4.1 The brief's criteria on the run's records (M8)

As R-GEN-04 4.1, with its table of records per brief, its rules for givens, PL 42 and PB 39, the
simulator, PL 11 and PB 21, and the three counts given apart. The classing is done by an agent that did not
operate any run and is not told how the others ended. **A second such agent classes all three runs again**
from the same records, and every difference is listed.

### 4.2 Beside R-GEN-04 (replaces the repeat set)

For each brief, R-GEN-04's counted runs of it are listed beside this study's run: M1, the roles that merged,
M13 and its cause. Labelled as runs on another commit, with other accounts and machines. Nothing is pooled,
and no difference is called an effect of the fixes (1).

### 4.3 No pass mark

No measure has a bar. No study or earlier figure of ours says how many runs should complete or how many
criteria should be met, and three runs could not test such a number.

## 5. Which launch counts

- **A launch is an entry's counted run from the first role session it starts** (the first `session_spawned`
  after `decomposed`). From then on it is in the result table, whatever happens.
- **`no_plan` counts:** if the plan's rounds end without a plan, the run counts, and nothing merged.
- **Before that point** a launch lost to a refusal by the launch check, the network, the machine or the
  account's limit is made again in fresh places and listed. At most three launches per entry.

| Cause | Known by | What is done | In "k of n"? |
|---|---|---|---|
| The account's limit | exit 75, `halted` `usage_limit` | recorded; resumed after the reset if it falls before the hard stop; never moved to another account | yes |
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
3. **Every brief was seen before.** All three ran in R-GEN-04 (PT four times, PL and PB twice), and PT and PB
   before that. The fixes in the commit were chosen after R-GEN-04's ends were seen.
4. **An AI takes the person's place.** It comes from the same maker as the models that design and review, and
   has seen R-GEN-04's eight runs of these briefs. The rules of 3.4 limit it, and bar any value from another
   run; they do not make it an engineer.
5. **The reviewers are models** of that maker too. An accepted assumption is one a model accepted.
6. **Restarts give more tries.** A module may spend three rounds of attempts. Completion is therefore
   always given with its attempts and restarts, and completion without any restart is given apart.
7. **One machine, three runs at once, no swap.** R-GEN-04's entry 3 ended on the harness's driver using
   over 7 GB while it read one 1.0 GB session stream; that defect is not fixed. Here the machine has 15.24 GiB
   and three runs share it, so one such peak can take memory from all three. Load and memory are recorded.
   Wall times are not compared with R-GEN-04's or other machines'.
8. **The account.** Three runs on one account can halt together at its limit, so the runs are not
   independent. With one account per run, the accounts differ in what else they carried that week. Under
   form B of 3.6 what shares the account draws on the same limit, so a halt can come sooner than these
   runs alone would bring it; the tokens each run used are given beside any halt.
9. **No repeat.** One run per brief says nothing about how a second run of the same brief would end.
10. **A sizing pass is not restarted** by the harness. A sizing module rejected after its last attempt ends
    its run `incomplete` (R-GEN-04's entry 7).
11. **The clock, and reading.** A late restart has less time. An agent classes the criteria (4.1).

## 7. The result, its form fixed now

### 7.1 Table 1: one row per counted run, in launch order, none left out

| Entry | Brief | Ended (M13) | Merged / planned | Attempts | Restarts (re-planned) | Refused / fixed (gate) | Rejected (review) | Assumptions stated / accepted / rejected / standing | Criteria met / not met / not shown (givens) | Decisions (merges let through) | Tokens, USD, h |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | PT | | | | | | | | | | |
| 2 | PL | | | | | | | | | | |
| 3 | PB | | | | | | | | | | |

Table 2: excluded launches, with cause, when the cause was settled, and replacement.
Table 3: R-GEN-04 beside (4.2). Table 4: every assumption standing in each design (M7).
Table 5: every decision, with its rule and reason. Entries not launched are named in one line.

### 7.2 The headline sentences

`n` is the number of counted runs that 5 puts in "k of n". Three sentences, the first chosen by the outcome:

**Sentence 1, completion.**
- *All complete:* "All n whole runs, of s systems, ended with every module merged and declared complete on
  one unchanged commit; r of them needed a person to restart a module."
- *Some complete:* "k of n whole runs ended complete: [brief by brief]. The others stopped at [module and
  cause, one each]; r of the k needed a person to restart a module."
- *None complete:* "None of the n whole runs ended complete, although a failed module could be restarted
  twice. They merged [a to b] of their planned modules and stopped at [cause, one each]."
- *Fewer than three counted runs*, put before one of the above: "Only n of the three planned runs were made."

**Sentence 2, beside R-GEN-04.** "On the earlier commit, R-GEN-04's [m] runs of the same briefs ended
[none / k] complete, [j] of them halted by the account's limit; these runs are on another commit and are not
compared as arms."

**Sentence 3, what the designs rest on.** "In the k complete designs, [a to b] assumed values that only a
model reviewed still stand, [c to d] of the brief's criteria are shown met on the records and [e to f] are not
shown, and an AI took all [g] decisions in a person's place." With no complete design it begins: "In the n
unfinished designs".

Every place that quotes sentence 1 also quotes sentence 3. "Generalises", "trustworthy" and "the fixes
caused" are not used for this result. Allowed is: "it was also run on these briefs", with the outcome.

## 8. Filled before the registering commit

1. **Commit and parameters.** `6ff90caf9c328d6357505e94bd50a161d0f8f0a2` (3.1). The parameters without
   places: `da9089411d5cc6fd6a8161f0a1c8eac5c1cf78836d2553526c95429d1d444b7f` (measured at that commit, and
   again by each run's launch check).
2. **Digests.** As 3.1: the three planner prompts, the sign-off table, the knowledge texts and the tool
   environment on the server, measured again at the commit by each run's launch check.
3. **P.** 3,563 MiB (3.48 GiB) at 2026-12-15T01:59Z (3.2). Runs at once: 3 (its limit; MemTotal 15.24 GiB,
   (15.24 − 2) / 3.48 = 3.8, rounded down 3).
4. **OS-layer tests.** Run on the server at the commit before the first run and recorded in a dated fill.
   The server runs nothing if they fail.
5. **Parts sheets:** R-GEN-04's, by path, unchanged, sha256:
   - PT `experiments/R-GEN-04/parts/parts_sheet.pt.json` `23f0fe795b831cc94120bdd3607dc524ce9829204664f781622db487076802a0`
   - PL `experiments/R-GEN-04/parts/parts_sheet.pl.json` `15b973f1357c53e528dd2a7150e6213d9aff11a6ad5d3cd8053b567c5a7ce308`
   - PB `experiments/R-GEN-04/parts/parts_sheet.pb.json` `9ada5d7696d868cf4ebc7b778520239450e3f94fcb5886415d76d11966475ff0`
6. **What each sign-off binds:** R-GEN-04 8.6's table, unchanged (the sign-off table is the same version and
   digest).
7. **Changes from R-GEN-04's launch scripts:** the study's root and run names; three runs on the server only;
   the commit and its required commits (#318 and #326 added; #312, which R-GEN-04's commit already held, now
   checked by name too); the clocks; P; the repair budget the first line must show is a pin (five); R-GEN-04's
   places added to the withheld list and to the closing scans (a second scan over R-GEN-04's root, the shared
   tool tree excepted); the account as one pin for all three runs or one per run, and the words of 3.6 as
   registered as a pin the run's record carries (a run refuses to start or resume, and a restart's model call
   is refused, while either is unset); the one account prefix the scripts refuse is a pin too, and the record
   and refusal texts say "the registered account"; R-GEN-04's sentence that the operator's session and agents
   may draw on the run's account is removed from the record.
8. **The owner's approval**, 15.12.2026, of this text, of the form and the account(s) in 3.6 and of the
   delegation in 3.4: given in answer to the operator's list of open decisions of that day (the freeze
   approved, the account left to the operator, the same account as R-ROLE-02).
