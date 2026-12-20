# R-GEN-07: whole design runs of three mechatronic systems at level 5, after a second round of fixes (pre-registration)

> Git-tracked and public once frozen. `ARCH-nnn` and experiment IDs only.

**Status:** registered 20.12.2026 by the commit that adds it, with the owner's approval (8.10), before the
first counted `decompose` call. Nothing is changed after that call. An amendment is a new registration.

**How to read this file.** The owner kept every default the draft offered him, and those markers are removed.
A value measured at the freeze is marked **[FILL]** and is written in this study's dated fill under
`fills/`, before the first launch. "As R-GEN-06" means the text of `experiments/R-GEN-06/CRITERIA.md` at
that section applies word for word, unless this file says otherwise.

**Rule:** a measurement that turns out to be impossible as specified is reported in `RESULT.md` as a
deviation, with its reason. The measure is not rewritten. The values set before the commit are listed in 8.

## 1. The question

**Does the harness, on one unchanged commit that holds a second round of fixes, and at level 5, where no
person decides anything, carry each of three mechatronic briefs from its text to an integrated design?
And what did it take: attempts, refusals, assumptions, restarts, and the rules applied where a person
decides at level 4?**

**Level 5** is a recorded run parameter, `autonomy: level5`. At level 4 (every earlier whole run) a
person, or an AI in a person's place under a written delegation, decides each open queue item. At level 5
no queue item waits for a person. Each such point is decided by a fixed rule in the harness's code, and
each application is a `rule_applied` event on the run's record (3.4). Incidents still halt, and only the
owner may resolve one (3.7).

**What it can show.** Cases. For each run: how far it came, what stopped it, what the gate and the
reviewers refused, which assumed values stand in the design, which rule decided each point a person
decides at level 4, and whether a person had to act at all.

**What it cannot show.**
- A rate. There are three runs, one per brief. Counts are given per run, or as "k of n runs". No
  percentage, interval, average over systems or test is given.
- Whether a run repeats. No brief is run twice here.
- That the fixes made the difference. R-GEN-04 and R-GEN-06 ran on other commits, at level 4, with other
  parameters, other reviewer instructions and other accounts. Their runs are listed beside these, never
  compared as arms and never pooled.
- How level 5 compares with level 4. Under the default of 3.8 no level 4 run is made. Under its
  alternative, one level 4 run of one brief is one case, not a comparison.
- That a rule decides as an engineer would. A sign-off by rule is no engineer's approval of a design.
- Generalisation beyond small DC-motor systems on an ATmega32U4. Two of the three briefs are balancing
  robots, the class of the reference robot. Only the pan-tilt head is another kind of machine.
- That a built machine would work. Nothing is built. "Met" means met on the run's records.
- The effect of assumptions, restarts or rules. No run here is made without them.

These are product runs, not measured runs in the harness's sense: `reportable` is `false`, as in R-GEN-04
and R-GEN-06. Section 3.5 gives the checks made instead.

### 1.1 What R-GEN-06 showed, and what changed since

R-GEN-06 (registered 15.12.2026, result merged) ran the same three briefs once each. **None ended
complete.** How each ended, as its result reports it, and what this study changes:

| R-GEN-06 entry | Brief | How it ended | What this commit does about it |
|---|---|---|---|
| 1 | PT | a defect of the harness: its token-accounting check refused a review session that held a response the binary cut short. The resume met it again as an incident no command could resolve | the check reconciles a cut response at any end of a session, and bounds each compaction by its own size. Under `accounting_mismatch: record` a review session's difference is recorded and the run goes on. A role session's difference that its compactions and cut responses do not explain halts as `account_unreconciled`, an incident the owner may resolve (3.7) |
| 2 | PL | `incomplete`: electrical rejected after its second restart | the reviewer's instructions changed (4.3). Restarts per module raised to four, each with a re-plan call. Attempts per round raised to ten. At level 5 restarts are made by rule |
| 3 | PB | a defect of the harness: the same accounting check, on a review session that compacted once | as entry 1 |

From R-GEN-04, also addressed: a first sizing pass rejected with no way to restart it (`sizing_restart:
hold` holds later work and restarts sizing, 3.4), and runs halted by the account's usage limit (resumed at
the reset by rule, 3.6).

