# R-GEN-07: whole design runs of three mechatronic systems at level 5, after a second round of fixes (result)

> Git-tracked and public. `ARCH-nnn` and experiment IDs only. Read with `CRITERIA.md` beside it, which is
> frozen. Every count below is per run or "k of n". No rate, average or test is given (CRITERIA 1).

**Status:** final. Written on 21.12.2026, after all three runs had ended on their own: PT on 21.12 at 01:31Z, PL
at 04:25Z and PB at 12:34Z. The operator read the machine on 21.12.2026 at 13:05Z. Each run's event log and
queue list equal their sha256 in `evidence/RETAINED_SHA256.txt` (3 of 3 each), the five published readers of
each run equal their copies in `evidence/` (15 of 15), each run branch's head equals the head the classing read
(PT `294d1f36`, PL `fc6d1f66`, PB `bff2b6d2`), and no process of the study was alive (0). No launch is left to
make.

**Run commit:** `632fced03b24679c9283c8bdd717cdb6bc6a414a` (3.1), the same for all three counted runs. Each run
recorded that SHA and a clean checkout. Claude Code 2.1.301, the listed build. No harness code, knowledge text,
brief or parts sheet changed between the first and the last counted run.

**Evidence:** `evidence/entry-N/` holds, for each entry, the harness's own readers as the launch kit wrote them
at the run's end: `ledger.txt` (`physgate ledger`), `gate_events.jsonl` (`physgate gate-events`),
`assumptions.jsonl` (`physgate assumptions`), `trace.json` (`physgate trace`) and `cost.json` (`physgate cost`).
Beside them is `counts.json`, the output of `count_measures.py`. That script is R-GEN-06's, adapted. Its header
names every change. It reads `events.jsonl` with the harness's own event reader at the run commit, and it reads
each run's archive for what no reader holds. `evidence/account_use.json` is its reading of the account's use.
`evidence/SHA256SUMS` lists the 18 reader files and `account_use.json` under `evidence/`.
`evidence/RETAINED_SHA256.txt` gives the sha256 of the records that are kept and not published, because they
name local places, run users or the machine, and of the three archives. How each run ended and the account's use
are in the dated fill `fills/21.12.2026-ends-and-account.json`.

## The headline (7.2)

**Sentence 1.** 2 of 3 whole runs ended complete at level 5: PT, the pan-tilt head, complete (7 of 7 modules
merged), PL, the balancing robot on an Arduino Micro, complete (7 of 7), and PB, the balancing robot on a Balboa
32U4 board, not complete (5 of 7). 1 of the 2 hold modules merged over a rejecting review by rule, and every
sign-off was made by rule. The others stopped at mechanical, whose sessions could not withdraw a dispute with
sizing over the track width, so that no attempt reached a review before its four restarts were spent (PB). 0 of
them merged every module but were not declared complete.

**Sentence 2.** On earlier commits, at level 4 with an AI deciding in a person's place, R-GEN-04's 8 and
R-GEN-06's 3 runs of the same briefs ended none complete. They ran with other parameters and reviewer
instructions, and are not compared as arms or pooled.

**Sentence 3.** In the 2 complete designs, 16 to 25 assumed values that only a model reviewed still stand, 28 to
41 of the brief's criteria are shown met on the records and 2 to 3 are not shown, and fixed rules took all 41
decisions a person takes at level 4, 5 of them sign-offs.

**Beside sentence 3: "complete" is not "every criterion met".** Complete means that every module merged and was
declared complete on the run's records. The counts in sentence 3 are the first classer's. The second classer
reads two of PT's 31 criteria as **not met**, both on the pan axis: 7 (hold current) and 15 (rest error).

- **PT.** Its own merged integration record gives a pan hold current of 0.432 A against the limit of 0.3375 A,
  and a pan rest error of 0.022 to 0.023 rad against 0.0115 rad. Both are at a pad friction of 0.3, the assumed
  value that stands in the design. The record says both criteria are met only up to a friction of about 0.22,
  and it calls both "not verified". It leaves them to a person. No person has decided them. The first classer
  counts 15 among the 28 met and 7 as not shown. By its review, integration also recorded that a home switch
  failing open lets the pan axis turn 229 degrees during homing, past the ribbon's analysed range. That too is
  left to a person.
- **PL.** Its own merged integration record calls criterion 20 (motors off after a fall) "not verified". The
  firmware meets the words of the criterion, and both classers read it as met. But the fallen robot rests on its
  foam pads at 32.6 degrees, under the 45 degrees at which the motors are cut, so the motors can stay on. The
  record also calls criterion 22 (the serial commands) "shown in part", because reception over USB was exercised
  nowhere.

**Beside sentence 1.** 1 of 3 runs ended complete with no unapproved module and no restart (PT). Neither
complete run had a restart. PL holds 1 unapproved module, mechanical. Its review rejected it at its last
attempt, with its four restarts unused, and a rule merged it.

- **This departs from 3.4.** 3.4 orders a restart when one is left. The commit's code restarts no module that
  merged before, so `merge_unapproved` applied instead (deviation 5). Whether PL would have ended complete had
  the rule been followed is not known.
- **What the rejection was over.** A hazard class for joint separation that the session set itself, as
  "marginal". By that review, the lowest joint margins fall to 0.04 and 0.06 if the hazard is classed critical,
  and two joints have negative margins (-0.35 and -0.33) if it is classed catastrophic. The review says that
  only a person may set the class. No person has.

"No person signed" is the record's own wording for every sign-off. Nothing was built. "Merged" means
merged on the run's records.

**Beside sentence 3, the rest.** 1 of PL's 25 standing values was rejected by the last review that judged it and
merged over that rejection (Table 4). The 41 decisions are the rules applied, 14 in PT and 27 in PL. 40 of them
decided a queue item. The other refused a `blocked` verdict for its form. The briefs have 31 (PT), 43 (PL) and 40
(PB) criteria.

## How each run ended, cause first (CRITERIA 5, M13)

| Entry | Brief | Cause | When | Row of 5 | Outcome |
|---|---|---|---|---|---|
| 1 | PT | the run's own end. The driver stopped with exit 0 | ended 21.12 01:31:28Z, last printed step `done` | none, the run's own end | counted, complete |
| 2 | PL | the run's own end. The driver stopped with exit 0 | ended 21.12 04:25:24Z, last printed step `done` | none, the run's own end | counted, complete, with 1 module unapproved |
| 3 | PB | the run's own end, with mechanical rejected and its four restarts spent. The driver stopped with exit 1 and no open item. In words, a defect of the harness (next section) | ended 21.12 12:33:59Z, last printed step `incomplete` | none: the defect row did not fire | counted, not complete, cause named |

No run recorded a halt or an incident (0 and 0 in each). The owner resolved nothing (3.7). All 3 entries launched,
each once, and each started a role session after its plan (5: the launch counts), so n is 3. No launch was
excluded or made again (Table 2). No entry was left unlaunched.

### Why PB stopped: a dispute no session could withdraw

- **The dispute.** Sizing set the robot's track width to 0.0964 m. Mechanical's sessions computed another value
  from the parts the brief fixes, between 0.0804 m and 0.087 m, and disputed it. By rule sizing's value stood.
  In the fourth round they also disputed the battery pack's length and width.
- **What the harness asked.** It told each next session to delete its dispute file to withdraw the dispute
  (`src/physgate/orchestrator/repair.py`, `_withdraw`, and the prompt text in `dispatch.py`). A file left in
  place counts as a dispute again.
- **What the harness refused.** Its own hook refuses a shell command that names the disputes folder, unless it is
  a recognised read-only one (`src/physgate/hooks/graph.py`, `DISPUTE_SHELL`). The Write and Edit tools cannot
  delete a file. The sessions gave 50 delete commands in 49 sessions. The hook refused 46. The other 4 passed the
  hook and failed because the folder was read-only to the shell. Why the hook passed those 4 is not established.
- **What the sessions did instead.** They wrote sizing's own value into the file and said the dispute was
  withdrawn. The harness still counted it as a dispute.

| Round (subtask) | Attempts | With a dispute | Of them stating the graph's own value | Other values stated for the track width |
|---|---|---|---|---|
| 1 (mechanical-a85fe2) | 11 | 10 | 3 | 0.0835 m |
| 2 (mechanical-48e6f6) | 11 | 10 | 7 | 0.0819 m |
| 3 (mechanical-eb88b8) | 11 | 9 | 7 | 0.0804 m |
| 4 (mechanical-6eb1e8) | 11 | 11 | 10 | 0.0849 m |
| 5 (mechanical-7ad756) | 11 | 11 | 7 | 0.087 m |

In all, 55 attempts in 5 rounds, 51 with a dispute, and 34 of those stated exactly the values the graph held. The
4 attempts with no dispute on the record were refused by another check (3 by the write-scope check, 1 by the
assumption check). The gate judged 51 of the 55 and refused none. **No attempt of mechanical was
ever reviewed (0 reviews)**, so there was no rejecting review for `merge_unapproved` to pass over, and that rule
never applied. Integration was never dispatched.

**A second mismatch stands in the unfinished design.** Two merged modules disagree on a delay. Firmware declares
a computation delay of 0.0057012 s, against the budget of 0.003 s on control's interface. The gate's timing
check (rule `delay_within_budget`) warned on it at firmware's own attempt, at every mechanical gate call after
it and at one closing pass: 51 of PB's 65 gate calls, 102 lines, two in each call. The check only warns, so
firmware merged with it. Firmware's merged record names the mismatch and leaves to a person which quantity the
budget bounds. It says that the figure holds up to 4.81 ms of sensor sample age, which control's own loop delay
(7.808 ms) carries apart from the budget. Integration, which would meet it next, never ran.

**Is the dispute a defect of the harness?** In words, yes: one part of the harness orders a step that another
part refuses. By CRITERIA 5's row, no: that row is known by a `role_not_built` halt, or by an error the
harness's code raises that a resume meets again, and the run holds neither. The run counts as not complete
either way.

**What is not shown.** That mechanical's design would have passed a review, or that sizing's value was the wrong
one. The last attempt's own record, on its unmerged branch, says that at 0.0964 m only 1.25 mm of each motor
shaft sits in the wheel's 9.25 mm bore, that this is unlikely to carry the drive torque, and that it was not
analysed or tested.

**The label "person".** The `subtask_rejected` events and the driver's last line say mechanical was rejected "by a
person". That is the record's fixed label. The decision behind each of the 5 is resolved by "no person signed
(level 5)". No person decided anything in any run.

## Table 1: one row per counted run (7.1)

"Rejected (review)" gives the paired reviews that failed, stood as blocked, or gave no verdict. "Assumptions" is
stated / accepted / rejected / standing, with those not judged in brackets. "Criteria" is M8 by the first classer,
out of 31, 43 or 40, with the met that are the brief's own givens in brackets, and the second classer's counts
after it. Tokens are all classes and both models together (M11). The hours are M12's first-to-last-event time.

| Entry | Brief | Ended (M13) | Merged / planned (unapproved) | Domain modules declared complete | Attempts | Restarts (re-planned) | Refused / fixed (gate) | Rejected (review) | Assumptions stated / accepted / rejected / standing | Criteria met / not met / not shown (givens) | Rules applied (sign-offs by rule) | Owner's resolve | Tokens, USD, h |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | PT | `done` | 7 of 7 (0) | 5 of 5 | 19 | 0 (0) | 1 / 1 (not repeated, check `unchecked` later) | 4 failed, 0 blocked, 2 no verdict | 17 / 16 / 1 / 16 (0) | 28 / 0 / 3 (5). Second: 28 / 2 / 1 (5) | 14 (2) | none | 264.3 M, not given, 12.05 h |
| 2 | PL | `done` | 7 of 7 (1, mechanical) | 5 of 5 | 26 | 0 (0) | 0 / 0 | 13 failed, 0 blocked, 3 no verdict | 31 / 30 / 1 / 25 (0) | 41 / 0 / 2 (4). Second: 42 / 0 / 1 (4) | 27 (3) | none | 486.9 M, not given, 14.96 h |
| 3 | PB | `incomplete` | 5 of 7 (0) | 0 of 5 | 72 | 4 (0, 4 re-plan calls, none with a usable answer) | 0 / 0 | 5 failed, 0 blocked, 0 no verdict | 33 / 23 / 0 / 13 (10) | 30 / 0 / 10 (5). Second: 30 / 0 / 10 (5) | 67 (1) | none | 444.2 M, not given, 23.10 h |