**The commit holds**, beyond R-GEN-06's commit, two merged changes:
- **#335.** The accounting reconciliation and record mode, and the `account_unreconciled` incident with
  its resolve command. The sizing hold. What a review must read of an attempt the usage limit split: the
  last session in full, earlier sessions by their marker excerpts (ARCH-060, as amended). The size of
  each review's required reading, recorded. The reviewer's gap rule (4.3). The limits as run parameters,
  raised (3.1). Level 5, its rules and its driver (`physgate autopilot`). Parts on hand read from the run's
  parts sheet.
- **#336.** A race in which the harness's own file sentinel removed the sandbox's placeholder files during
  parallel shell calls, so the sandbox aborted and the session was locked out, is fixed. A lockout, or a
  long run of consecutive hook refusals, now ends the session at once. Find records are given their
  schema's rules in the session's prompt.

**What this study changes from R-GEN-06, and nothing else:** the commit (3.1), level 5 and its rules
(3.4), the parameter set (3.1), the parts sheets' on-hand block (3.4), the account (3.6), the clocks (2.3),
the incident rule (3.7), the places withheld (3.5), and the measures M1, M5, M9, M10 and M13, with two new
ones (4). The briefs, models, seed and measures M2 to M4, M6 to M8, M11 and M12 are R-GEN-06's. The
binary, knowledge texts and tool environment are measured at the freeze (8).

### 1.2 The unrecorded shakedown, disclosed

Between 18 and 20.12.2026, before this text was written, the same three briefs were run whole at level 5
on the same server, unrecorded, to find defects in the level 5 path before registration. The launches
from 19.12 drew on this study's account (3.6). The runs were made on this commit or its parent. They are
not a pilot and not a study.

- **What they found and what was fixed.** The sandbox lockout race and the find-record schema refusals
  named under #336 above. #336 fixed both, and this commit holds it.
- **What is not given.** No outcome, count, completion or measure of those runs is given in this text, and
  none will be given in the result. They are never counted and never cited.
- **Separation.** Their places are withheld from every run here (3.5). No find record or design is
  carried over from them (3.5).
- **What they can bias.** The operator who launched and watched them launches these runs. The fixes in
  #336 were chosen after they were seen (threat 3).

## 2. The systems and the runs

### 2.1 The briefs

As R-GEN-06 2.1. The same files, unchanged at the commit:

| Id | Brief | Criteria | Bytes | sha256 |
|---|---|---|---|---|
| PT | a two-axis pan-tilt camera head on a Balboa 32U4 board (`experiments/R-GEN-01/briefs/pan_tilt.md`) | 31 | 10,910 | `9ed47f1ceefb5907163ea85ea1cba14e25df2ccd358814e84e3d55027d87c415` |
| PL | a printed balancing robot on an Arduino Micro, with separate motor driver and inertial sensor (`briefs/self-balancing-printed-lab.md`) | 43 | 15,910 | `83f4625c23ee8369841e47e213b8b83e9da4457ae342afb06f10a18ca9a5c15e` |
| PB | a printed balancing robot on a Balboa 32U4 board (`briefs/self-balancing-printed-balboa.md`) | 40 | 15,142 | `b671754ba162a69e51b0a5e47dd2141ad62521f8b8e929c0eaf4629be130e4e2` |

The firmware simulator's limits for PL and PB are as R-GEN-06 2.1. **Left out:** as R-GEN-04 2.1.

### 2.2 The list

| Entry | Brief | Level | Machine | What the study holds if it stops here |
|---|---|---|---|---|
| 1 | PT | 5 | server | a system that is not a balancing robot |
| 2 | PL | 5 | server | a second system, on another board and other parts |
| 3 | PB | 5 | server | three systems, once each |

- **n = 3, one run per brief, all at level 5.** Three is the most. No fourth run of
  level 5 joins this study, whatever the three show. An entry not launched is listed as not launched,
  with the reason. A level 4 run is made only under 3.8's alternative, as entry 4.
- **All three are launched together on one server, one start at a time, in the order of the table.
 **
- **What is realistic.** 10 to 15 hours each is planned for. That is a judgement, not a measure.

### 2.3 Time

- **No last-launch and no last-restart clock.** The harness's own limits are raised so that a run ends on
  what it meets, not on a clock of ours. The hard stop is the only clock. The launches are planned for
  21.12.2026 at the latest. That is a plan, not a rule of this text: a later launch is allowed and its time
  is reported.