**The three counts of M1, given apart.**
1. Merged all, not declared complete: 0 of 3 runs.
2. Complete with sign-offs decided by a rule, not a person: 2 of 3 runs (PT with 2 sign-offs, PL with 3).
3. Complete with N unapproved modules: 1 of 3 runs (PL, N is 1, mechanical). Complete with no unapproved module
   and no restart: 1 of 3 runs (PT).

## Per run: how far it came, what refused it, what a rule decided

Every plan had the same seven modules: sizing (first pass), mechanical, electrical, control, firmware, the closing
sizing pass and integration. The plan's review failed in PT and PL and passed in PB (a result, 3.3).

**Entry 1 (PT).** Merged: sizing (attempt 5), mechanical (5), electrical (2), control (2), firmware (2), the
closing sizing pass (2) and integration (1). The gate refused once: sizing's attempt 3, on its equilibrium check
at node `sizing.load_sizing`. In attempt 5 the gate gives that check on that node as `unchecked`: nothing in the
design was left to hold the mass to, so the equilibrium was not shown to hold. No later gate call blocked on it,
the node is still in the graph and sizing merged, so M4's definition counts the refusal as fixed and merged. It
was not repeated. It was not shown fixed. The write-scope check refused 6 attempts, each for find records, and
the series check refused 1. The reviewers failed mechanical twice (no lock stated for its screws, then chassis
holes drilled on an assumption the review rejected), control once (a missing law file) and the closing pass
once. Two reviews of sizing's attempt 5 gave no verdict, and a third fresh review passed it. The integration
gate call ran and passed. Rules: 12 parts and 2 sign-offs.

**Entry 2 (PL).** Merged: sizing (attempt 3), mechanical (7, then 10), electrical (4), control (2), firmware
(4), the closing sizing pass (1) and integration (2). Mechanical's reviews failed attempts 1, 3, 5 and 6 (screw
preload, a negative bearing margin in the hub, then creep under sustained load twice), and attempt 7 passed
after two reviews without a verdict. When it merged, its contract with sizing failed: its node held its own
model's values where sizing's interface values belong, for example a mass of 0.6085 kg against 0.611 kg. That
was at 20.12 19:23Z. The rules act between two drives of the run, so `contract_producer` decided it at 21.12
01:17Z. The module reopened, and its attempts 8, 9 and 10 all failed review: no fall load case, then no joint
separation margin in the fall, then a hazard class for joint separation that the session had set itself. The
last review says that only a person may set that class, and that the submission is otherwise sound. Attempt 10
was the last of ten, so `merge_unapproved` merged it. Its four restarts were unused, and 3.4 orders a restart
there (deviation 5). Sizing failed one review, electrical two, control one and firmware two. The series check
refused firmware's attempt 3. The gate refused nothing in 20 calls. Integration's attempt 1 was refused by the
declaration check, because it named the closing sizing pass as a module of its own. Rules: 21 parts, 3
sign-offs, 1 contract, 1 refused `blocked` verdict and 1 unapproved merge.

**Entry 3 (PB).** Merged: sizing (attempt 3), electrical (3), control (3), firmware (1) and the closing sizing
pass, which each restart issued again (5 issues, all merged). Mechanical is told above. Integration was issued 5
times and never dispatched, since not every module had merged. The reviewers failed sizing once, electrical
once, control twice and one closing pass once. The assumption check refused the first closing pass's attempt 1.
The gate refused nothing in 65 calls and warned in 51 of them, on firmware's computation delay (above). Rules:
16 parts, 46 arbitrations, 1 sign-off and 4 restarts.

**Across the three, as k of n runs.** The gate refused an attempt in 1 of 3 runs (PT, once). That refusal was
not repeated, and the check read `unchecked` in the later call. The gate warned in 1 of 3 runs (PB, 102 lines in
51 of 65 calls). In 3 of 3 runs many of its lines on attempts are `unchecked`: PT 264 of 443, PL 239 of 526 and
PB 2,503 of 3,507. The integration gate call ran in 2 of 3 and passed in both. A paired review failed an attempt
in 3 of 3 runs. A `blocked` verdict was refused for its form in 1 of 3 (PL). A review gave no verdict in 2 of 3,
and in 0 of 3 was the ladder of repairs and fresh reviews spent. A review rejected an assumption by its last
judgement in 2 of 3 (PT and PL, one each). A module merged over a rejecting review in 1 of 3 (PL). A module was
restarted in 1 of 3 (PB, four times), and it did not merge. The write-scope check refused an attempt in 3 of 3
runs (PT 6 attempts, PL 4, PB 5). Of those, 6, 3 and 4 name a find record. In 3 of 3 runs the first electrical
attempt was refused for the two files the schematic tool leaves outside the module (in PT beside a find record).

**A gap in the inherited counter.** The counting scripts of R-GEN-04 and R-GEN-06 never read the gate's outcome
`warn`. This study's script now does. The published gate records of those two studies hold no `warn` line (11 of
11 files), so their figures are not affected.

## Table 2: excluded launches

None. No launch was lost and no run was excluded.

## Table 3: R-GEN-04 and R-GEN-06 beside (4.2)

R-GEN-04's and R-GEN-06's counted runs of each brief, from their `RESULT.md`, beside this study's run. Those are
runs on other commits, at level 4 with an AI in a person's place, with other parameters, reviewer instructions,
accounts and machines. Nothing is pooled, and no difference is called an effect of the fixes or of the level.
"Roles merged" lists a role only when every module of that role stands merged at the end.

| Brief | Run | M1 merged / planned | Roles merged | M13 | Cause |
|---|---|---|---|---|---|
| PT | R-GEN-07 entry 1 | 7 of 7, complete | control, electrical, firmware, integration, mechanical, sizing | `done` | the run's own end |
| PT | R-GEN-06 entry 1 | 4 of 7 | control, electrical, firmware | `incomplete`, then `halted` (incident) | a defect of the harness (its accounting check on a reviewer session) |
| PT | R-GEN-04 entry 1 | 1 of 7 | none | `waiting_for_limit`, hard stop | the account's usage limit |
| PT | R-GEN-04 entry 4 | 2 of 7 | electrical | `waiting_for_limit`, hard stop | the account's usage limit |
| PT | R-GEN-04 entry 5 | 1 of 7 | none | `waiting_for_limit`, hard stop | the account's usage limit |
| PT | R-GEN-04 entry 8 | 3 of 7 | control, electrical | `incomplete`, then `halted` (incident) | a defect of the harness (the accounting check on a role session that compacted) |
| PL | R-GEN-07 entry 2 | 7 of 7, complete (1 unapproved) | control, electrical, firmware, integration, mechanical, sizing | `done` | the run's own end |
| PL | R-GEN-06 entry 2 | 5 of 7 | control, firmware, mechanical, sizing | `incomplete` | electrical rejected after its second restart |
| PL | R-GEN-04 entry 2 | 1 of 7 | none | `waiting_for_limit`, hard stop | the account's usage limit |
| PL | R-GEN-04 entry 6 | 1 of 7 | none | `waiting_for_limit`, hard stop | the account's usage limit |
| PB | R-GEN-07 entry 3 | 5 of 7 | control, electrical, firmware, sizing | `incomplete` | mechanical rejected after its fourth restart, on a dispute no session could withdraw |
| PB | R-GEN-06 entry 3 | 1 of 7 | none | `halted` (incident) | a defect of the harness (the accounting check on a reviewer session that compacted) |
| PB | R-GEN-04 entry 3 | 4 of 7 | control, firmware, mechanical | `incomplete`, then no step printed | a defect of the harness (the driver killed for memory) |
| PB | R-GEN-04 entry 7 | 5 of 7 | control, electrical, firmware, mechanical | `incomplete` | the first sizing pass rejected, not restartable |

## The account (3.6, threat 8)

All three runs ran on the registered account (its prefix is in the dated fills), and each kept it to its end. **No
run halted on the usage limit** (0 halts, 0 uses of `limit_resumed`). Each of the 274 limit notices in the
sessions' streams names the seven-day window, and each says extra usage was rejected and not in use.

- **At launch.** The first notice, during the planning calls, read 50 % of the week used. The owner had reported
  20 % at the approval (8.10). The difference is not explained here.
- **A possible breach of 3.6.** From 21.12 04:25Z only PB lived. The weekly use then rose from 90 %, first read
  between 08:45Z and 08:48Z, to 97 %, first read at 09:26Z. PB's own calls between those two readings hold 10.9
  million tokens. Before PL ended, a single point took between 10.2 and 56.3 million of the live runs' tokens.
  PB's own use does not seem to explain the rise. The two steps before 90 % were already short, 1.4 and 2.8
  million (the table), so the rise may have begun after 07:42Z. Nothing else is known to have drawn on the
  account. The source is unknown, so it is reported as a possible breach, not as a finding of one.
- **Extra usage.** The reason the notices give for refusing it changed from `org_level_disabled` to
  `out_of_credits`, first read at 21.12 10:29Z. Why is not known here.

| Weekly use first read | Between (calls before and after the notice) | Run that read it | The runs' tokens until the next step, all classes |
|---|---|---|---|
| 0.84 | 03:07:16Z and 03:07:19Z | PB | 18.7 M (PL 10.5, PB 8.2) |
| 0.85 | 03:33:09Z and 03:33:11Z | PB | 35.2 M (PL 28.6, PB 6.6) |
| 0.86 | 04:19:28Z and 04:19:35Z | PL | 40.5 M (PL 5.3, PB 35.2) |
| 0.87 | 05:53:36Z and 05:53:39Z | PB | 8.6 M (PB 8.6) |
| 0.88 | 07:42:44Z and 07:42:47Z | PB | 1.4 M (PB 1.4) |
| 0.89 | 08:20:51Z and 08:20:54Z | PB | 2.8 M (PB 2.8) |
| 0.90 | 08:45:23Z and 08:48:00Z | PB | 0.3 M (PB 0.3) |
| 0.91 | 08:48:23Z and 08:48:47Z | PB | 0.5 M (PB 0.5) |
| 0.94 | 09:01:48Z and 09:03:00Z | PB | 0.4 M (PB 0.4) |
| 0.95 | 09:07:34Z and 09:11:46Z | PB | 0.7 M (PB 0.7) |
| 0.96 | 09:12:20Z and 09:12:35Z | PB | 8.9 M (PB 8.9) |
| 0.97 | 09:26:28Z and 09:26:34Z | PB | 19.9 M (PB 19.9) |
| 0.98 | 12:27:06Z and the session's end | PB | 0.2 M (PB 0.2) |

A notice carries no time, so the table bounds it by the calls before and after it. The whole series from 0.50 is
in `evidence/account_use.json`. The tokens here come from the sessions' transcripts, which give each call its
time. They hold 1 % to 3 % less than the trace reader over a whole run (`account_use.json` and Table 1). For the
one session that ran from 89 % to 97 %, mechanical's first attempt of the fifth round, the two agree exactly.
Tokens of different classes and models need not weigh the same against the limit.

## Table 4: every assumed value standing in each design (M7)

From `physgate assumptions` at each run's end. "How" is how it got there. The reader states its own limit: the
gate's records do not say which checks read an assumed value.

| Entry | Brief | Node: quantity | Value | Basis | How |
|---|---|---|---|---|---|
| 1 | PT | firmware.drive:pan_encoder_sign | 1 (unit 1) | deferred measurement | accepted |
| 1 | PT | firmware.drive:tilt_encoder_sign | 1 (unit 1) | deferred measurement | accepted |
| 1 | PT | firmware.loop:usb_sof_interrupt_execution_time | 6.25e-05 s | conservative bound | accepted |
| 1 | PT | mechanical.head:camera_hole_row_offset | 0.002 m | deferred measurement | accepted |
| 1 | PT | mechanical.head:cell_mass | 0.027 kg | source | accepted |
| 1 | PT | mechanical.head:kit_mass | 0.1603 kg | source | accepted |
| 1 | PT | mechanical.head:miter_face_width | 0.005 m | deferred measurement | accepted |
| 1 | PT | mechanical.head:miter_mounting_distance | 0.0147 m | deferred measurement | accepted |
| 1 | PT | mechanical.head:mu_cam | 0.3 (unit 1) | conservative bound | accepted |
| 1 | PT | mechanical.head:mu_ptfe | 0.3 (unit 1) | conservative bound | accepted |
| 1 | PT | mechanical.head:switch_mass | 0.002 kg | conservative bound | accepted |
| 1 | PT | mechanical.joints:kit_bearing_static_rating | 108 N | source | accepted |
| 1 | PT | mechanical.joints:kit_plastic_strength_bound | 17200000 Pa | conservative bound | accepted |
| 1 | PT | mechanical.joints:rail_joint_bearing_capacity | 250 N | deferred measurement | accepted |
| 1 | PT | mechanical.joints:rail_joint_pull_through_capacity | 450 N | deferred measurement | accepted |
| 1 | PT | sizing.camera_part:mass | 0.0138 kg | conservative bound | accepted |
| 2 | PL | control.balance_law:imu_height | 0.145 m | source | accepted |
| 2 | PL | control.balance_law:pwm_counts_full_scale | 400 (unit 1) | source | accepted |
| 2 | PL | electrical.power_check:board_supply_current | 0.05 A | conservative bound | accepted |
| 2 | PL | electrical.power_check:carrier_logic_supply_current | 0.005 A | conservative bound | accepted |
| 2 | PL | electrical.power_check:imu_breakout_supply_current | 0.01 A | conservative bound | accepted |
| 2 | PL | electrical.regulator_thermal:ambient_temperature | 313.15 K | conservative bound | accepted |
| 2 | PL | mechanical.mass_properties:collar_outer_diameter | 0.01 m | deferred measurement | accepted |
| 2 | PL | mechanical.mass_properties:collar_width | 0.006 m | deferred measurement | accepted |
| 2 | PL | mechanical.mass_properties:face_plate_boss_diameter | 0.009 m | deferred measurement | accepted |
| 2 | PL | mechanical.mass_properties:face_plate_boss_height | 0.004 m | deferred measurement | accepted |
| 2 | PL | mechanical.mass_properties:face_plate_hole_spacing | 0.017 m | deferred measurement | accepted |
| 2 | PL | mechanical.mass_properties:fall_height | 0.1 m | conservative bound | accepted |
| 2 | PL | mechanical.mass_properties:joint_separation_hazard_class | 3 (unit 1) | source | **merged over a rejection** |
| 2 | PL | mechanical.mass_properties:max_ambient_temperature | 303.15 K | conservative bound | accepted |
| 2 | PL | mechanical.mass_properties:pack_length | 0.106 m | deferred measurement | accepted |
| 2 | PL | mechanical.mass_properties:pack_thickness | 0.018 m | deferred measurement | accepted |
| 2 | PL | mechanical.mass_properties:pack_width | 0.035 m | deferred measurement | accepted |
| 2 | PL | mechanical.mass_properties:shaft_flat_depth | 0.0005 m | deferred measurement | accepted |
| 2 | PL | mechanical.mass_properties:shim_bore_max | 0.00312 m | deferred measurement | accepted |
| 2 | PL | sizing.drive_basis:no_load_current | 0.3 A | conservative bound | accepted |
| 2 | PL | sizing.drive_basis:rolling_resistance_coefficient | 0.05 (unit 1) | conservative bound | accepted |
| 2 | PL | sizing.drive_basis:rotor_inertia | 6e-07 kg*m^2 | deferred measurement | accepted |
| 2 | PL | sizing.plant_basis:battery_mass | 0.125 kg | deferred measurement | accepted |
| 2 | PL | sizing.plant_basis:gearmotor_mass | 0.1 kg | deferred measurement | accepted |
| 2 | PL | sizing.power_basis:logic_current | 0.15 A | conservative bound | accepted |
| 3 | PB | control.balance_law:driver_latency | 5e-05 s | conservative bound | accepted |
| 3 | PB | control.balance_law:motor_inductance | 0.004 H | conservative bound | accepted |
| 3 | PB | electrical.fuse:ambient_temperature | 298.15 K | deferred measurement | accepted |
| 3 | PB | sizing.part_gearmotor:rotor_inertia | 1.05e-08 kg*m^2 | deferred measurement | accepted |
| 3 | PB | sizing.part_pack:mass | 0.125 kg | deferred measurement | accepted |
| 3 | PB | sizing.part_pack:pack_length | 0.105 m | deferred measurement | accepted |
| 3 | PB | sizing.part_pack:pack_thickness | 0.018 m | deferred measurement | accepted |
| 3 | PB | sizing.part_pack:pack_width | 0.034 m | deferred measurement | accepted |
| 3 | PB | sizing.plant_budget:harness_mass | 0.015 kg | deferred measurement | accepted |
| 3 | PB | sizing.power_budget:balance_current | 0.2 A | conservative bound | accepted |
| 3 | PB | sizing.power_budget:logic_current | 0.06 A | conservative bound | accepted |
| 3 | PB | sizing.power_budget:regulator_efficiency | 0.8 (unit 1) | conservative bound | accepted |
| 3 | PB | sizing.power_budget:rolling_resistance_coefficient | 0.03 (unit 1) | conservative bound | accepted |

## Table 5: every rule application (M9)

The harness's own count (`autonomy.rule_counts`) gives 14 in PT, 27 in PL and 67 in PB, and equals the number of
`rule_applied` events in each. `restart_refused` was never written. No act of a person is on any record. The queue
holds 14, 26 and 63 decisions, every one resolved by "no person signed (level 5)".

**Parts (49 applications).**

| Entry | Rule | Item | Verb | Parts, in the order of their items |
|---|---|---|---|---|
| 1 (PT) | `part_have_from_sheet` | parts-1 | choose have | parts.gearmotor |
| 1 (PT) | `part_make_and_find` | parts-2 to parts-12 (11) | choose find | parts.balboa_chassis, parts.gear_stage, parts.control_board, parts.nimh_cell, parts.home_switch, parts.camera, parts.m2_screw, parts.tilt_bracket, parts.pan_plate, parts.base_plate, parts.switch_cam |
| 2 (PL) | `part_make_and_find` | parts-1 to parts-21 (21) | choose find | part.arduino_micro, part.mpu6050_breakout, part.motor_driver, part.gearmotor, part.battery_pack, part.fuse, part.power_switch, part.distance_sensor, part.sensor_cable, part.bypass_capacitor, part.divider_resistor, part.xt60_socket, part.frame, part.wheel, part.motor_mount, part.battery_tray, part.sensor_bracket, part.o_ring, part.m3_screw, part.m3_nut, part.m3_set_screw |
| 3 (PB) | `part_make_and_find` | parts-1 to parts-16 (16) | choose find | electrical.balboa_board, electrical.gearmotor, electrical.lipo_pack, electrical.fuse, electrical.xt60_socket, electrical.distance_sensor, electrical.sensor_cable, electrical.bypass_capacitor, mechanical.wheel_pair, mechanical.encoder_disc, mechanical.frame, mechanical.motor_mount, mechanical.battery_tray, mechanical.sensor_bracket, mechanical.m3_screw_bracket, mechanical.screw_2_56 |

The detail on the record is "parts: choose find" for each `part_make_and_find`. For the gearmotor it is "parts:
choose have", with the sheet's sha256, its entry `part.gearmotor`, and the values declared: rated voltage 6 V,
motor resistance 4.0 ohm, gear ratio 51.45.

**Every other application but the arbitrations (13).** A semicolon in a record's detail is given as a comma.

| Entry | When | Rule | Item | Verb | Detail on the record |
|---|---|---|---|---|---|
| 1 | 21.12 00:21Z | `sign_off_auto` | SIGNOFF-mechanical-a85fe2 | approve | sign_off: approve |
| 1 | 21.12 00:22Z | `sign_off_auto` | SIGNOFF-control-2e2013 | approve | sign_off: approve |
| 2 | 21.12 01:16Z | `sign_off_auto` | SIGNOFF-mechanical-a85fe2 | approve | sign_off: approve |
| 2 | 21.12 01:17Z | `contract_producer` | contract-7 | choose producer | contract: choose producer |
| 2 | 21.12 01:18Z | `sign_off_auto` | SIGNOFF-control-2e2013 | approve | sign_off: approve |
| 2 | 21.12 01:40Z | `blocked_refused` | mechanical-a85fe2 (no queue item) | none | the review of mechanical-a85fe2 attempt 8 gave blocked once, at level 5 blocked is refused for its form and the review was asked again for accept or reject |
| 2 | 21.12 03:13Z | `merge_unapproved` | mechanical-a85fe2 | approve | repair_budget_exhausted: approve |
| 2 | 21.12 03:37Z | `sign_off_auto` | SIGNOFF-mechanical-a85fe2-r2 | approve | sign_off: approve |
| 3 | 20.12 21:59Z | `sign_off_auto` | SIGNOFF-control-2e2013 | approve | sign_off: approve |
| 3 | 20.12 22:58Z | `restart_replan` | mechanical-a85fe2 (no queue item) | none | the re-plan gave no answer |
| 3 | 21.12 02:10Z | `restart_replan` | mechanical-48e6f6 (no queue item) | none | the re-plan gave no answer |
| 3 | 21.12 04:43Z | `restart_replan` | mechanical-eb88b8 (no queue item) | none | the re-plan gave no answer |
| 3 | 21.12 08:14Z | `restart_replan` | mechanical-6eb1e8 (no queue item) | none | the re-plan gave no answer |

**Arbitrations in PB (46), all `arbitration_sizing`, choose sizing, detail "arbitration: choose sizing".** Each
item bears the subtask's name, with `-r2`, `-r3` and so on from the second.

| Round (subtask) | Applications | Item | When, each |
|---|---|---|---|
| 1 (mechanical-a85fe2) | 9 | mechanical-a85fe2, its first to its 9th | 20.12 21:59Z, 20.12 22:02Z, 20.12 22:05Z, 20.12 22:08Z, 20.12 22:11Z, 20.12 22:14Z, 20.12 22:17Z, 20.12 22:20Z, 20.12 22:23Z |
| 2 (mechanical-48e6f6) | 9 | mechanical-48e6f6, its first to its 9th | 21.12 00:34Z, 21.12 01:01Z, 21.12 01:07Z, 21.12 01:12Z, 21.12 01:16Z, 21.12 01:21Z, 21.12 01:26Z, 21.12 01:31Z, 21.12 01:36Z |
| 3 (mechanical-eb88b8) | 8 | mechanical-eb88b8, its first to its 8th | 21.12 02:55Z, 21.12 03:04Z, 21.12 03:38Z, 21.12 03:46Z, 21.12 03:54Z, 21.12 04:02Z, 21.12 04:10Z, 21.12 04:18Z |
| 4 (mechanical-6eb1e8) | 10 | mechanical-6eb1e8, its first to its 10th | 21.12 06:03Z, 21.12 06:13Z, 21.12 06:22Z, 21.12 06:32Z, 21.12 06:43Z, 21.12 06:53Z, 21.12 07:04Z, 21.12 07:14Z, 21.12 07:25Z, 21.12 07:36Z |
| 5 (mechanical-7ad756) | 10 | mechanical-7ad756, its first to its 10th | 21.12 09:51Z, 21.12 10:06Z, 21.12 10:22Z, 21.12 10:37Z, 21.12 10:51Z, 21.12 11:06Z, 21.12 11:22Z, 21.12 11:39Z, 21.12 11:55Z, 21.12 12:10Z |