- **Hard stop: 2026-12-23T12:00:00Z.** Every run still alive is then stopped by
  the harness's own stop path and reported as **not finished**, with what it had reached. Nothing is
  resumed after it.

### 2.4 No pilot

There is none. The shakedown of 1.2 is not a pilot: nothing of it is counted, reported or cited. The launch
scripts are R-GEN-06's, with the changes listed in 8.

## 3. What is fixed

### 3.1 The harness, the models and the parameters

- **Commit: [FILL].** Default `632fced03b24679c9283c8bdd717cdb6bc6a414a` (master at #336), unless a later
  fix lands before the freeze. The freeze writes the one SHA it pins, and names every PR after #336 that it
  holds. One commit for all counted runs. A clean checkout per run, and each run records the SHA. **No
  harness code, knowledge text, brief or parts sheet is changed between the first and the last counted
  run**, also not to repair a defect.
- **Claude Code:** version, linux-x64, sha256 **[FILL]**.
- **Parameters:** one set, below. Only the local places (the tool environment's and the withheld folders')
  differ, by run. The digest of the set without its places is **[FILL]**, measured at the commit and again
  by each run's launch check.

| Field | Value |
|---|---|
| `autonomy` | `level5` |
| `auth`, `network`, `account` | `subscription`, `open` (the sessions' web tools are denied), `own-account` |
| planner and six roles | `claude-opus-5-5` |
| six reviewers and the plan's reviewer | `claude-sonnet-5` |
| `effort`, `max_output_tokens` | `high`, 64,000 tokens (roles and reviewers alike) |
| `plan_review_effort`, `thinking_display` | `medium`, `summarized` |
| `review_repair_resumes` | `3` |
| `gate_mode`, `design_review` | `on`, `observe` |
| `assumptions`, `parts_on_hand`, `queue_decisions` | `on`, `on`, `act` |
| `reviewers`, `skills`, `hooks`, `review_compaction` | `paired`, `on`, `on`, `on` |
| `escalation_backend`, `os_layer_absent` | `rules`, `refuse` |
| `accounting_mismatch` | `record` |
| `review_earlier_sessions` | `markers` |
| `sizing_restart` | `hold` |
| review input bound | absent (off) |
| `bounds` | session 86,400 s and 5,000 turns, binary retries 0, delays 60, 300, 900 and 1,800 s, then 3,600 s four times |
| `token_ceiling` | 100,000,000 tokens (a runaway guard only) |
| `limits` | attempts per round 10, restarts per module 4, plan scale 4, assumptions per change 64, long lines split and never refused, export scale 4, regeneration 1,800 s per set and 3,600 s in all, 16 sets, tool-server answer 100,000 tokens |
| `reportable`, `ablation`, held-out lists | `false`, `false`, empty |

- **Limits not named above** take the commit's defaults. Among them: one retry of a refused decomposition,
  and 20 consecutive hook refusals that end a session.
- **Budgets:** ten attempts per round of a module. At most four restarts per module, each with a re-plan
  call. The run's first line must show restarts 4, repair budget 10, sizing restart `hold`, autonomy
  `level5` and plan scale 4. The launch check compares it after `decompose` and stops the run before any dispatch if it
  differs.
- **Seed:** `20261101`. It only mints subtask ids.
- **Planner prompts, sign-off table, knowledge texts, tool environment:** digests measured at the commit
  **[FILL]**, as R-GEN-06 3.1 lists them. Any that differs from R-GEN-06's is named.

### 3.2 The machine

**Server:** rented, 8 vCPU, about 15 GiB memory, no swap, the server R-GEN-06 used. MemTotal **[FILL]**.
The three runs at once, and nothing else of any study while they live, except that 3.8's alternative runs
on a second server.

- **How many at once** is the smaller of 3 and (MemTotal minus 2 GiB) / P, rounded down. P is R-GEN-06's
  3,563 MiB (3.48 GiB), unless the freeze measures a higher one.
- The machine is used only after its OS-layer tests pass at the commit, recorded in a dated fill. Load and
  memory are recorded each minute.

### 3.3 The plan

There is no plan gate. At level 5 `decompose` and the drive follow without a person. A plan whose review
did not pass is released by rule (3.4), and every module's own review judges the work. A poor plan, a
failed plan review or a role with no module is a result, never a reason to launch again. The run is
driven by the harness's `autopilot` command, given the run's parts sheet. It restarts and resumes by rule,
and stops at the run's end, at a halt it may not pass, or at the hard stop.

### 3.4 Level 5: the rules in a person's place

**Who decides.** No one. At level 4 a person, or in R-GEN-04 and R-GEN-06 an AI under the owner's
delegation, decided each queue item. Here a fixed rule in the commit's code decides it, and writes a
`rule_applied` event before it acts. The operator, an AI under the owner's written delegation, decides no
queue item and writes no note. It launches, watches, repairs what 5 allows outside the harness, stops at
the hard stop and copies the records. The rules are written in full below, as the commit holds them.

| Where a person decides at level 4 | The rule at level 5 | Rule name(s) on the record |
|---|---|---|
| A review gives `blocked` | Reviewers may not block. Their instructions say a missing input is assumed at a defensible value and judged. A `blocked` verdict is refused for its form and the review is asked again for accept or reject. A blocked review that still stands is rejected | `blocked_refused`, `blocked_rejected` |
| A review gives no verdict | Up to three repair resumes, then up to two fresh reviews. If there is still no verdict, the attempt counts as rejected and the next attempt follows | `no_verdict_rejected` |
| The paired reviewers disagree | Reject wins. A reject is a verdict | none: the review's own verdict |
| The last attempt is rejected and a restart is left | The module ends and is restarted with a re-plan call. A restart the harness refuses is recorded, and never counted as applied | `ended_to_restart`, `restart_replan`, `restart_refused` |
| Sizing's first pass is rejected and a restart is left | Every later dispatch is held, and sizing is restarted as above. Once its restarts are spent, the hold lifts | as the row above |
| Restarts are spent and the review still rejects | The attempt merges, marked `unapproved`, with its rejection on record, where an approve may merge it. Otherwise the module ends without a merge | `merge_unapproved`, `ended_unmerged` |
| A subtask routed to a person with attempts left | Its next attempt follows | `routed_back` |
| A sign-off | Signed, recorded as "no person signed (level 5)" | `sign_off_auto` |
| A part the run's parts sheet lists as on hand | Had, with the values the sheet states | `part_have_from_sheet` |
| Every other part | Both made and found. The session makes the part's files (drawings, print or cut files), which the gate checks and the run records. It also writes a find record: candidate parts, part number, key ratings, price, availability, source and date, stated as the session's own research and not a supplier's quote | `part_make_and_find` |
| A had part whose values the release check refuses | Its values are taken off its nodes, and it is made and found, with the check's reason recorded | `part_blocked_make_and_find` |
| A plan its review did not pass | Released. Every module's own review judges the work | `plan_released` |
| A dispute the precedence leaves open | The graph's value, sizing's, stands | `arbitration_sizing` |
| A failed contract | The producer's merged work stands, and the consumer reopens | `contract_producer` |
| An integration failure | Recorded, as a person's decision on it would be | `integration_recorded` |
| The account's usage limit | The run is resumed at the reset, on the same account | `limit_resumed` |
| An incident | Not a decision. The run halts (3.7) | none |

- **The `unapproved` merge.** Chosen: a module whose review still rejects after
  its restarts merges marked `unapproved`, so the run can reach integration with no person deciding. It counts as merged under M1, and is always reported apart (4, 7.2). The
  alternative is `ended_unmerged` for every such module, which ends the run not complete.
- **Find records are read again** after every drive of a run (`finds_rechecked`), against the same run's
  earlier readings only. No earlier run is given as a baseline (3.5). The reading compares records and
  reaches no supplier.
- **Parts sheets:** R-GEN-06's three sheets, with an `on_hand` block added to PT's from the PT brief's own
  words (four parts, with the values the brief states), and none on PL's or PB's, whose briefs state no part
  on hand. Their sha256 **[FILL]** (8). A part on hand is assumed to be had: nobody checked a shelf.

### 3.5 Integrity

**The launch check** starts nothing unless these agree with this text: commit and clean tree, brief,
binary, parameters, the expected first line, prompt, knowledge, tool environment, parts sheet (read with
the harness's own reader), OS layer present, places fresh, and the account's prefix (3.6).

**Fresh places.** Each run is made in places never used before. No design
repository, find record, run folder or review folder is carried over from any earlier run folder, of this
study or any other. No earlier run is given to the driver as the baseline for find records.

**Separation.** Each run withholds whole, by name, the folders of the other two runs, the credential's and
the launch scripts', and every place on the same machine of R-GEN-04, R-GEN-06 and the unrecorded shakedown
of 1.2: their run folders, launch scripts and checkouts. After a run, its tool calls are scanned for any
name of those places. A read of another run's design is reported, with its session.

**Stops.** As R-GEN-06 3.5: a run is ended where it stands, and not made again, if a session's settings lack
the web denial or the design hook, a credential is found in a file of the run, or the tool environment
changed.

### 3.6 The account

- **The account:** the run account whose credential prefix is `872d766f`, one account for all three runs.
  The prefix is a pin. The launch scripts refuse a credential of any other prefix before any model call, and
  write the account's prefix and the words of this section into each run's record before the first model
  call.
- **A run keeps its account** (the harness's rule). It is never moved to another account, also not after a
  usage-limit halt.
- **What else draws on it.** Chosen: nothing else while a run of this study lives.
  No other study's run, no operator session, no agent, no workflow. The operator's session is on another
  account. Under 3.8's alternative, the level 4 run is on another account unless the owner names this one
  for it. The dated fill lists what drew on the account in the seven days before the first launch, as far as
  is known, and its use at launch as far as the harness reads it.
- **A usage-limit halt** is resumed at the reset by rule (`limit_resumed`), on the same account. A reset that
  falls after the hard stop leaves the run not finished. A halt is reported with the tokens each run had used
  and what else drew on the account in the hours before it, as far as known.

### 3.7 Incidents, and the owner's one resolve

An incident halts the run at level 5, as at level 4. It guards integrity and is not a decision, so no rule
decides it and the operator never resolves one.

- **The owner may run `physgate incident resolve` once per run**, himself, at a terminal. At the commit the
  command takes the halt of one lone incident of cause `account_unreconciled` (a role session's token account
  that its compactions and cut responses do not explain) or `managed_settings_changed`. The run is then
  resumed.
- **A run that used it still counts** in "k of n". Its row reports the resolve: the cause, the session, the
  figures the command showed, the time, and the owner's reason as recorded.
- **This takes precedence over the defect row of 5** for such an incident. A resolve by the harness's own
  command is not a repair that row forbids.
- **Any other incident**, or a second incident in a run whose resolve is spent, ends the run where it
  stands. It counts as not complete, with its cause named. `trajectory_tampered`, `os_layer_aborted` and
  every other cause the command does not take are such incidents.
- If the owner does not resolve before the hard stop, the run is reported as not finished, halted on the
  incident.

### 3.8 Level 4 against level 5

- **No level 4 run is made in this study.** At level 4 a person decides every queue item, and the
  owner's time in these days is the limit. Nothing in the result then speaks to level 4 against level 5,
  except R-GEN-04's and R-GEN-06's runs listed beside these (4.2). Those ran at level 4 with an AI in a
  person's place, on other commits and other parameters, and are never compared as arms.
- **Alternative, not taken: one level 4 run of one brief, on the second server**, with this study's parameter set
  changed in `autonomy` alone (`level4`), launched with the three level 5 runs. It is entry 4, in its own
  row, never pooled with entries 1 to 3. One run at each level of one brief is a case, and no difference is
  called an effect of the level. Had the owner taken it, he would also have set:
  - which brief,
  - who decides its queue: the owner himself, or an AI under the owner's delegation with R-GEN-06 3.4's
    rules, restated for four restarts,
  - its account (3.6),
  - its machine's memory and OS-layer tests in the dated fill **[FILL]**.

## 4. The measures

As R-GEN-04 4, M1 to M13, with their readers and the limits of the readers, unchanged except as below.

| | Measure | At level 5 | Reader |
|---|---|---|---|
| M1 | Completion | **Complete** only if every module merged, integration's included, every module the plan gives a domain role is recorded complete, and the run ends `done`. Otherwise: modules merged of planned, by role. Word for word R-GEN-04's. A module merged `unapproved` counts as merged. Three counts are always given apart (below) | `physgate ledger`, events `merged`, `completion_declared`, `module_completed`, `rule_applied` |
| M5 | Reviewers' rejections | As R-GEN-04, plus the `blocked` verdicts refused for their form, and the reviews whose no-verdict ladder was spent. Not comparable with R-GEN-06 (4.3) | events `review_ran`, `review_unavailable`, `design_review_ran`, `rule_applied` |
| M9 | Rules applied | Replaces "Decisions". `rule_applied` events per run, by rule name and verb. `restart_refused` is listed, never counted as applied. Each `merge_unapproved` and `sign_off_auto` is named one by one. Any act of a person (an owner's resolve) is named | events `rule_applied`, `account_resolved`, and `physgate queue list` |
| M10 | Restarts and re-plans | Restarts per module by rule, re-planned, or plain where the re-plan call gave no usable answer. Refused restarts. Sizing's held restarts. Whether the restarted module then merged | events `subtask_restarted`, `restart_replanned`, `rule_applied` |
| M13 | How it ended | As R-GEN-04, and every incident with whether the owner resolved it | the last printed line, events `halted`, `incident` |
| M14 | Find records (new) | Per run: the parts made and found, the parts had from the sheet, and every reading of `finds_rechecked` that surfaced a part (changed, gone, missing, unreadable, or naming a candidate that cannot be had) | events `finds_rechecked`, `rule_applied` |
| M15 | Review input (new) | Per review: the size of its required reading by kind (transcript, earlier attempts, diff, knowledge, rest) and its session count, beside how the review ended | each review's packet record, `physgate trace` |

**Three counts given apart under M1**, each a count of runs with the runs named:
1. **Merged all, not declared complete:** every module merged, integration's included, but a domain module
   is not recorded complete (`module_completed`), or the run did not end `done`. The modules withheld are
   named, with integration's stated reason.
2. **Complete with sign-offs decided by a rule, not a person:** complete runs in which a sign-off item was
   decided by `sign_off_auto`. At level 5 every sign-off is so decided, so every complete run with a sign-off
   item falls here. It is given so that no reader takes "complete" as a person's approval.
3. **Complete with N unapproved modules:** complete runs holding a `merge_unapproved` merge, with N and the
   modules. "Complete with no unapproved module and no restart" is given apart too.

### 4.1 The brief's criteria on the run's records (M8)

As R-GEN-06 4.1: R-GEN-04 4.1's table and rules, the three counts given apart, a classing agent that did
not operate any run and is not told how any run ended, and a second such agent that classes all three runs
again from the same records, every difference listed. Neither agent is told anything of the shakedown of
1.2.

### 4.2 Beside R-GEN-04 and R-GEN-06

For each brief, R-GEN-04's and R-GEN-06's counted runs of it are listed beside this study's run: M1, the
roles that merged, M13 and its cause. Labelled as runs on other commits, at level 4 with an AI in a person's
place, with other parameters, reviewer instructions, accounts and machines. Nothing is pooled, and no
difference is called an effect of the fixes or of the level.

### 4.3 Review outcomes are not comparable with R-GEN-06

Between R-GEN-06's commit and this one the reviewer's instructions changed: a reviewer no longer records a
gap to be closed by an assumption for an input the work already states as an assumption, and judges that
stated assumption instead. Two further changes also bear on review outcomes: at level 5 reviewers are told
they may not block, and of an attempt the usage limit split they must read the last session in full and the
earlier sessions by their marker excerpts only. So M5, M6 and M7 are not compared with R-GEN-06's or
R-GEN-04's.

### 4.4 No pass mark

No measure has a bar. No study or earlier figure of ours says how many runs should complete or how many
criteria should be met, and three runs could not test such a number.

## 5. Which launch counts

As R-GEN-06 5, with its table replaced by this one:

- **A launch is an entry's counted run from the first role session it starts** (the first `session_spawned`
  after `decomposed`). From then on it is in the result table, whatever happens.
- **`no_plan` counts:** if the plan's rounds end without a plan, the run counts, and nothing merged.
- **Before that point** a launch lost to a refusal by the launch check, the network, the machine or the
  account's limit is made again in fresh places and listed. At most three launches per entry.

| Cause | Known by | What is done | In "k of n"? |
|---|---|---|---|
| The account's limit | exit 75, `halted` `usage_limit`, `rule_applied` `limit_resumed` | resumed at the reset by rule, on the same account. Never moved to another account | yes. Not finished if the reset falls after the hard stop |
| Network, refused credential, OS layer | `halted` with that reason | repaired outside the harness and resumed | yes |
| The machine (reboot, out of memory, disk) or our launch scripts | system log, exit status | resumed if the harness accepts it. If not: **excluded**, and the entry is launched once more before the hard stop | no, if excluded |
| **A defect of the harness** | `halted` `role_not_built`, or an error the harness's own code raises that a resume meets again | nothing is repaired. The run ends there | **yes, as not complete, cause named** |
| An incident the resolve command takes, the run's first | `halted` `incident`, cause `account_unreconciled` or `managed_settings_changed` | the owner may resolve it once, at a terminal, and the run is resumed (3.7) | yes, with the resolve reported |
| Any other incident, a second incident, or an integrity stop (3.5) | the check that fired, `halted` `incident` | ended where it stands, not made again | yes, as not complete, cause named |
| The hard stop | the clock | stopped | yes, as not finished |

- **A harness defect does not exclude a run.** The harness is what is studied.
- **The cause is settled before the outcome is read:** from exit status, halt reason and system log alone,
  written down with its time, before anyone counts merges or criteria of that run.
- **No run is dropped after its outcome is seen.** An excluded run is listed with all its measures, its cause
  and its replacement. If a machine stop cannot be told from a harness defect, it is a harness defect.
- The owner may stop any run at any time. It stays in the table as "stopped by the owner", with the reason,
  and counts as not complete.

## 6. Threats

1. **Three briefs, one family.** As R-GEN-06 threat 1.
2. **The briefs fit the harness.** As R-GEN-06 threat 2.
3. **Every brief was seen before**, in R-GEN-04, R-GEN-06 and the unrecorded shakedown of 1.2. The fixes of
   #335 were chosen after R-GEN-06's ends were seen, and those of #336 after the shakedown's runs of these
   same briefs were seen, on the same server and account. The operator who watched the shakedown launches
   these runs.
4. **Rules take the person's place.** They were written by an AI orchestrator under the owner's delegation,
   after R-GEN-04's and R-GEN-06's runs were seen, with the owner free to veto any. A rule is not an
   engineer. Every sign-off is made by rule.
5. **The reviewers are models**, of the same maker as the models that design. With no person to read a
   rejection, a module may merge over one (`merge_unapproved`). An accepted assumption is one a model
   accepted.
6. **Restarts give more tries.** A module may spend five rounds of ten attempts. Completion is therefore
   always given with its attempts and restarts, and completion without any restart is given apart.
7. **One machine, three runs at once, no swap.** One run's memory peak can take memory from all three. Load
   and memory are recorded. Wall times are not compared with earlier runs or other machines.
8. **The account.** Three runs on one account can halt together at its limit, so the runs are not
   independent. Its room at launch is what earlier work left, the shakedown's included. The tokens each run
   used are given beside any halt.
9. **No repeat.** One run per brief says nothing about how a second run of the same brief would end.
10. **Our own limits are raised.** A session may run 24 hours and 5,000 turns, and a run may take longer and
    use far more tokens than R-GEN-06's. Tokens and hours are not compared with earlier runs.
11. **The review instrument changed** (4.3).
12. **New code.** Much of level 5 is new in #335 and #336. A defect in it is a defect of the harness (5).
13. **The clock, and reading.** A run that starts late has less time before the hard stop. An agent classes
    the criteria (4.1).

## 7. The result, its form fixed now

### 7.1 Tables

**Table 1: one row per counted run, in launch order, none left out.**

| Entry | Brief | Ended (M13) | Merged / planned (unapproved) | Domain modules declared complete | Attempts | Restarts (re-planned) | Refused / fixed (gate) | Rejected (review) | Assumptions stated / accepted / rejected / standing | Criteria met / not met / not shown (givens) | Rules applied (sign-offs by rule) | Owner's resolve | Tokens, USD, h |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | PT | | | | | | | | | | | | |
| 2 | PL | | | | | | | | | | | | |
| 3 | PB | | | | | | | | | | | | |

Table 2: excluded launches, with cause, when the cause was settled, and replacement. Table 3: R-GEN-04 and
R-GEN-06 beside (4.2). Table 4: every assumption standing in each design (M7). Table 5: every rule
application, with its rule, item and detail (M9). Table 6: the find records and every surfaced reading
(M14). Entries not launched are named in one line. Under 3.8's alternative, entry 4 has its own row below
Table 1, apart from entries 1 to 3.

### 7.2 The headline sentences

`n` is the number of counted runs that 5 puts in "k of n". **The reported form is "k of n", not pooled with
R-GEN-04 or R-GEN-06.** Three sentences, the first chosen by the outcome:

**Sentence 1, completion.**
- *All complete:* "All n whole runs, of s systems, ended complete at level 5 on one unchanged commit, with
  no person deciding: every module merged and declared complete. u of them hold modules merged over a
  rejecting review by rule, r needed a module restarted by rule, and every sign-off was made by rule."
- *Some complete:* "k of n whole runs ended complete at level 5: [brief by brief]. u of the k hold modules
  merged over a rejecting review by rule, and every sign-off was made by rule. The others stopped at
  [module and cause, or the modules not declared complete, one each]. m of them merged every module but
  were not declared complete."
- *None complete:* "None of the n whole runs ended complete at level 5, although a failed module could be
  restarted four times by rule. They merged [a to b] of their planned modules and stopped at [cause, or
  the modules not declared complete, one each]. m of them merged every module but were not declared
  complete."
- *A resolve used*, put after the above: "[Entry] counts after the owner resolved one incident, [cause]."
- *Fewer than three counted runs*, put before the above: "Only n of the three planned runs were made."

**Sentence 2, beside R-GEN-04 and R-GEN-06.** "On earlier commits, at level 4 with an AI deciding in a
person's place, R-GEN-04's [m] and R-GEN-06's [p] runs of the same briefs ended [none / k] complete. They
ran with other parameters and reviewer instructions, and are not compared as arms or pooled."

**Sentence 3, what the designs rest on.** "In the k complete designs, [a to b] assumed values that only a
model reviewed still stand, [c to d] of the brief's criteria are shown met on the records and [e to f] are
not shown, and fixed rules took all [g] decisions a person takes at level 4, [h] of them sign-offs." With no
complete design it begins: "In the n unfinished designs".

Every place that quotes sentence 1 also quotes sentence 3. **The one exception is a short form for a
space of at most 15 words, such as an abstract: "k of n runs ended complete with no person deciding, not
pooled with earlier runs."** The text the short form stands in must quote both
sentences in full. "Generalises", "trustworthy", "autonomous
engineering works", "the fixes caused" and any claim that one level beats the other are not used for this
result. Allowed is: "it was also run on these briefs at level 5", with the outcome. The shakedown of 1.2 is
never quoted, counted or cited.

## 8. Filled at the freeze

1. **Commit [FILL].** The 40-hex SHA (3.1). Default `632fced03b24679c9283c8bdd717cdb6bc6a414a`, unless a
   later fix lands first. Every PR after #336 that the commit holds is named.
2. **Binary [FILL].** Claude Code version, linux-x64, sha256.
3. **Parameters [FILL].** The digest without places, measured at the commit and again by each run's launch
   check. The expected first line (3.1).
4. **Digests [FILL].** The three planner prompts, the sign-off table, the knowledge texts, the `toolenv/`
   tree and the tool root on the server, measured at the commit by each run's launch check.
5. **Parts sheets [FILL].** Path and sha256 of each of the three, PT's with its `on_hand` block (3.4).
6. **What each sign-off binds.** R-GEN-04 8.6's table, if the sign-off table's version and digest are
   R-GEN-06's at the commit. Otherwise restated here **[FILL]**.
7. **The machine [FILL].** MemTotal, P, runs at once, and the OS-layer tests at the commit (3.2).
8. **The account.** Prefix `872d766f`. What else may draw on it: nothing, as 3.6. What drew on it
   in the seven days before the first launch, as far as known **[FILL]**.
9. **Changes from R-GEN-06's launch scripts.** The study's root and run names. Level 5, driven by
   `autopilot` with the run's parts sheet. No plan gate and no decision script. The last-launch and
   last-restart clocks removed (the hard stop only). The parameter set of 3.1 and its first line as a pin.
   R-GEN-06's and the shakedown's places added to the withheld list and to the closing scans. The account
   prefix as a pin. The hard stop. The memory floor kept as a refusal. Kept from R-GEN-06's scripts, as
   pins and refusals: the frozen commit, the digests of the parameters, prompts and scans, the counted-run
   rule, at most three launches per entry, and the words of 3.6 in each run's record.
10. **The owner's approval.** 20.12.2026, in reply to this text with its defaults, the level 5 rules of 3.4
    and the resolve rule of 3.7 laid before him: "Good, freese. Account usage at 20%." He reported the
    account's weekly use at 20 % at that time.