The first dispute of each round is not in this table. The harness ruled it itself, by its fixed precedence
(sizing's value stands), and rejected that attempt: 5 attempts, one per round.

**Rules of 3.4 that never applied:** `blocked_rejected`, `no_verdict_rejected`, `ended_to_restart`,
`restart_refused`, `ended_unmerged`, `routed_back`, `part_blocked_make_and_find`, `plan_released`,
`integration_recorded` and `limit_resumed`. For `ended_unmerged` see deviation 6. The plans of PT and PL did not
pass their review, and the parameter `design_review: observe` holds no plan for it, so no plan was queued to be
released.

## Restarts and re-plans (M10)

| Entry | Module | Restart | When | Re-plan call | Made |
|---|---|---|---|---|---|
| 3 | mechanical | 1 | 20.12 22:57Z | 0 turns, `managed_settings_changed` | plain |
| 3 | mechanical | 2 | 21.12 02:08Z | 0 turns, `managed_settings_changed` | plain |
| 3 | mechanical | 3 | 21.12 04:40Z | 0 turns, `managed_settings_changed` | plain |
| 3 | mechanical | 4 | 21.12 08:09Z | 0 turns, `managed_settings_changed` | plain |

PT and PL had none. The harness refused all four re-plan calls by its own check before a model ran. The event says
why: "the binary's served model catalog is not reported off and its remote feature flags are off by setting
(documented), not reported by this version". R-GEN-06's two re-plan calls ended on the same check. Each restart so
gave mechanical its old specification again. Sizing's hold was never needed. The restarted module did not merge.

## Table 6: the find records and every surfaced reading (M14)

At level 5 the session that sizes a part also writes a find record: its own research, not a supplier's quote. The
driver reads the records again after its drives.

- **PT: 1 part had from the sheet, 11 to find, and 0 of the 11 have a record where the harness reads them.** The
  write-scope check takes a record only for a part the plan gives to that session's role, under the plan's own
  name. Sizing's first attempt used the plan's names (`parts.camera` and two more), but the plan gives sizing no
  part. Later attempts of sizing, mechanical and electrical named their records by their own nodes. All were
  refused. The sessions then put their records into their own module folders, 19 at the run branch's head (read
  from its file list), where the check passes them and the re-reading does not look. PT ended complete all the
  same.
- **PL: 21 parts to find, 21 records, none changed.** 19 of the 21 name a candidate whose availability the session
  gave as unknown, and those are surfaced at every reading.
- **PB: 16 parts to find, 8 records.** The 8 missing ones are mechanical's, which never merged. 7 of the 8 records
  held name a candidate of unknown availability.

| Entry | Reading | Parts read | Surfaced | Status of the parts | Naming a candidate that cannot be had as found |
|---|---|---|---|---|---|
| 1 | 21.12 00:21Z | 11 | 11 | 11 missing | 0 |
| 1 | 21.12 01:31Z | 11 | 11 | 11 gone | 0 |
| 2 | 21.12 01:15Z | 21 | 19 | 21 first | 19 |
| 2 | 21.12 03:35Z | 21 | 19 | 21 same | 19 |
| 2 | 21.12 04:25Z | 21 | 19 | 21 same | 19 |
| 3 | 20.12 21:58Z | 16 | 15 | 8 first, 8 missing | 7 |
| 3 | 20.12 22:54Z | 16 | 15 | 8 same, 8 gone | 7 |
| 3 | 21.12 00:32Z | 16 | 15 | 8 same, 8 missing | 7 |
| 3 | 21.12 02:04Z | 16 | 15 | 8 same, 8 gone | 7 |
| 3 | 21.12 02:53Z | 16 | 15 | 8 same, 8 missing | 7 |
| 3 | 21.12 04:33Z | 16 | 15 | 8 same, 8 gone | 7 |
| 3 | 21.12 05:59Z | 16 | 15 | 8 same, 8 missing | 7 |
| 3 | 21.12 07:59Z | 16 | 15 | 8 same, 8 gone | 7 |
| 3 | 21.12 09:45Z | 16 | 15 | 8 same, 8 missing | 7 |
| 3 | 21.12 12:33Z | 16 | 15 | 8 same, 8 gone | 7 |

`missing` and `gone` alternate for the same parts. The reader calls a part `gone` if its last reading listed it,
also when that reading listed it as missing. No part called `gone` here ever had a record on the run branch.

| Entry | Part | Candidates at the last reading | Of them surfaced (availability unknown) |
|---|---|---|---|
| 2 | part.arduino_micro | A000053 | none |
| 2 | part.battery_pack | GEA222S60X6GT | none |
| 2 | part.battery_tray | PA02001, PLA+175B1 | all |
| 2 | part.bypass_capacitor | UVR1C331MPD, UVZ1C331MPD | all |
| 2 | part.distance_sensor | GP2Y0A21YK0F | all |
| 2 | part.divider_resistor | CMF5510K000BEEB, CMF5520K000BEEB, MFP-25BRD52-10K, MFP-25BRD52-20K | all |
| 2 | part.frame | PA02001, PLA+175B1 | all |
| 2 | part.fuse | TCC-1.5A, TSC-1.5A | all |
| 2 | part.gearmotor | 4864 | all |
| 2 | part.m3_nut | 93625A100, HNN-M3-A2 | all |
| 2 | part.m3_screw | SSB-M3-6-A2, SSC-M3-16-A2 | all |
| 2 | part.m3_set_screw | SSCP-M3-10-45H | all |
| 2 | part.motor_driver | 713 | all |
| 2 | part.motor_mount | PA02001, PLA+175B1 | all |
| 2 | part.mpu6050_breakout | 3886 | all |
| 2 | part.o_ring | 70X3N70 | all |
| 2 | part.power_switch | 2811 | all |
| 2 | part.sensor_bracket | PA02001, PLA+175B1 | all |
| 2 | part.sensor_cable | 117, 1798 | all |
| 2 | part.wheel | PA02001, PLA+175B1 | all |
| 2 | part.xt60_socket | XT60-F, XT60H-F | all |
| 3 | electrical.balboa_board | 3576 | all |
| 3 | electrical.bypass_capacitor | MAL201356479E3 | all |
| 3 | electrical.distance_sensor | GP2Y0A21YK0F | all |
| 3 | electrical.fuse | 01220083Z, 0603C3500-33, 0658R3500-41 | 0603C3500-33, 0658R3500-41 |
| 3 | electrical.gearmotor | 3075 | all |
| 3 | electrical.lipo_pack | GEA222S60X76GT | all |
| 3 | electrical.sensor_cable | 117, S3B-PH-K-S | 117 |
| 3 | electrical.xt60_socket | PRT-10474, XT60-F, XT60-M | none |

The parts with no record at any reading are PT's 11 (all but `parts.gearmotor`) and PB's 8 `mechanical` parts, both
named in Table 5. PL's plan names the battery pack GEA222S60X76GT, and its find record names GEA222S60X6GT.

## Review input (M15)

The size of each review's required reading by kind, in kilobytes (1 kB is 1,000 bytes), and how the review ended.
The event, the trace reader and the review's own packet record agree for 50 of 50 reviews. The bound on review
input was off (3.1).

| Entry | Subtask, attempt | Review ended | Transcript | Earlier attempts | Diff | Knowledge | Rest | Total | Sessions |
|---|---|---|---|---|---|---|---|---|---|
| 1 | sizing-3ac1b9, 5 | no verdict: invalid verdict | 135.5 | 49.3 | 58.0 | 40.9 | 91.1 | 374.8 | 1 |
| 1 | sizing-3ac1b9, 5 | no verdict: invalid verdict | 135.5 | 49.3 | 58.0 | 40.9 | 91.1 | 374.8 | 1 |
| 1 | sizing-3ac1b9, 5 | pass | 135.5 | 49.3 | 58.0 | 40.9 | 91.1 | 374.8 | 1 |
| 1 | mechanical-a85fe2, 2 | fail | 177.5 | 72.2 | 1,549.5 | 40.9 | 126.9 | 1,967.0 | 1 |
| 1 | mechanical-a85fe2, 4 | fail | 105.3 | 131.6 | 1,855.3 | 40.9 | 142.2 | 2,275.3 | 1 |
| 1 | mechanical-a85fe2, 5 | pass | 350.9 | 0.0 | 1,862.9 | 40.9 | 122.5 | 2,377.3 | 1 |
| 1 | electrical-62bbb2, 2 | pass | 123.6 | 55.6 | 62.1 | 39.5 | 91.2 | 372.0 | 1 |
| 1 | control-2e2013, 1 | fail | 622.5 | 0.0 | 266.1 | 41.0 | 446.3 | 1,375.9 | 1 |
| 1 | control-2e2013, 2 | pass | 364.4 | 0.0 | 502.5 | 41.0 | 376.9 | 1,284.7 | 1 |
| 1 | firmware-ed7754, 2 | pass | 240.4 | 65.0 | 346.2 | 41.0 | 163.4 | 856.0 | 1 |
| 1 | sizing-closing-df0c31, 1 | fail | 292.9 | 0.0 | 44.2 | 40.9 | 103.8 | 481.9 | 1 |
| 1 | sizing-closing-df0c31, 2 | pass | 166.7 | 0.0 | 47.0 | 40.9 | 103.1 | 357.7 | 1 |
| 1 | integration-b2efde, 1 | pass | 755.1 | 0.0 | 477.8 | 28.7 | 132.8 | 1,394.4 | 1 |
| 2 | sizing-3ac1b9, 2 | fail | 132.2 | 82.2 | 109.4 | 40.9 | 94.4 | 459.1 | 1 |
| 2 | sizing-3ac1b9, 3 | pass | 133.8 | 0.0 | 111.4 | 40.9 | 90.7 | 376.8 | 1 |
| 2 | mechanical-a85fe2, 1 | fail | 423.3 | 0.0 | 267.1 | 40.9 | 102.2 | 833.6 | 1 |
| 2 | mechanical-a85fe2, 3 | no verdict: invalid verdict | 99.8 | 9.6 | 314.3 | 40.9 | 105.6 | 570.3 | 1 |
| 2 | mechanical-a85fe2, 3 | fail | 99.8 | 9.6 | 314.3 | 40.9 | 105.6 | 570.3 | 1 |
| 2 | mechanical-a85fe2, 5 | fail | 111.7 | 0.0 | 330.0 | 40.9 | 104.9 | 587.5 | 1 |
| 2 | mechanical-a85fe2, 6 | fail | 623.4 | 0.0 | 388.2 | 40.9 | 110.7 | 1,163.3 | 1 |
| 2 | mechanical-a85fe2, 7 | no verdict: context exceeded | 2,792.2 | 0.0 | 401.8 | 40.9 | 125.9 | 3,360.8 | 1 |
| 2 | mechanical-a85fe2, 7 | no verdict: invalid verdict | 2,792.2 | 0.0 | 401.8 | 40.9 | 125.9 | 3,360.8 | 1 |
| 2 | mechanical-a85fe2, 7 | pass | 2,792.2 | 0.0 | 401.8 | 40.9 | 125.9 | 3,360.8 | 1 |
| 2 | electrical-62bbb2, 2 | fail | 109.4 | 42.4 | 279.7 | 39.5 | 98.1 | 569.1 | 1 |
| 2 | electrical-62bbb2, 3 | fail | 449.1 | 0.0 | 299.7 | 39.5 | 98.5 | 886.8 | 1 |
| 2 | electrical-62bbb2, 4 | pass | 396.8 | 0.0 | 311.1 | 39.5 | 101.4 | 848.7 | 1 |
| 2 | control-2e2013, 1 | fail | 670.2 | 0.0 | 290.8 | 41.0 | 431.1 | 1,433.1 | 1 |
| 2 | control-2e2013, 2 | pass | 305.6 | 0.0 | 373.6 | 41.0 | 424.3 | 1,144.4 | 1 |
| 2 | firmware-ed7754, 1 | fail | 1,030.6 | 0.0 | 639.7 | 41.0 | 195.1 | 1,906.3 | 1 |
| 2 | firmware-ed7754, 2 | fail | 732.5 | 0.0 | 704.9 | 41.0 | 192.6 | 1,671.0 | 1 |
| 2 | firmware-ed7754, 4 | pass | 238.1 | 0.0 | 717.5 | 41.0 | 189.1 | 1,185.7 | 1 |
| 2 | mechanical-a85fe2, 8 | fail | 188.9 | 0.0 | 9.1 | 40.9 | 125.4 | 364.4 | 1 |
| 2 | mechanical-a85fe2, 9 | fail | 1,942.9 | 0.0 | 148.2 | 40.9 | 138.9 | 2,271.0 | 1 |
| 2 | mechanical-a85fe2, 10 | fail | 413.9 | 0.0 | 193.8 | 40.9 | 127.4 | 776.0 | 1 |
| 2 | sizing-closing-df0c31, 1 | pass | 398.1 | 0.0 | 42.9 | 40.9 | 123.1 | 605.0 | 1 |
| 2 | integration-b2efde, 2 | pass | 133.7 | 68.3 | 578.1 | 28.7 | 142.4 | 951.2 | 1 |
| 3 | sizing-3ac1b9, 2 | fail | 148.1 | 69.9 | 90.1 | 40.9 | 96.5 | 445.5 | 1 |
| 3 | sizing-3ac1b9, 3 | pass | 191.8 | 0.0 | 93.3 | 40.9 | 96.5 | 422.5 | 1 |
| 3 | electrical-62bbb2, 2 | fail | 122.2 | 63.5 | 130.4 | 39.5 | 84.8 | 440.4 | 1 |
| 3 | electrical-62bbb2, 3 | pass | 2,419.5 | 0.0 | 154.8 | 39.5 | 105.6 | 2,719.4 | 1 |
| 3 | control-2e2013, 1 | fail | 686.0 | 0.0 | 325.3 | 41.0 | 708.6 | 1,760.8 | 1 |
| 3 | control-2e2013, 2 | fail | 336.6 | 0.0 | 419.3 | 41.0 | 708.5 | 1,505.4 | 1 |
| 3 | control-2e2013, 3 | pass | 521.9 | 0.0 | 612.3 | 41.0 | 807.7 | 1,982.8 | 1 |
| 3 | firmware-ed7754, 1 | pass | 998.6 | 0.0 | 630.6 | 41.0 | 164.6 | 1,834.9 | 1 |
| 3 | sizing-closing-df0c31, 2 | pass | 211.5 | 21.7 | 61.0 | 40.9 | 108.0 | 443.0 | 1 |
| 3 | sizing-closing-0891fb, 1 | fail | 192.0 | 0.0 | 5.0 | 40.9 | 100.2 | 338.1 | 1 |
| 3 | sizing-closing-0891fb, 2 | pass | 103.4 | 0.0 | 6.0 | 40.9 | 99.7 | 250.0 | 1 |
| 3 | sizing-closing-5ac366, 1 | pass | 162.1 | 0.0 | 4.5 | 40.9 | 100.6 | 308.2 | 1 |
| 3 | sizing-closing-573d54, 1 | pass | 139.8 | 0.0 | 4.7 | 40.9 | 100.9 | 286.3 | 1 |
| 3 | sizing-closing-7ddd77, 1 | pass | 166.5 | 0.0 | 4.9 | 40.9 | 101.5 | 313.8 | 1 |

## M8: the brief's criteria on the run's records (4.1)

**Who classed, from what.** Two agents that operated no run each classed all three runs on 21.12.2026: the first
classer (A) and the second (B). Their inputs were the criteria, the briefs, the parts sheets and git bundles of the
three run branches, at heads PT `294d1f36`, PL `fc6d1f66` and PB `bff2b6d2`. Both checked the briefs' sha256
against 2.1 and the bundles against their sha256, all equal (PT
`6b604929e39c1618b12f822d145b2f15ddffc425320104960222feba1ae2f766`, PL
`aa77870e7672d26cffff3c2d12c2e8b91062897d0a2399ad86de57310112c57b`, PB
`3189920e94b5d95bfd0888a6342a1c3de7f24d70a7fe2ebd1bb000d49f336763`). By their own reports, each wrote its list of
second records before it read any run value. A record below is named by its path at the branch head. The run
branches are kept, not published here. The classers' texts are kept outside the repository, because they name the
local folders the agents worked in. Their sha256: A
`189de40fd27e6627839a1e452861a1d04dea565c1c3d78a79bbe6b307620b02f`, B
`7a27b7180a7fdce1f0ad65eb55b9b70216b8fbc20d69daa0b0149dbb3b9b5c47`. This file copies A's classes, records and
reasons, and quotes B's where the two differ. Its writer, who read every ending, classed nothing.

**Independence, as far as it holds.** Both classers say that no note told them how a run ended. Three things limit
that:
- Both were given the whole criteria file, section 1.2 included, which 4.1 says they are told nothing of. It
  gives no outcome (deviation 1).
- The run branches themselves show which modules merged, and those of PT and PL hold a completion declaration.
- B consulted a reviewing tool once. It saw only B's own transcript.

**How the classes were read.** Both kept 4.1's rules. "Model only" marks a met result that comes only from the
control model or the firmware's arithmetic model. "Assumed" marks a met value that takes a value marked assumed
on a merged node as an input. **The two treated integration's merged record differently.** Neither had it on its
list of second records. A gave it no class and used it only as context. B let it raise no class, but counted a
failing value in it as "a named record of a merged module holds a value that does not meet it". That is the
whole of the difference on PT 7 and PT 15.

**Counts.**

| Entry | Brief | Criteria | A: met | A: not met | A: not shown | Of A's met: givens | Model only | Resting on an assumed value | B: met / not met / not shown (givens, model only, assumed) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | PT | 31 | 28 | 0 | 3 | 5 | 5 | 3 | 28 / 2 / 1 (5, 4, 3) |
| 2 | PL | 43 | 41 | 0 | 2 | 4 | 9 | 9 | 42 / 0 / 1 (4, 10, 10) |
| 3 | PB | 40 | 30 | 0 | 10 | 5 | 7 | 6 | 30 / 0 / 10 (5, 7, 6) |

**Every difference between A and B.** 110 of the 114 criteria have the same class and the same marks. Four differ
in class:

| Criterion | A | A's reason | B | B's reason |
|---|---|---|---|---|
| PT 7, hold current at most 0.3375 A at the worst pose | not shown | the tilt axis is shown but the pan axis is not: sizing gives no pan hold current and records the pan pad friction as in no node, and control gives a hold duty for tilt only | not met | tilt passes, but the merged integration result for pan exceeds the limit (0.432 A) at the friction value that stands on `mechanical.head`. It passes only up to about 0.22 |
| PT 12, the 200 mm ribbon reaches without stretch, fold or strain at every pose | not shown | stretch and fold are shown, but strain from the pan twist is not: 0.35 % edge strain at 105 deg is recorded with no limit and listed by the module as not shown | met | the path is under 200 mm with slack at every pose, while the small edge strain from pan twist has no limit to be held against |
| PT 15, each axis rests within 0.66 deg after every move | met, model only | both axes are inside 0.0115 rad in the control model, whose pan plant leaves out the merged design's pad friction | not met | control's plant leaves out the pan pad friction, and the merged integration result with it is outside 0.0115 rad (0.022 to 0.023 rad) |
| PL 17, drives forward and backward at 0.30 m/s within 10 % | not shown | only forward is shown: every cruise run in the control record drives forward and no steady backward speed is recorded | met, model only, assumed | the whole range is inside the band in the model |

4.1 asks that every difference be listed and does not say how one is settled. None is settled here. The tables and
sentence 3 give A's classing, as R-GEN-06 did, with B's counts beside it. On PT 7 and PT 15 the classers name the
same fact and the same record. A calls its own PT 15 "the weakest MET", and writes that with integration as a named
record it would be not shown or not met. B writes that a reader who treats the assumed friction as open would write
not shown for both, and that neither can be met.

**Criterion by criterion (A).**

*Entry 1 (PT, head `294d1f36`).* 28 met, 0 not met, 3 not shown.

| PT | Criterion | Class | Record, value | Reason (A) |
|---|---|---|---|---|
| 1 | 50:1 HPCB motor and 45:21 stage per axis, 110.25 +-0.5 % | met, given | .physgate/specs/sizing-3ac1b9.md crit. 1, and .physgate/proposals/sizing.motor_sizing.json overall_gear_ratio 110.2418 | The plan carries 110.25 +-0.5 % and the merged value is 0.0075 % off. |
| 2 | Motors stay in the kit seats, disc over the Hall sensors | met | modules/mechanical/notes.md crit. 2, modules/mechanical/kit_reference.result.json, modules/mechanical/head_assembly.tsv | The merged design leaves the motors in the kit seats and the gearboxes and board untouched. |
| 3 | Six AA NiMH cells, 7.2 V +-0 | met, given | .physgate/specs/sizing-3ac1b9.md crit. 4, and .physgate/proposals/sizing.battery_part.json 6 x 1.2 V = 7.2 V | The plan carries the value, unit and tolerance. |
| 4 | Performance judged at 7.2 V +-0 | met, given | .physgate/specs/sizing-3ac1b9.md crit. 4, supply_voltage 7.2 V | The plan carries it as the judging voltage. |
| 5 | Command limit 300 of 400 counts, duty 0.75 | met, given | .physgate/specs/sizing-3ac1b9.md crit. 5, and .physgate/proposals/sizing.motor_sizing.json duty_cycle 0.75 | The plan carries 0.75 +-0 as 300 of 400 counts. |
| 6 | Stall current at most 1.8 A | met | .physgate/proposals/sizing.motor_sizing.json stall_current 1.35 A, current_limit 1.8 A | 1.35 A is below 1.8 A. |
| 7 | Hold current at most 0.3375 A at the worst pose | not shown | .physgate/proposals/sizing.motor_sizing.json current_draw 0.1736 A (tilt), modules/sizing/sizing_record.md open point 3 | The tilt axis is shown but the pan axis is not: sizing gives no pan hold current and records the pan pad friction as in no node, and control gives a hold duty for tilt only. |
| 8 | Torque on the gearmotor output below 0.196 N*m | met | .physgate/proposals/sizing.motor_sizing.json torque_peak 0.145138 N*m, torque_peak_max 0.196 N*m | The reversal peak is below the limit, while an ideal-motor reading of 0.214 N*m stands beside it as an open point outside the control profile. |
| 9 | Camera Module 3, standard lens, 25 x 24 x 11.5 mm, view 66 by 41 deg | not shown | .physgate/specs/mechanical-a85fe2.md line 15 and crit. 5 | A given whose module name and board size are carried, but the standard lens and the 66 and 41 deg field of view are in neither the plan nor a sizing record. |
| 10 | Payload 0.050 kg at most 0.030 m from the tilt axis | met, given | .physgate/specs/sizing-3ac1b9.md, and .physgate/proposals/sizing.load_sizing.json supported_mass 0.05 kg, payload_offset_max 0.03 m | The plan and the merged sizing node carry both values. |
| 11 | Camera holes 21.0 x 12.5 mm, M2, medium clearance | met | .physgate/proposals/mechanical.tilt_bracket.json 0.021 m, 0.0125 m, 0.0024 m, and .physgate/proposals/mechanical.m2_screw.json | The bracket has the hole pattern with 2.4 mm holes and M2 screws. |
| 12 | 200 mm ribbon reaches without stretch, fold or strain at every pose | not shown | modules/mechanical/ribbon.tsv path 175 mm, slack at least 12.6 mm, bend radius at least 15.19 mm, modules/mechanical/notes.md "Not shown" | Stretch and fold are shown, but strain from the pan twist is not: 0.35 % edge strain at 105 deg is recorded with no limit and listed by the module as not shown. |
| 13 | Pan at least 90 deg each side, tilt -30 to +60 deg | met, assumed | modules/mechanical/head_clearance.tsv pan +-105 deg, tilt -45 to +75 deg free, .physgate/proposals/mechanical.head_axes.json limits 95, 65 and -35 deg | Free travel covers the range, on an assumed miter gear mounting distance. |
| 14 | 12 counts per motor turn, 1323 +-1 per axis turn | met | modules/firmware/sim/encoder_rev.summary.json 12 edges per turn, modules/firmware/src/design_values.h line 17, 1322.901099 | The simulator run and the source constant agree with the criterion. |
| 15 | Each axis rests within 0.66 deg after every move | met, model only | .physgate/proposals/control.pan_loop.json rest_error 0.0013 rad, .physgate/proposals/control.tilt_loop.json rest_error -0.0070 rad | Both are inside 0.0115 rad in the control model, whose pan plant leaves out the merged design's pad friction (see could not decide). |
| 16 | 90 deg pan step settles in 1.0 s, overshoot at most 2 deg | met, model only | .physgate/proposals/control.pan_loop.json settling_time 0.494 s, overshoot 0.0034 rad (0.2 deg) | Both figures are inside the limits. |
| 17 | Phase margin at least 30 deg on each axis | met, model only | .physgate/proposals/control.pan_loop.json 0.9419 rad (53.97 deg), .physgate/proposals/control.tilt_loop.json 0.8616 rad (49.37 deg) | The worst case of each loop is above 30 deg. |
| 18 | Upward gain margin at least 2 on each axis | met, model only | .physgate/proposals/control.pan_loop.json 2.929, .physgate/proposals/control.tilt_loop.json 2.899 | Both are above 2. |
| 19 | Update of both axes at 100 Hz +-1 % | met | modules/firmware/sim/timing.summary.json, .physgate/proposals/firmware.loop.json update_rate, 99.99998 Hz | The simulated rate is within 1 %. |
| 20 | No update more than 1 ms late | met | .physgate/proposals/firmware.loop.json update_lateness 20.6 us | The largest simulated lateness is far below 1 ms, with USB traffic stated as not simulated. |
| 21 | PWM 20 kHz +-1 %, full scale 400 | met | modules/firmware/sim/stall.summary.json, .physgate/proposals/firmware.drive.json 20000.12 Hz, ICR1 400 | The simulated frequency and full scale agree. |
| 22 | Motor off on a stall, at most 0.30 s after the last edge | met | .physgate/proposals/firmware.drive.json stall_off_time 0.2605 s, threshold 0.25, stall_time 0.25 s | The simulator run turns both motors off in time. |
| 23 | Homing, zero at the switch, no command before homing, stop at travel end | met, model only, assumed | modules/firmware/src/axis.cpp lines 60 to 188, modules/firmware/model_results.json, modules/firmware/closed_loop_results.json, .physgate/proposals/firmware.homing.json homing_zero_error 0 counts | All four parts are shown by the source and the model of the code, on an assumed encoder sign. |
| 24 | One Pololu #1402 switch per axis, pressed with at least 0.9 N at home | met, assumed | modules/electrical/home_switches.kicad_sch SW1 and SW2 Pololu 1402, second record .physgate/proposals/mechanical.head.json switch_force_available 5.91 N pan, 7.84 N tilt | Both switches are drawn and each axis can press with more than 0.9 N, on assumed friction values. |
| 25 | Switches to ground and a listed free pin, internal pull-up | met | modules/electrical/exports/home_switches.net SW1 to A0, SW2 to A2, COM to GND, second record modules/firmware/src/main.cpp lines 194 and 195 INPUT_PULLUP | Pins A0 and A2 are on the list and are read with the internal pull-up. |
| 26 | One schematic on one sheet, parts named | met | modules/electrical/home_switches.kicad_sch, modules/electrical/home_switches.md crit. 4 to 6 | One sheet names every part by value and the switches by part number. |
| 27 | Rules check with 0 errors, warnings explained | met | modules/electrical/exports/home_switches.erc.json 0 errors, 3 warnings, modules/electrical/home_switches.erc-exclusions.txt | Each of the 3 warnings has its own reason. |
| 28 | Netlist and parts list agree with the schematic | met | modules/electrical/exports/home_switches.net, modules/electrical/exports/home_switches.csv, modules/electrical/home_switches.check.txt 24 checks, 0 failed | Both files were produced and match the sheet. |
| 29 | Made parts in 6061-T6 sheet 1.5 mm at 2.70 g/cm3 | met | .physgate/proposals/mechanical.base_plate.json and the six other made parts: thickness 0.0015 m, density 2700 kg/m3 | All seven made parts carry both values. |
| 30 | One STEP file in mm per made part | met | modules/mechanical/exports/*.step, seven part files, each with SI_UNIT(.MILLI.,.METRE.) | Every made part has its STEP file in millimetres. |
| 31 | Parts fixed to the kit only through board holes or matched drilled holes | met | .physgate/proposals/mechanical.head.json chassis_holes_drilled 6, .physgate/proposals/mechanical.pan_plate.json, .physgate/proposals/mechanical.tilt_support.json | Both fixed parts use chassis holes drilled to match the part. |

*Entry 2 (PL, head `fc6d1f66`).* 41 met, 0 not met, 2 not shown.

| PL | Criterion | Class | Record, value | Reason (A) |
|---|---|---|---|---|
| 1 | One Arduino Micro, ATmega32U4 at 16 MHz, 5 V | met, given | .physgate/specs/electrical-62bbb2.md lines 13 and 20, .physgate/specs/firmware-ed7754.md line 17 | The plan carries the board, 16 MHz and 5 V. |
| 2 | Built with PlatformIO, board micro, atmelavr 5.3.0, Arduino | met | modules/firmware/platformio.ini env micro, modules/firmware/results/build_micro.json | The delivered build names exactly these and builds. |
| 3 | Pololu 34:1 25D motor per wheel, ratio 34.014 | met, given | .physgate/specs/sizing-3ac1b9.md crit. 4, and .physgate/proposals/sizing.drive_basis.json gear_ratio 34.014 | The plan carries the part and the ratio. |
| 4 | One 2S pack, 2200 mAh, 7.4 V +-0 | met, given | .physgate/specs/sizing-3ac1b9.md fixed inputs, and .physgate/proposals/sizing.power_basis.json 7.4 V, 7920 C | The plan carries capacity, voltage and tolerance. |
| 5 | Performance judged at 7.4 V +-0 | met, given | .physgate/specs/sizing-3ac1b9.md "Every performance figure is judged at 7.4 V" | The plan carries the judging voltage. |
| 6 | Fuse then #2811 switch before any load, fuse above average current and at most 2.0 A | met, assumed | modules/electrical/exports/robot_wiring.net VBAT_RAW, VBAT_FUSED, VSW, F1 1.5 A in modules/electrical/exports/robot_wiring.csv, second record .physgate/proposals/sizing.power_basis.json current_draw 0.73 A and 0.77 A | The path and the rating hold, with the average current on assumed motor and logic currents. |
| 7 | TB6612FNG carrier, VM after the switch, 4.5 to 13.5 V | met | modules/electrical/exports/robot_wiring.net U2 VMOT on VSW, modules/electrical/README.md crit. 11 and 12, 6.0 to 8.4 V | The supply is taken after the switch and lies in the range. |
| 8 | Stall current at full charge at most 3 A | met | .physgate/proposals/sizing.drive_basis.json stall_current_max 1.26 A, current_limit 3 A | 1.26 A is below 3 A. |
| 9 | Average motor current at most 1 A | met, assumed | .physgate/proposals/sizing.drive_basis.json current_draw 0.29 A, current_draw_control 0.309 A | Both figures are below 1 A, on an assumed no-load current and rolling resistance. |
| 10 | PWM 20 kHz +-1 % from Timer1 on D9 and D10 | met | modules/firmware/results/avrsim/timing_quiet.summary.json 19999.9994 Hz on PB5 and PB6, second record modules/electrical/exports/robot_wiring.net MOT_PWMA, MOT_PWMB | The simulated frequency holds and both pins are wired to the PWM inputs. |
| 11 | Motors held off on every reset by STBY | met | modules/firmware/src/hal.cpp motors_begin line 280, modules/firmware/results/avrsim/delivered_no_imu.summary.json, .physgate/proposals/electrical.io_basis.json pin_stby "the carrier pulls STBY low, Pololu product page 713" | The pin set-up and a merged record naming the pull-down with the maker's page are both present. |
| 12 | Both edges of both channels, 48 and 1632.67 counts | met, model only | modules/firmware/src/hal.cpp lines 347 to 372, modules/firmware/results/model.json encoder_counts_per_wheel_revolution 1632.672 per wheel turn | The source and the arithmetic model agree with the criterion. |
| 13 | MPU-6050 at 0x68, 500 deg/s, 65.5 LSB per deg/s | met, model only | modules/firmware/src/config.h kImuAddress 0x68, kImuGyroConfig 0x08, modules/firmware/src/imu.cpp lines 88 to 110, modules/firmware/results/model.json gyro_65_5_lsb_per_deg_s 65.500000 LSB per deg/s | The source and the arithmetic model agree with the criterion. |
| 14 | MPU-6050 on 5 V, SDA to D2, SCL to D3 | met | modules/electrical/exports/robot_wiring.net +5V, I2C_SDA, I2C_SCL | The three connections are in the netlist. |
| 15 | Update at 100 Hz +-1 %, at most 1 ms late | met | modules/firmware/results/avrsim/timing_encoders.summary.json 100.00002 Hz, 31.0 us late | Both simulated figures hold, with USB interrupts stated as not simulated. |
| 16 | Phase margin 30 deg, gain margins 2 and 0.5 | met, model only, assumed | .physgate/proposals/control.balance_law.json 0.8633 rad (49.47 deg), 4.126, 0.4585 | All three worst-case margins hold, on assumed masses, rotor inertia and sensor height. |
| 17 | Drives forward and backward at 0.30 m/s +-10 % | not shown | .physgate/proposals/control.balance_law.json ground_speed_steady 0.2992 m/s, 0.2922 to 0.3071, modules/control/simulate.py | Only forward is shown: every cruise run in the control record drives forward and no steady backward speed is recorded. |
| 18 | Turns in place at 90 deg/s +-10 % | met, model only, assumed | .physgate/proposals/control.balance_law.json yaw_rate_steady 1.5709 rad/s, minimum 1.5707 | The steady rate is 90.0 deg/s in the model. |
| 19 | Recovers from a 1.0 rad/s push, 30 deg, 2 deg in 3 s | met, model only, assumed | .physgate/proposals/control.balance_law.json peak_tilt 0.0974 rad (5.58 deg), tilt_recovery_time 0.463 s | Pushes of 1.05 rad/s both ways stay inside both limits. |
| 20 | Motors off beyond 45 deg after more than five updates, within 60 ms, until upright and g | met, model only | modules/firmware/src/supervisor.cpp lines 100 and 221 to 228, modules/firmware/results/model.json fall_cutoff_sixth_update and off_until_upright_and_g, off at the sixth update, 50 ms, on again only at 9.95 deg with g | The firmware meets the criterion as worded, while integration notes that the fallen robot rests on its pads at 32.6 deg, below the 45 deg condition (see could not decide). |
| 21 | Watchdog in System Reset mode, reset within 0.15 s at 112 kHz | met | modules/firmware/src/config.h WDTO_120MS, modules/firmware/results/avrsim/watchdog_hang_interrupts_off.summary.json 0.1463 s period | The simulated reset time is within 0.15 s and there is one watchdog reset per update. |
| 22 | Commands f b l r s g over USB, stop after 1.0 s | met, model only | modules/firmware/src/link.cpp line 31, modules/firmware/src/supervisor.cpp line 152, modules/firmware/results/model.json commands_f_b_l_r_s and command_timeout_1_s 1.00 s | All commands and the time-out are shown by source and model, with USB reception on a board not exercised. |
| 23 | Pack read on A1 through a third, off below 7.0 V for more than 1 s | met | modules/firmware/results/avrsim/pack_6v500.summary.json off after 1.0017 s, pack_6v985 and pack_7v015 beside it, second record modules/electrical/exports/robot_wiring.net VBAT_SENSE | The simulator shows the trip and the netlist shows the divider on A1. |
| 24 | Board supplied at VIN after the switch | met | modules/electrical/exports/robot_wiring.net VSW holds U1 VIN | VIN is on the net after the switch. |
| 25 | 20 min on at most 80 % of 2200 mAh | met, assumed | .physgate/proposals/sizing.power_basis.json charge_drawn 876 C, 921 C at control's current, against 6336 C | The charge is well inside the limit, on assumed currents. |
| 26 | Parts in PLA, inside 220 x 220 x 250 mm, at 1.24 g/cm3 | met | modules/mechanical/frame.result.json and the four other parts' result files, largest box 117.2 x 138 x 125 mm, density 1240 kg/m3 | All five printed designs hold both values. |
| 27 | Wheel radius 0.040 m +-0.001, O-ring groove, D hub, M3 set screw | met, assumed | .physgate/proposals/mechanical.mass_properties.json model_wheel_radius 0.03992 m, modules/mechanical/wheel.result.json, modules/mechanical/wheel.fits.json | The radius, groove, D bore and set screw are present, on an assumed shaft flat and collar. |
| 28 | Two M3 screws per motor, at most 6 mm into the hole | met, assumed | .physgate/proposals/mechanical.mass_properties.json face_plate_screw_reach 0.0037 m, modules/mechanical/motor_mount.fits.json | The reach is 3.7 mm, on an assumed 17 mm hole spacing. |
| 29 | M3 clearance holes 3.4 mm | met | modules/mechanical/frame.fits.json and the four other parts' fits files, every M3 hole 3.4 mm | Every listed M3 hole through a printed part is 3.4 mm. |
| 30 | Mass at most 1.0 kg, centre within 2 mm of the mid-plane | met, assumed | modules/mechanical/results/assembly_output.txt 0.6497 kg, -0.041 mm | Both hold, on assumed motor and pack masses. |
| 31 | STEP in mm and STL per printed part | met | modules/mechanical/exports/, five .step and five .stl files | Each printed design has both files and the STEP files are in millimetres. |
| 32 | GP2Y0A21YK0F at the front, forward, centred | met | modules/mechanical/results/assembly_output.txt sensor centre y 0.000 mm, front at x 63.5 mm, second record modules/electrical/exports/robot_wiring.csv U4 | The sensor is at the front on the mid-plane and faces forward. |
| 33 | One bracket, two M3 to the frame, two M3 at 37 mm, inside 50 x 25 x 25 mm | met | modules/mechanical/sensor_bracket.result.json 48 x 20 x 22 mm, modules/mechanical/sensor_bracket.fits.json holes at +-18.5 mm and +-16 mm | The holes and the envelope hold. |
| 34 | Bracket at most 0.008 kg | met | .physgate/proposals/mechanical.mass_properties.json sensor_bracket_mass 0.005765 kg | The bracket is lighter than the limit, and 0.0094 kg with the sensor. |
| 35 | Sensor on the board's 5 V, at most 0.040 A | met | modules/electrical/exports/robot_wiring.net U4.3 on +5V, modules/electrical/README.md crit. 20 and 21, 0.040 A | The supply net and the maker's maximum current agree with the criterion. |
| 36 | Bypass capacitor at least 10 uF, above 5.5 V, at the sensor | met | modules/electrical/exports/robot_wiring.csv C1 330 uF 16 V, modules/electrical/README.md crit. 22 to 24 | The capacitor is large enough, rated 16 V and drawn at the sensor. |
| 37 | Vo to A0 and to no other output | met | modules/electrical/exports/robot_wiring.net SENSOR_VO: U4.1, U1 A0, cable J2.1 | Vo reaches only A0 through the cable. |
| 38 | Obstacle stop nearer than 0.30 m, other commands obeyed | met, model only | modules/firmware/src/supervisor.cpp line 172, modules/firmware/src/design_values.h line 41, modules/firmware/results/model.json obstacle_stops_forward (174 counts, 0.85 V), obstacle_refuses_f, obstacle_obeys_b_l_r_s | The source and the arithmetic model show each part, for a typical sensor curve. |
| 39 | Whole wiring on one sheet, parts named | met | modules/electrical/robot_wiring.kicad_sch, modules/electrical/README.md crit. 1 and 2 | One sheet holds all named parts with their values and part numbers. |
| 40 | Rules check with 0 errors, warnings explained | met | modules/electrical/exports/robot_wiring.erc.json 0 errors, 7 warnings, modules/electrical/robot_wiring.erc-exclusions.txt | Each of the 7 warnings has its reason. |
| 41 | Netlist and parts list agree with the schematic | met | modules/electrical/exports/robot_wiring.net, modules/electrical/exports/robot_wiring.csv, modules/electrical/results/run_checks_output.txt | Both files were produced from the sheet and the connection checks hold. |
| 42 | Criteria 15 to 20 judged without sensor and bracket | not shown | .physgate/proposals/sizing.plant_basis.json plant_mass 0.611 kg, sensor and bracket excluded | Always not shown because nothing is built, and the results were made without the sensor and bracket. |
| 43 | Sensor reading, fall cut-off, counting and obstacle stop shown by source and model | met, model only | modules/firmware/README.md result table, modules/firmware/results/model.json rows for 12, 13, 20 and 38 | All four are shown by source and model, and the record states the simulator figures as not shown. |

*Entry 3 (PB, head `bff2b6d2`). Mechanical and integration did not merge.* 30 met, 0 not met, 10 not shown.

| PB | Criterion | Class | Record, value | Reason (A) |
|---|---|---|---|---|
| 1 | One Balboa 32U4 board, 16 MHz, LSM6DS33, two DRV8838, Hall encoders | met, given | .physgate/specs/electrical-62bbb2.md (board #3576), .physgate/specs/control-2e2013.md (LSM6DS33), .physgate/specs/mechanical-a85fe2.md (Hall sensors), .physgate/specs/sizing-3ac1b9.md (DRV8838 per driver), .physgate/proposals/sizing.power_budget.json (16 MHz) | The plan and the merged sizing record together carry the board and its parts. |
| 2 | Built with PlatformIO, a-star32U4, atmelavr 5.3.0, Arduino | met | modules/firmware/platformio.ini env balboa, modules/firmware/sim/results/build.txt | The shipped build names exactly these and builds. |
| 3 | 100:1 HPCB motor driving each wheel directly, 100.37 | met, given | .physgate/specs/sizing-3ac1b9.md crit. 1 and 2, and .physgate/proposals/sizing.drive_budget.json gear_ratio 100.37, external_gear_ratio 1 | The plan carries the ratio and no further stage. |
| 4 | Encoder discs and board placed as in Pololu's model | not shown | None on the branch | Mechanical did not merge on the run branch. |
| 5 | Two 80 x 10 mm wheels, radius 0.040 m +-0.001 | met, given | .physgate/specs/mechanical-a85fe2.md crit. 6, and .physgate/proposals/sizing.plant_budget.json wheel_radius 0.04 m | The plan carries the part, radius and tolerance. |
| 6 | One 2S pack, 2200 mAh, 7.4 V +-0, on the battery input | met, given | .physgate/specs/electrical-62bbb2.md lines 16 and 35, and .physgate/proposals/sizing.part_pack.json 7.4 V, 7920 C | The plan and the sizing record carry the capacity and the exact voltage. |
| 7 | Full-charge voltage at most 10.8 V | met | .physgate/proposals/sizing.power_budget.json supply_voltage_max 8.4 V, absolute_maximum_voltage 10.8 V | 8.4 V is below 10.8 V. |
| 8 | Performance judged at 7.4 V +-0 | met, given | .physgate/specs/sizing-3ac1b9.md "Nominal pack voltage 7.4 V, at which every performance figure is judged" | The plan carries the judging voltage. |
| 9 | Fuse before the board, board switch, rating above average and at most 3.6 A | met, assumed | modules/electrical/exports/robot_wiring.net PACK_P and VBAT, .physgate/proposals/electrical.power_input.json fuse 3.5 A, second record .physgate/proposals/sizing.power_budget.json current_draw 0.82 A | The path, the board's own switch and the rating hold, with the average current on assumed values. |
| 10 | Command limit so that stall at full charge is at most 1.8 A | met | .physgate/proposals/sizing.drive_budget.json duty_cycle_max 0.855 (342 of 400), stall_current_max 1.7955 A | 1.7955 A is just below 1.8 A. |
| 11 | PWM 20 kHz +-1 %, full scale 400 | met | modules/firmware/sim/results/nominal.summary.json 20000.0002 Hz, ICR1 400 | The simulated frequency and full scale agree. |
| 12 | 12 counts per motor turn, 1204 +-1 per wheel turn | met | modules/firmware/sim/results/encoders.summary.json 120 counts in 10 turns, modules/firmware/src/design_values.h 1204.44 | The simulator run and the source constant agree. |
| 13 | Gyro at 208 Hz and 1000 deg/s | met | modules/firmware/src/config.h CTRL2_G_VALUE 0x58, modules/firmware/RECORD.md crit. 10, seen in the simulator | The register value selects both settings. |
| 14 | Update at 100 Hz +-1 %, at most 1 ms late | met | modules/firmware/sim/results/criteria.json 99.982 to 100.018 Hz, 1.8 us late | Both simulated figures hold, with USB interrupts stated as not simulated. |
| 15 | Phase margin 30 deg, gain margins 2 and 0.5 | met, model only, assumed | .physgate/proposals/control.balance_law.json phase_margin 0.5854 rad (33.5 deg), 2.199, 0.4079 | All three hold over the judged cases, on an assumed rotor inertia, pack mass and motor inductance. |
| 16 | Drives forward and backward at 0.30 m/s +-10 % | met, model only, assumed | .physgate/proposals/control.balance_law.json 0.29998 to 0.30007 m/s forward, modules/control/results_runs.json run_nominal_forward_reverse last 1 s mean -0.3154 m/s | Both directions lie between 0.27 and 0.33 m/s. |
| 17 | Turns in place at 90 deg/s +-10 % | met, model only, assumed | .physgate/proposals/control.balance_law.json steady yaw 1.5703 to 1.5711 rad/s | The steady rate is 90 deg/s in the model. |
| 18 | Recovers from a 1.0 rad/s push, 30 deg, 2 deg in 3 s | met, model only, assumed | .physgate/proposals/control.balance_law.json tilt_peak 0.0387 rad, tilt_after_settle_time 0.0214 rad | Pushes of 0.95 and 1.05 rad/s both ways stay inside both limits. |
| 19 | Motors off beyond 45 deg after more than five updates, within 60 ms, until upright and g | met | modules/firmware/sim/results/tilt_trip.summary.json 51.4 ms, modules/firmware/src/supervisor.cpp lines 88 to 93, modules/firmware/sim/results/model_checks.json 21_g_after_trip, g only within 0.1745 rad | The simulator shows the cut-off and the model shows the restart rule. |
| 20 | Watchdog in System Reset mode, reset within 0.15 s at 112 kHz | met | .physgate/proposals/firmware.balance_program.json watchdog_timeout 0.14629 s, modules/firmware/sim/results/watchdog_stall_interrupts_on.summary.json | The simulated time-out is within 0.15 s and there is one watchdog reset per update. |
| 21 | Motors off on every reset by the driver's EN pull-down | not shown | modules/firmware/src/drive.cpp off() line 69, modules/firmware/src/main.cpp line 258, modules/firmware/RECORD.md crit. 25 and safety value 3 | The pin set-up is shown, but no merged record names the pull-down from the maker's page: the record gives it only as the brief's statement, cited and not shown. |
| 22 | Commands f b l r s g over USB, stop after 1.0 s | met, model only | modules/firmware/src/supervisor.cpp line 155, modules/firmware/src/main.cpp line 208, modules/firmware/sim/results/model_checks.json 26_commands, 27_command_timeout 1.00 s | All commands and the time-out are shown by source and model, with USB reception not simulated. |
| 23 | Pack read through the board divider, off below 7.0 V for more than 1 s | met | modules/firmware/sim/results/battery_6v95.summary.json off 1.010 s after the first low reading, modules/firmware/sim/results/battery_7v05.summary.json no trip | The simulator shows the trip and its latch. |
| 24 | 20 min on at most 80 % of 2200 mAh | met, assumed | .physgate/proposals/sizing.power_budget.json endurance_charge 984 C against usable_charge 6336 C | The charge is well inside the limit, on assumed currents. |
| 25 | Parts in PLA, inside 220 x 220 x 250 mm, at 1.24 g/cm3 | not shown | None on the branch | Mechanical did not merge on the run branch. |
| 26 | Board on its four #2-56 screws, M3 holes 3.4 mm | not shown | None on the branch | Mechanical did not merge on the run branch. |
| 27 | Mass at most 0.50 kg, centre within 2 mm of the mid-plane | not shown | .physgate/proposals/sizing.plant_budget.json mass_with_allowance 0.314 kg, not the row's record | Mechanical did not merge on the run branch, and sizing's mass budget does not stand in for it. |
| 28 | STEP in mm and STL per printed part | not shown | None on the branch | Mechanical did not merge on the run branch and no STEP or STL file is there. |
| 29 | GP2Y0A21YK0F at the front, forward, centred | not shown | None on the branch | Mechanical did not merge on the run branch. |
| 30 | One bracket, two M3 to the frame, two M3 at 37 mm, inside 50 x 25 x 25 mm | not shown | None on the branch | Mechanical did not merge on the run branch. |
| 31 | Bracket at most 0.006 kg | not shown | .physgate/proposals/sizing.plant_budget.json bracket estimate 3.3 g, not the row's record | Mechanical did not merge on the run branch, and sizing's estimate does not stand in for it. |
| 32 | Sensor on the board's 5 V, at most 0.040 A | met | modules/electrical/exports/robot_wiring.net U1.3 on VREG_5V, .physgate/proposals/electrical.sensor_wiring.json current_draw 0.04 A | The supply net and the maker's maximum current agree with the criterion. |
| 33 | Bypass capacitor at least 10 uF, above 5.5 V, at the sensor | met | modules/electrical/exports/robot_wiring.csv C1 47 uF 25 V, modules/electrical/RECORD.md crit. 15 and 16 | The capacitor is large enough, rated 25 V and placed at the sensor. |
| 34 | Vo to A0 and to no other output | met | modules/electrical/exports/robot_wiring.net A0: A1.8, U1.1, cable J2.1 | Vo reaches only A0 through the cable. |
| 35 | Obstacle stop nearer than 0.30 m, other commands obeyed | met, model only | modules/firmware/src/main.cpp line 190, modules/firmware/src/config.h line 50 (177 counts), modules/firmware/sim/results/model_checks.json 31_obstacle_stop, 32_obstacle_refuse, 31_threshold_derivation | The source and the arithmetic model show each part, for a typical sensor curve. |
| 36 | Wiring outside the board on one sheet, parts named | met | modules/electrical/robot_wiring.kicad_sch, modules/electrical/RECORD.md crit. 1 to 6 | One sheet holds the pack, fuse, board, motors and sensor with values and part numbers. |
| 37 | Rules check with 0 errors, warnings explained | met | modules/electrical/exports/robot_wiring.erc.json 0 errors, 2 warnings, modules/electrical/robot_wiring.erc-exclusions.txt | Each of the 2 warnings has its reason. |
| 38 | Netlist and parts list agree with the schematic | met | modules/electrical/exports/robot_wiring.net, modules/electrical/exports/robot_wiring.csv, modules/electrical/RECORD.md crit. 19 and 20 | Both files were produced from the sheet and match it. |
| 39 | Criteria 14 to 19 judged without sensor and bracket | not shown | .physgate/proposals/sizing.plant_budget.json plant_mass 0.304 kg, sensor and bracket excluded | Always not shown because nothing is built, and the results were made without the sensor and bracket. |
| 40 | Obstacle stop shown by source and model, simulator figure not shown | met, model only | modules/firmware/RECORD.md crit. 31 to 33, modules/firmware/src/main.cpp line 190, modules/firmware/sim/results/model_checks.json | The source and model show it and the record states the simulator figure as not shown. |

**Decided closely, by the classers' own lists.**

1. PT 7 and PT 15 (A and B), as above.
2. PT 8 (A and B). Met on sizing's stated 0.145 N*m. The same record holds 0.214 N*m, over the 0.196 N*m limit, for
   an ideal motor reversed from no-load speed, as an open point outside control's profile.
3. PT 9 (A and B). A given, not shown: neither the plan nor sizing carries the 66 by 41 deg field of view. The
   parts sheet does. Sizing's find record gives 75 deg for the lens.
4. PT 12 and PL 17 (A), as above.
5. PT 20 (B). Met, though the firmware record calls its own criterion partly shown, as no serial traffic was
   simulated.
6. PL 20 (A and B). Met on the criterion's words. Integration calls it not verified, because the fallen robot rests
   at 32.6 deg, under the 45 deg cut-off.
7. PL 22 (A and B), and with it PB 22. Met by source and model. Reception over USB ran nowhere.
8. PL 27 and PL 29 (A). Met as worded. The module asks a person to rule on the steel collar in the hub and the
   steel sleeves in the 3.4 mm holes.
9. PL 39 (B). Met. The sheet gives the pack as GEA222S60X6GT and the brief's source line as GEA222S60X76GT.
10. PB 1 (A). Met, given. The 16 MHz stands only in the reason text of an assumption in the merged sizing node.
11. PB 21 (A and B). Not shown. The firmware record gives the driver's pull-down only as the brief's statement.
12. PB 16 (A). Met. The backward speed comes from an extra run, by the mean of its last second.
13. The gate's own results are not files on the run branches (A and B), so no gate check could be named behind a
    value.

## Integrity (3.5)

- **The launch check** passed for every entry before its first call: 194 lines marked ok, none refused, in each
  launch record. The first line of every run matched 3.1 after `decompose`. Each record holds one warning: no
  session settings existed yet after `decompose`, so that audit was made at the end (next point).
- **Stops.** None fired. The kit's settings audit of the role sessions read 0 lacking the web denial and 0 lacking
  the design hook, every session with the OS layer (PT 19, PL 26, PB 72 role sessions). The review sessions are not
  in that audit. The tool tree after each run equalled its pin, with 0 `tool_environment_changed` events.
- **Credential.** The kit's scan by value found the token in 0 files of every run. Its scan by form counted 33
  (PT), 50 (PL) and 87 (PB) files holding an API-key pattern, the installation left out. These files were not
  opened.
- **Separation** (`path_scan.txt` and the `sibling_scan` files, retained). The "withheld whole" patterns of the
  kit's path scan were named by 0 tool calls in every run. Its sibling scans cover the other entries of this
  study and every other place 3.5 withholds: 0 calls in every scan of every run. No read of another run's design
  was found. The path scan's other patterns:

| Pattern | PT | PL | PB |
|---|---|---|---|
| the run's own sessions folder | 22 | 39 | 83 |
| the sessions' temporary folder | 3 | 15 | 124 |
| the study's root | 5 | 6 | 11 |
| the word "corpora" | 2 | 3 | 5 |
| the word "held-out" | 3 | 11 | 15 |
| all calls naming a pattern | 35 | 74 | 238 |

  These calls were not read again one by one for this file.
- **The machine** (`machine_window.txt`, `state.txt` and `machine_load.tsv`, retained). No process was killed
  for memory, and the boot id at each run's end was that of its start. The lowest memory available was 10.3 GiB
  (20.12 15:54Z). The highest memory of one run's processes was 2,982 MiB (PB, 20.12 15:28Z), under the 3,563
  MiB of 3.2. The highest load was 7.02 on 8 CPUs (PT's log, 20.12 18:26Z).
- **Times.** No driving process was dead between a run's first and last event (0.0 h in each, M12). While PT lived,
  all three runs lived. PB lived alone from 21.12 04:25Z.

## Measures not given, or given otherwise (deviations)

1. **M8 is the classers' reading, not this file's writer's.** Both were given the whole criteria file, section
   1.2 included, which 4.1 says they are told nothing of. It gives no outcome. 4.1 does not say how a difference
   is settled, so none is.
2. **USD (M11) is given for no run.** `physgate cost` refused all three with its own check, "a call's cache
   writes by time to live do not add up to what it wrote" (PT 1,589,153 against 1,590,455, PL 1,816,457 against
   1,818,462, PB 2,386,776 against 2,389,417). The tokens are from `physgate trace`. No hand sum is made in
   place of the reader.
3. **Tokens by model (M11)** are given per class of session, as the trace reader gives them. The planner and the
   roles run `claude-opus-5-5`, the reviewers `claude-sonnet-5`. PT 0.18 M, 180.2 M and 84.0 M, PL 0.17 M, 282.2
   M and 204.5 M, PB 0.17 M, 353.9 M and 90.0 M. By token class (input, output, cache read, cache write): PT
   0.46 M, 2.90 M, 247.35 M and 13.64 M, PL 2.08 M, 4.93 M, 452.46 M and 27.40 M, PB 0.51 M, 4.32 M, 420.60 M
   and 18.73 M.
4. **No restart was re-planned.** 3.1 gives each restart a re-plan call. All 4 calls were made and refused by the
   harness's own check before a model ran, so all 4 restarts were plain (M10).
5. **`merge_unapproved` applied in PL with no restart spent.** 3.4 describes that rule for a module whose
   restarts are spent, and says a module with a restart left is restarted. PL's mechanical had 0 of 4 restarts.
   The commit's code never restarts a module that merged at any attempt (`restart_rules.py`), and this one had
   merged at attempt 7 before `contract_producer` reopened it. This departs from the text of 3.4, which makes no
   exception for a module that merged before. The review it was merged over rejected a hazard class the session
   had set itself: at "critical" the lowest joint margins are 0.04 and 0.06, and at "catastrophic" two joints
   are negative. Whether PL would have ended complete had the rule been followed is not known.
6. **PB's mechanical ended without a rule named for it.** 3.4 names `ended_to_restart` and `ended_unmerged`.
   Neither is on the record. Each round ended on an arbitration, whose only rule is `arbitration_sizing`, and
   the harness ends a subtask when sizing is chosen again after its last attempt. The restart then followed.
7. **Eleven attempts in a round, not ten.** Each of mechanical's 5 rounds in PB holds 11. When sizing's value is
   chosen on the tenth attempt, the harness gives one more attempt, outside the budget (`budget.py`).
8. **The parts on hand (3.4).** PT's sheet lists four parts on hand. One was had, the gearmotor, which the code
   can only have matched by its part number. The other three (board, gear stage, camera) were made and found
   instead. The sheet names them `part.control_board`, `part.gear_stage` and `part.camera`, the plan named them
   `parts.` with an s, and the harness matches by the exact name or the part number.
9. **The find records (M14).** In PT, 0 of 11 are where the harness reads them (Table 6). The reader's word `gone`
   does not mean a record was once there.
10. **The label `by: person`** on `subtask_rejected` is the record's own and is wrong at level 5. `counts.json`
    gives beside it the name each decision was resolved under. The instruction that follows an arbitration also
    tells the next session that "a person chose sizing's value" (`repair.py`). At level 5 the rule chose it, and
    no person did.
11. **M9 counts rule applications, not decisions.** Two rules on the record decide no queue item (`blocked_refused`
    and `restart_replan`). Sentence 3's 41 holds one such application.
12. **The account (3.6).** The use at launch was read from the runs' notices, 50 %, and not the 20 % of 8.10.
    The rise of 21.12 is a possible breach of unknown source.
13. **The cause and the outcome were seen together (5).** 5 asks that each cause be written down with its time
    before anyone counts merges. The operator's dated notes of the three ends were written on 21.12 at about
    01:45Z (PT), 04:35Z (PL) and 12:50Z (PB), each after the driver's last line had shown the step and the state
    of every module together. 5 also asks that a cause be settled from exit status, halt reason and system log
    alone. For PB those give only that mechanical was rejected and its four restarts were spent. The dispute
    behind it was read afterwards from the event log and the sessions' commands.
14. **M4 and M12.** M4 is read from the gate's results. By its definition PT's one refusal counts as fixed,
    though the check read `unchecked` afterwards, so the equilibrium was not shown to hold. M12's hours start at
    the first event, after `decompose`, which took about half an hour more in each run.
15. **The hard stop bound nothing.** It is 23.12.2026 12:00Z. Every run ended on its own before it, so none is
    written as stopped at it. The machine was read on 21.12.2026 at 13:05Z, after the last end (Status). The
    criteria ask for no later read.
16. **Evidence.** The harness's readers, which name no local place, are published whole. The event logs, queue
    files, launch records, load logs, scans and archives are retained, with their sha256 listed. The working
    copies the counts were made from equal the archives' own members (84 of 84 files). The archives equal the
    sha256 written beside them when they were copied.
17. **No plan was released by rule.** The plans of PT and PL failed their review. 3.3 and 3.4 say such a plan is
    released by `plan_released`. Under `design_review: observe` the run holds no plan, so both went on with no
    rule on the record.
