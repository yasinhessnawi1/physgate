Final after 16.12.2026 18:00Z

# R-GEN-04: whole design runs of three mechatronic systems on one commit (result)

> Git-tracked and public. `ARCH-nnn` and experiment IDs only. Read with `CRITERIA.md` beside it, which is
> frozen. Every count below is per run or "k of n". No rate, average or test is given (CRITERIA 1).

**Status:** written on 15.12.2026, before the hard stop of 16.12.2026 18:00Z. No run of the study is alive.
Entries 3, 7 and 8 have ended. Entries 1, 2, 4, 5 and 6 are halted on the account's usage limit, which resets
on 18.12.2026 at 22:00Z, after the hard stop, so the harness will not resume them before it. They are written
here as they stand at the hard stop. The file is final once the hard stop has passed with nothing changed.
The criteria classing of 4.1 (M8) is not in this version: it is owed by an agent that did not operate any run
(see "Not yet in this file").

**Run commit:** `9a45d81098df174d41f7b88e4500987de143a8f1` (the registering commit, 3.1), the same for all
eight counted runs. Claude Code 2.1.301, the listed build, on both machines. No harness code, knowledge text
or brief changed between the first and the last counted run.

**Evidence:** `evidence/entry-N/` holds, for each entry, the harness's own readers as the launch kit wrote
them at the run's last stop (`ledger.txt` from `physgate ledger`, `gate_events.jsonl` from `physgate
gate-events`, `assumptions.jsonl` from `physgate assumptions`, `trace.json` from `physgate trace`, `cost.json`
from `physgate cost`), byte-equal to the files on the machines (sha256 compared on the machine and on the
copy, 40 of 40 equal), and `counts.json`, the output of `count_measures.py` (the counting script of 4, which
reads `events.jsonl` with the harness's own event reader at the run commit). `evidence/SHA256SUMS` lists the
published files. `evidence/RETAINED_SHA256.txt` gives the sha256 of the records kept on the machines because
they name local places, run users or the machine: the event logs, the queue files and queue lists, the launch
records and the scans' outputs. How each run stopped, the account moves and the operator's slips are in the
dated fill `fills/15.12.2026-ends-halts-and-account-moves.json`.

## The headline (7.2)

**Sentence 1.** None of the 8 whole runs ended complete, although a failed module could be restarted twice.
They merged 1 to 5 of their 7 planned modules and stopped at: the account's usage limit (entries 1, 2, 4, 5
and 6, halted on 13.12 and not resumable before the hard stop), a defect of the harness's driver, which needs
more memory than the machine has to read one session's 1.0 GB stream (entry 3, electrical not merged), a
rejected first sizing pass that the harness cannot restart (entry 7), and a defect of the harness's
accounting check on a session that compacted (entry 8, mechanical and firmware not merged).

**Sentence 2.** The 4 runs of the pan-tilt brief did not end the same way: entry 1 stopped at the hard stop
with no role merged, entry 4 stopped at the hard stop with electrical merged, entry 5 stopped at the hard stop
with no role merged, and entry 8 ended on the harness's accounting check with control and electrical merged.

**Sentence 3.** In the 8 unfinished designs, 1 to 24 assumed values that only a model reviewed still stand,
[pending 4.1] of the brief's criteria are shown met on the records and [pending 4.1] are not shown, and an AI
took all 130 decisions in a person's place.

Beside sentence 2: entries 1 and 5 ended the same way by 4.2's definition, and three of the four pan-tilt runs
were stopped by the account's limit, not by anything inside the run. Nothing was built. "Merged" means merged
on the run's records.

## How each run ended, cause first (CRITERIA 5, M13)

Each final cause was written down from exit status, halt reason and system log, with its time, before the
outcome after it was read (the dated fill gives each with its time). For entries 3 and 8 the run had already
ended `incomplete` once, and its merges at that end were read, before the restarts that 3.4 orders. The cause
of each final stop was settled before anything after the restart was read. "Last printed step" is the
harness's own `step` in the last output of `run` or `resume` that printed one (M13).

| Entry | Brief | Cause, settled first | When | Row of 5 | Outcome |
|---|---|---|---|---|---|
| 1 | PT | the account's usage limit (seven_day, resets 18.12 22:00Z), on control's review | halted 13.12 15:07:36Z, last printed step `waiting_for_limit` | the account's limit | stopped at the hard stop, not finished |
| 2 | PL | the account's usage limit, on control's role session | halted 13.12 15:04:35Z, last printed step `waiting_for_limit` | the account's limit | stopped at the hard stop, not finished |
| 3 | PB | a defect of the harness: after the run ended `incomplete` at 14.12 02:16:36Z (electrical's fix not accepted) and electrical's first restart, the kernel killed the harness's driver for memory twice at the same point, each time while it read the finished restart session's 1.0 GB stream (08:10:43Z and 08:32:52Z). The PC's 7 GB for WSL2 is the registered size | ended 14.12 08:32:52Z. Last printed step `incomplete` (02:16:36Z). The two resumes after the restart printed none | a defect of the harness | counted, not complete, cause named |
| 4 | PT | the account's usage limit, on control's role session (attempt 3) | halted 13.12 21:05:52Z, last printed step `waiting_for_limit` | the account's limit | stopped at the hard stop, not finished |
| 5 | PT | the account's usage limit, on mechanical's role session (attempt 1) | halted 13.12 21:06:11Z, last printed step `waiting_for_limit` | the account's limit | stopped at the hard stop, not finished |
| 6 | PL | the account's usage limit, on electrical's role session (attempt 4) | halted 13.12 21:05:00Z, last printed step `waiting_for_limit` | the account's limit | stopped at the hard stop, not finished |
| 7 | PB | the first sizing pass ended rejected (its fix, attempt 2, not accepted by its review, 14.12 08:48:54Z). The harness does not restart a sizing pass, so 3.4's restart rule had nothing to restart. The run printed `incomplete` with no open item | ended 14.12 19:06:24Z, last printed step `incomplete` | (the run's own end) | counted, not complete, cause named |
| 8 | PT | a defect of the harness: the accounting check refused a role session that had compacted once (the binary's totals hold the compaction call, which the stream's messages do not). Resume 7 stopped on it at 15.12 06:43:15Z, resume 8 met it again and halted on an incident at 06:50:41Z. At the run commit no command resolves that incident | ended 15.12 06:50:41Z. Last printed step `incomplete` (03:46:24Z). After the restarts resume 7 printed the accounting error and resume 8 "the run halted for incident" (`halted`, reason `incident`) | a defect of the harness (and a halt on an incident with no resolve) | counted, not complete, cause named |

The defect of entry 8 is fixed on master by #326, after the run ended and outside the run commit. No counted
run used the fix. The defect of entry 3 is not fixed.

All 8 entries launched, each once, and each started a role session after its plan (5: the launch counts),
so n is 8. No launch was excluded or made again (Table 2). No entry was left unlaunched.

## Table 1: one row per counted run (7.1)

"Rejected (review)" gives the paired reviews that failed, were blocked, or gave no verdict. "Assumptions" is
stated / accepted / rejected / standing, with those not judged in brackets. "Decisions" counts every decision a
person (here an AI) took, with the merges a decision let through in brackets. Tokens are all classes and both
models together (M11), the hours are M12's first-to-last-event time.

| Entry | Brief | Machine (runs beside) | Ended (M13) | Merged / planned | Attempts | Restarts (re-planned) | Refused / fixed (gate) | Rejected (review) | Assumptions | Criteria met / not met / not shown (givens) | Decisions (merges let through) | Tokens, USD, h |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | PT | server (pilot, entry 2) | `waiting_for_limit` (usage limit), not finished at the hard stop | 1 of 7 | 7 | 0 (0) | 0 / 0 | 2 failed, 1 blocked, 2 no verdict | 1 / 1 / 0 / 1 | pending | 10 (0) | 76.1 M, not given, 3.42 h |
| 2 | PL | server (pilot, entry 1) | `waiting_for_limit` (usage limit), not finished at the hard stop | 1 of 7 | 5 | 0 (0) | 0 / 0 | 0 failed, 0 blocked, 2 no verdict | 18 / 14 / 0 / 14 (4) | pending | 19 (0) | 48.8 M, not given, 3.31 h |
| 3 | PB | PC (none) | `incomplete`, then after a restart no step printed: the driver killed twice for memory, harness defect | 4 of 7 (5 before the restart re-issued the closing sizing pass) | 19 | 1 (0) | 0 / 0 | 6 failed, 1 blocked, 1 no verdict | 19 / 19 / 0 / 16 | pending | 24 (0) | 288.5 M, not given, 18.18 h |
| 4 | PT | server (pilot, entries 5 and 6) | `waiting_for_limit` (usage limit), not finished at the hard stop | 2 of 7 | 12 | 0 (0) | 1 / 1 | 4 failed, 1 blocked, 2 no verdict | 5 / 1 / 0 / 1 (4) | pending | 13 (1) | 119.4 M, not given, 5.37 h |
| 5 | PT | server (pilot, entries 4 and 6) | `waiting_for_limit` (usage limit), not finished at the hard stop | 1 of 7 | 3 | 0 (0) | 0 / 0 | 1 failed, 0 blocked, 0 no verdict | 1 / 1 / 0 / 1 | pending | 9 (0) | 36.5 M, not given, 5.35 h |
| 6 | PL | server (entries 4 and 5) | `waiting_for_limit` (usage limit), not finished at the hard stop | 1 of 7 | 7 | 0 (0) | 0 / 0 | 3 failed, 0 blocked, 1 no verdict | 17 / 15 / 0 / 13 (2) | pending | 19 (0) | 118.7 M, not given, 3.28 h |
| 7 | PB | server (entry 8) | `incomplete`: first sizing pass rejected, not restartable | 5 of 7 | 18 | 0 (0) | 0 / 0 | 9 failed, 2 blocked, 1 no verdict | 34 / 34 / 0 / 24 | pending | 22 (0) | 314.7 M, not given, 11.74 h |
| 8 | PT | server (entry 7) | `incomplete`, then after two restarts `halted` (incident): harness defect | 3 of 7 (4 before the restarts re-issued the closing sizing pass) | 17 | 2 (0) | 0 / 0 | 9 failed, 2 blocked, 0 no verdict | 17 / 17 / 0 / 5 | pending | 14 (0) | 530.1 M, not given, 23.47 h |

Attempts count every attempt of every subtask, successors included, from the ledger reader's
`attempt_count` (M2). The pilot is in no row (2.4).

## Per run: how far it came, what refused it, what stands, what a person decided

Module names are the plan's: sizing (first pass), mechanical, electrical, control, firmware, the closing
sizing pass, integration. Every plan had these seven, one module each, so every role had at least one module.

**Entry 1 (PT, server).** Came to: sizing merged at attempt 2. Mechanical had 2 attempts, electrical 2,
control 1. Stopped by: the account's limit, on control's first review. The gate refused nothing (6 calls).
The reviewers failed sizing once and mechanical once, blocked mechanical once, and gave no verdict on
electrical once (a check the session's trajectory showed switched off was not answered) and on control once
(the review ended on the usage limit). The plan's review failed (a result, 3.3). Standing: 1 assumed value
(an external gear stage's efficiency, 0.8, accepted). Decided: 10 parts. Two items were still open at the
halt (mechanical's and electrical's) and were never decided.

**Entry 2 (PL, server).** Came to: sizing merged at attempt 1. Mechanical had 1 attempt, electrical 2, control
1. Stopped by: the account's limit, on control's first role session. The gate refused nothing (3 calls). The
reviewers passed sizing and gave no verdict on mechanical and on electrical (invalid verdicts). The plan's
review passed. Standing: 14 assumed values, all accepted, all in sizing. Decided: 19 parts. One parts decision
departs from the fixed reading: the board was declared without its stated 13 g although the plan listed mass
(the operator's omission, in the fill). Two items were open at the halt.

**Entry 3 (PB, PC).** Came to: sizing (attempt 1), control (attempt 2), firmware (attempt 3), mechanical
(attempt 5) and the closing sizing pass (attempt 1) merged. Electrical spent 6 attempts (5 and one fix a
person ordered) and ended rejected at 02:16:36Z on 14.12, its last review failing on ES-5 (C1's datasheet
not retrieved) and naming a 3.71 A coincident worst case against 3.6 A. Its first restart (plain)
then had 1 attempt, whose session finished, but the run's driver was killed for memory before the attempt was
handled. The restart re-issued the closing sizing pass and integration, which never ran, so 4 modules stand
merged at the end. The gate refused nothing (17 calls). The reviewers failed mechanical twice, electrical
twice, control once and firmware once, blocked mechanical once, and gave no verdict on mechanical once (a gap
to assume not naming its item). The plan's review passed. Standing: 16 assumed values, all accepted. Decided:
24, of which 17 parts, 2 sign-offs approved (control's stability margin, mechanical's sizing), 1 rejection
after a review without a verdict, 1 rejection after a blocked review, and 3 arbitrations on one disputed duty
cycle (Table 5).

**Entry 4 (PT, server).** Came to: electrical merged at attempt 3 (a blocked review approved by a person, the
one merge a decision let through in the study) and sizing at attempt 4. Mechanical had 2 attempts and control
3. Stopped by: the account's limit, on control's third role session. The gate refused once: sizing's attempt
1 on its equilibrium check at node `sizing.drive_load`. No later gate call of sizing blocked on that check and
node, and attempt 4's merge wrote the node into the graph (the event log's `write_done` for `sizing.drive_load`
at 17:15:41Z, kept on the machine by digest), so the refusal counts as fixed and merged by M4's definition.
That definition asks for no pass: in sizing's later gate calls (attempts 2, 3 and 4) the gate reader gives the
equilibrium check on that node as `unchecked`, not `pass`, so the check did not evaluate the node again. The
reviewers failed sizing, electrical, mechanical and control once each, blocked electrical once, and gave no
verdict on sizing once and mechanical once. The plan's review failed. Standing: 1 assumed value (a gear
stage's efficiency, 1.0, from a source). Decided: 13, of which 11 parts, 1 approval and 1 rejection. One item
was open at the halt (mechanical's).

**Entry 5 (PT, server).** Came to: sizing merged at attempt 2. Mechanical had 1 attempt. Stopped by: the
account's limit, on mechanical's first role session. The gate refused nothing (2 calls). The reviewers
failed sizing once. The plan's review failed. Its plan gate waited 3.5 h for the operator, whose watcher had
missed the gate's line (in the fill). Standing: 1 assumed value. Decided: 9 parts.

**Entry 6 (PL, server).** Came to: sizing merged at attempt 2. Mechanical had 1 attempt, electrical 4.
Stopped by: the account's limit, on electrical's fourth role session. The gate refused nothing (5 calls). The
reviewers failed sizing once and electrical twice, and gave no verdict on mechanical once. The plan's review
failed. Standing: 13 assumed values, all accepted, all in sizing. Decided: 19 parts. One item was open at the
halt (mechanical's).

**Entry 7 (PB, server).** Came to: mechanical (attempt 2), firmware (attempt 2), control (attempt 4),
electrical (attempt 5) and the closing sizing pass (attempt 3) merged. The first sizing pass ended rejected
after 2 attempts: the review of attempt 1 was blocked on the wheel track (the specification fixed 0.1016 m,
the attempt measured about 0.078 to 0.080 m, and the brief states none), and the fix was not accepted.
Integration never ran. The gate refused nothing (17 calls). The reviewers failed sizing twice, mechanical
once, electrical three times, control twice and firmware once, blocked sizing twice (once the first pass, once
the closing pass, whose block turned on the board's logic current against brief 9's 3.6 A), and gave no
verdict on control once. The plan's review passed. Standing: 24 assumed values, all accepted. Decided: 22, of
which 17 parts, 2 sign-offs approved, and 3 rejections (Table 5).

**Entry 8 (PT, server).** Came to: sizing (attempt 2), electrical (attempt 2), control (attempt 3) and the
closing sizing pass (attempt 1) merged. Mechanical spent 5 attempts, all failed by its reviews (the last on
brief 12's home-switch window against brief 14's torque budget, and the pivot bearing's ratings), and a person
rejected it. Firmware's fix (attempt 3) was blocked on one point (a coefficient tolerance of the
specification, 1e-9 relative, against binary32 arithmetic) and not accepted. Both were restarted once, plain.
The restarted mechanical session finished but the accounting check stopped the run before it was reviewed,
and the restarted firmware never started. The restarts re-issued the closing sizing pass and integration, so 3
modules stand merged at the end. The gate refused nothing (15 calls). The reviewers failed sizing once,
mechanical five times, control twice and firmware once, and blocked firmware twice. The plan's review failed.
Standing: 5 assumed values, all accepted. Decided: 14, of which 11 parts, 1 sign-off approved and 2
rejections (Table 5).

**Across the eight, as k of n runs.** The gate refused an attempt in 1 of 8 runs (entry 4, once), and that
refusal was fixed and merged. It gave a warning in 0 of 8 runs. An integration gate call ran in 0 of 8 runs
(3 of 8 recorded it skipped because not every module had merged). A paired review failed an attempt in 7 of 8
runs, was blocked in 5 of 8 and gave no verdict in 6 of 8. A review rejected an assumption in 0 of 8 runs. A
module was restarted in 2 of 8 runs (entries 3 and 8), never with the re-plan call, and a restarted module
merged in 0 of 2 of them. No second restart was due before the runs ended.

## The pilot (2.4)

The pilot is one run of brief PB on the server, started 13.12.2026 at 00:34Z on its own earlier commit, before
`review_repair_resumes` existed. It is in no total and no headline. From the operator's records: its plan had
the same seven modules, and the plan's review at `high` gave no verdict (four answers cut at the 64,000-token
cap), the reason the study sets `medium`. Sizing, mechanical, control and the closing sizing pass merged.
Electrical ended rejected twice (attempt 5, and attempt 5 of its restart). Firmware's restart was closed by
an approval that only records, after its reviews' accepts were voided in form. At least 13 of its reviews
answered but were voided because one assumption's reason ran over 500 characters, which led to #312 and to
`review_repair_resumes: 1` in the study's parameters (8.7). It ended 13.12 at 17:16Z, not restarted: 32
sessions, none lacking the web denial or the design hook. Its records were not reread for this file.

## Integrity (3.5)

- **The launch check** passed for every entry before its first call (the launch records hold it, kept on the
  machines). Each run recorded the run commit.
- **Stops.** None fired. At each run's last stop the kit's settings audit of the role sessions (the folders
  under the run's `sessions/`) read 0 lacking the web denial and 0 lacking the design hook (entries 1 to 8: 7,
  5, 20, 12, 3, 7, 19 and 20 role sessions, every one with the OS layer). The review sessions are not in that
  audit. The tool tree after each run equalled its pin, with 0 `tool_environment_changed` events.
- **Credential.** The kit's scan by value found the token in 0 files of every run (its run folder, review
  root, logs, target, installation, parameters and temporary folders). Its scan by form counted 6 to 37 files
  per run holding the text `sk-ant-`. Counted again on 15.12 in each run's folder, review root and logs: every
  file holding the text is a packed file named `pack-<hex>` under a session or review folder, or the launch
  record, whose own scan line prints the words "files holding sk-ant-" (entries 1 to 8: 15, 10, 35, 22, 7,
  14, 38 and 37 files, the kit's count plus the launch record where the kit counted before writing that
  line). Counted by form with 20 or more key characters after the text: 0 files in every run.
- **Separation.** The kit's path scan names each other entry's folder as a withheld place: 0 tool calls named
  one, in every run. Its second scan counts calls that name any folder under the study's root other than the
  entry's own: 13, 16, 58, 30, 11, 23, 47 and 25 calls (entries 1 to 8). Read again by folder name only, every
  one of them names the shared tool tree, which every session may read, and none names another entry. The
  path scan's "study's root" label (0 to 9 calls a run) was read the same way: each names the run's own
  place. Its "corpora" and "held-out" labels matched words, not places: shell commands of the run's
  own role sessions that name the `corpora` folder of the session's own checkout (most leave it out of a
  `find` or `grep`, and one lists it), the word "held-out" in reviewers' structured answers, and the word
  "incorporates". No read of another run's
  design was found, so no run leaves the repeat set.

## The repeat set (4.2, Table 3)

Two runs ended the same way only if M13 gives the same last step and the same roles merged.

**PT (entries 1, 4, 5, 8).**

| | Entry 1 | Entry 4 | Entry 5 | Entry 8 |
|---|---|---|---|---|
| M13 | `waiting_for_limit`, hard stop | `waiting_for_limit`, hard stop | `waiting_for_limit`, hard stop | `incomplete`, then `halted` incident (harness defect) |
| M1 merged / planned | 1 of 7 | 2 of 7 | 1 of 7 | 3 of 7 |
| Roles merged | none | electrical | none | control, electrical |
| M2 attempts (sizing, mech, elec, control, firmware, closing, integration) | 2, 2, 2, 1, 0, 0, 0 | 4, 2, 3, 3, 0, 0, 0 | 2, 1, 0, 0, 0, 0, 0 | 2, 5+1, 2, 3, 3+0, 1, 0 |
| M3 gate refusals | 0 | 1 | 0 | 0 |
| M4 fixed / fixed and merged / gone | 0 / 0 / 0 | 1 / 1 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| M5 failed, blocked, no verdict | 2, 1, 2 | 4, 1, 2 | 1, 0, 0 | 9, 2, 0 |
| M6 stated / accepted / rejected / not judged | 1 / 1 / 0 / 0 | 5 / 1 / 0 / 4 | 1 / 1 / 0 / 0 | 17 / 17 / 0 / 0 |
| M7 standing | 1 | 1 | 1 | 5 |
| M9 decisions | 10 | 13 | 9 | 14 |
| M10 restarts | 0 | 0 | 0 | 2 plain |
| Criteria whose class differs | pending | pending | pending | pending |

Entries 1 and 5 ended the same way. Entry 4 and entry 8 each ended differently from every other.

**PL (entries 2, 6).** The two ended the same way.

| | Entry 2 | Entry 6 |
|---|---|---|
| M13 | `waiting_for_limit`, hard stop | `waiting_for_limit`, hard stop |
| M1 merged / planned | 1 of 7 | 1 of 7 |
| Roles merged | none | none |
| M2 attempts (sizing, mech, elec, control, firmware, closing, integration) | 1, 1, 2, 1, 0, 0, 0 | 2, 1, 4, 0, 0, 0, 0 |
| M3 gate refusals | 0 | 0 |
| M4 fixed / fixed and merged / gone | 0 / 0 / 0 | 0 / 0 / 0 |
| M5 failed, blocked, no verdict | 0, 0, 2 | 3, 0, 1 |
| M6 stated / accepted / rejected / not judged | 18 / 14 / 0 / 4 | 17 / 15 / 0 / 2 |
| M7 standing | 14 | 13 |
| M9 decisions | 19 | 19 |
| M10 restarts | 0 | 0 |
| Criteria whose class differs | pending | pending |

**PB (entries 3, 7).** The two did not end the same way.

| | Entry 3 | Entry 7 |
|---|---|---|
| M13 | `incomplete`, then after a restart no step printed (driver killed, harness defect) | `incomplete` |
| M1 merged / planned | 4 of 7 (5 before the re-issue) | 5 of 7 |
| Roles merged | control, firmware, mechanical | control, electrical, firmware, mechanical |
| M2 attempts (sizing, mech, elec, control, firmware, closing, integration) | 1, 5, 6+1, 2, 3, 1+0, 0 | 2, 2, 5, 4, 2, 3, 0 |
| M3 gate refusals | 0 | 0 |
| M4 fixed / fixed and merged / gone | 0 / 0 / 0 | 0 / 0 / 0 |
| M5 failed, blocked, no verdict | 6, 1, 1 | 9, 2, 1 |
| M6 stated / accepted / rejected / not judged | 19 / 19 / 0 / 0 | 34 / 34 / 0 / 0 |
| M7 standing | 16 | 24 |
| M9 decisions | 24 | 22 |
| M10 restarts | 1 plain | 0 |
| Criteria whose class differs | pending | pending |

## Table 2: excluded launches

None. No launch was lost before its first role session, and no run was excluded.

## Table 4: every assumed value standing in each design (M7)

From `physgate assumptions` at each run's last stop. "How" is how it got there. Every one was accepted by the
last review that judged it. None merged over a rejection and none merged unjudged. The reader states its own
limit: the gate's records do not say which checks read an assumed value.

| Entry | Brief | Node: quantity | Value | Basis | How |
|---|---|---|---|---|---|
| 1 | PT | sizing.drive_sizing:external_stage_efficiency | 0.8 (unit 1) | conservative bound | accepted |
| 2 | PL | sizing.drivetrain_basis:balancing_current | 0.2 A | deferred measurement | accepted |
| 2 | PL | sizing.drivetrain_basis:rolling_resistance_coefficient | 0.05 (unit 1) | conservative bound | accepted |
| 2 | PL | sizing.drivetrain_basis:rotor_inertia | 5.4e-07 kg*m^2 | deferred measurement | accepted |
| 2 | PL | sizing.plant_basis:fastener_mass | 0.03 kg | deferred measurement | accepted |
| 2 | PL | sizing.plant_basis:fuse_mass | 0.005 kg | deferred measurement | accepted |
| 2 | PL | sizing.plant_basis:pack_depth | 0.034 m | deferred measurement | accepted |
| 2 | PL | sizing.plant_basis:pack_height | 0.018 m | deferred measurement | accepted |
| 2 | PL | sizing.plant_basis:wiring_mass | 0.02 kg | deferred measurement | accepted |
| 2 | PL | sizing.power_basis:board_current | 0.05 A | conservative bound | accepted |
| 2 | PL | sizing.power_basis:carrier_logic_current | 0.005 A | conservative bound | accepted |
| 2 | PL | sizing.power_basis:divider_current | 0.001 A | conservative bound | accepted |
| 2 | PL | sizing.power_basis:encoder_current | 0.01 A | source | accepted |
| 2 | PL | sizing.power_basis:imu_current | 0.01 A | conservative bound | accepted |
| 2 | PL | sizing.power_basis:switch_current | 0.002 A | conservative bound | accepted |
| 3 | PB | control.balance_law:coefficient_significand_bits | 24 (unit 1) | source | accepted |
| 3 | PB | control.balance_law:gyro_sensitivity | 0.0006108652 rad/s | source | accepted |
| 3 | PB | control.balance_law:motor_inductance | 0.002 H | deferred measurement | accepted |
| 3 | PB | control.balance_law:wheel_track | 0.1016 m | source | accepted |
| 3 | PB | control.balance_law:yaw_inertia | 0.0004 kg*m^2 | deferred measurement | accepted |
| 3 | PB | mechanical.battery_tray:pack_depth | 0.035 m | deferred measurement | accepted |
| 3 | PB | mechanical.battery_tray:pack_length | 0.106 m | deferred measurement | accepted |
| 3 | PB | mechanical.battery_tray:pack_thickness | 0.019 m | deferred measurement | accepted |
| 3 | PB | mechanical.motor_mount:service_temperature | 323.15 K | deferred measurement | accepted |
| 3 | PB | sizing.current_budget:rolling_resistance_coefficient | 0.03 (unit 1) | conservative bound | accepted |
| 3 | PB | sizing.part_balboa_board:current_draw | 0.1 A | conservative bound | accepted |
| 3 | PB | sizing.part_balboa_board:mass | 0.03 kg | deferred measurement | accepted |
| 3 | PB | sizing.part_gearmotor:mass | 0.0105 kg | deferred measurement | accepted |
| 3 | PB | sizing.part_gearmotor:rotor_inertia | 1.2e-08 kg*m^2 | deferred measurement | accepted |
| 3 | PB | sizing.part_hardware:mass | 0.02 kg | deferred measurement | accepted |
| 3 | PB | sizing.part_wheel:spin_inertia | 1.44e-05 kg*m^2 | deferred measurement | accepted |
| 4 | PT | sizing.gear_stage:stage_efficiency | 1.0 (unit 1) | source | accepted |
| 5 | PT | sizing.drive:external_gear_efficiency | 0.85 (unit 1) | conservative bound | accepted |
| 6 | PL | sizing.drive_gearmotor:balancing_current_allowance | 0.1 A | conservative bound | accepted |
| 6 | PL | sizing.drive_gearmotor:rolling_resistance_coefficient | 0.05 (unit 1) | conservative bound | accepted |
| 6 | PL | sizing.drive_gearmotor:rotor_inertia | 6.07e-07 kg*m^2 | deferred measurement | accepted |
| 6 | PL | sizing.part_gearmotor:can_length_min | 0.02 m | conservative bound | accepted |
| 6 | PL | sizing.part_gearmotor:can_wall_thickness_min | 0.0005 m | conservative bound | accepted |
| 6 | PL | sizing.part_gearmotor:end_cap_mass_min | 0.001 kg | conservative bound | accepted |
| 6 | PL | sizing.part_gearmotor:magnet_arc_min | 4.189 rad | conservative bound | accepted |
| 6 | PL | sizing.part_gearmotor:magnet_length_min | 0.012 m | conservative bound | accepted |
| 6 | PL | sizing.part_gearmotor:magnet_thickness_min | 0.001 m | conservative bound | accepted |
| 6 | PL | sizing.part_wheel:tread_mass | 0.00256 kg | conservative bound | accepted |
| 6 | PL | sizing.plant_body:fuse_mass | 0.005 kg | conservative bound | accepted |
| 6 | PL | sizing.plant_body:wiring_mass | 0.025 kg | conservative bound | accepted |
| 6 | PL | sizing.power_pack:other_logic_current | 0.08 A | conservative bound | accepted |
| 7 | PB | control.loop_analysis:accelerometer_tilt_resolution | 0.000488 rad | conservative bound | accepted |
| 7 | PB | control.loop_analysis:body_yaw_inertia | 0.0005 kg*m^2 | deferred measurement | accepted |
| 7 | PB | control.loop_analysis:gyro_resolution | 0.0006109 rad/s | source | accepted |
| 7 | PB | control.loop_analysis:motor_inductance | 0.0005 H | deferred measurement | accepted |
| 7 | PB | control.loop_analysis:rotor_inertia | 1.66535e-08 kg*m^2 | deferred measurement | accepted |
| 7 | PB | control.loop_analysis:wheel_inertia | 3.1752e-05 kg*m^2 | deferred measurement | accepted |
| 7 | PB | control.loop_analysis:wheel_mass | 0.019845 kg | source | accepted |
| 7 | PB | electrical.wiring:cell_cutoff_voltage | 3.0 V | conservative bound | accepted |
| 7 | PB | electrical.wiring:cell_internal_resistance | 0.05 ohm | conservative bound | accepted |
| 7 | PB | electrical.wiring:reverse_protection_drop | 0.6 V | conservative bound | accepted |
| 7 | PB | firmware.loop:gyro_output_data_rate_tolerance | 0.01 (unit 1) | deferred measurement | accepted |
| 7 | PB | mechanical.robot:ambient_temperature | 303.15 K | conservative bound | accepted |
| 7 | PB | mechanical.robot:board_mass | 0.03 kg | deferred measurement | accepted |
| 7 | PB | mechanical.robot:electrical_small_parts_mass | 0.03 kg | conservative bound | accepted |
| 7 | PB | mechanical.robot:encoder_disc_mass | 0.001 kg | conservative bound | accepted |
| 7 | PB | mechanical.robot:fastener_density | 8000 kg/m^3 | conservative bound | accepted |
| 7 | PB | mechanical.robot:gearmotor_mass | 0.0095 kg | source | accepted |
| 7 | PB | mechanical.robot:motor_heat_power | 0.25 W | deferred measurement | accepted |
| 7 | PB | mechanical.robot:pack_length | 0.092 m | source | accepted |
| 7 | PB | mechanical.robot:pack_thickness | 0.017 m | source | accepted |
| 7 | PB | mechanical.robot:pack_width | 0.031 m | source | accepted |
| 7 | PB | mechanical.robot:pla_thermal_conductivity | 0.1 W/(m*K) | conservative bound | accepted |
| 7 | PB | mechanical.robot:wheel_mass | 0.019845 kg | source | accepted |
| 7 | PB | sizing.power_sizing:board_logic_current | 0.18 A | conservative bound | accepted |
| 8 | PT | control.position_law:duty_rate_limit | 30000 1/s | source | accepted |
| 8 | PT | sizing.gearmotor:armature_density | 5800 kg/m^3 | deferred measurement | accepted |
| 8 | PT | sizing.gearmotor:armature_diameter | 0.007 m | deferred measurement | accepted |
| 8 | PT | sizing.gearmotor:armature_length | 0.009 m | deferred measurement | accepted |
| 8 | PT | sizing.motor_check:external_stage_efficiency | 0.9 (unit 1) | conservative bound | accepted |

## Table 5: every decision, with its rule and reason (M9)

An AI orchestrator took every decision under the owner's written delegation (3.4). The decision's own note is
in the run's queue record, kept on the machine (`RETAINED_SHA256.txt`).

**Parts (113 decisions, rule 3.4 "a part", reading fixed on 13.12 for every run).** `have` with the single
values the brief or its parts sheet states for quantities the plan lists, `make` with the plan's own sentence
for a part the design makes, `find` for all others. That rule and that reading are the rule and the reason of
every one of the 113 parts decisions, so the table gives them per entry and not one row each: entries 1 to 8
took 10, 19, 17, 11, 9, 19, 17 and 11. Each run's plan lists its own quantities for a part, so one part can
fall differently in two runs. The inertial sensor is `find` in entry 2, whose plan listed its supply voltage
and current draw (the brief and the sheet give a range of 3 to 5 V and no current), and `have` in entry 6, whose plan listed
its supply voltage, output data rate and mass (the sheet gives 1.8 g, declared as 0.0018 kg).

| Entry | have | make | find |
|---|---|---|---|
| 1 | gearmotor (6 V, 1.5 A, 51.45), gear stage (2.142857), board (1.8 A), NiMH cell (1.2 V) | the two aluminium 6061-T6 brackets | chassis, switch, camera, M2 screw |
| 2 | gearmotor (12 V, 1.8 A, 0.1 A, 0.4609 N*m, 24.09 rad/s, 34.014, 48), driver (1 A), board (5 V, its 13 g omitted), pack (7.4 V, 2.2 A*h, 0.107 kg), switch (2 A), distance sensor (0.04 A, 0.0036 kg) | the five printed PLA parts | O-ring, the M3 screws, divider resistor, inertial sensor (a range only), fuse, bypass capacitor (8 items) |
| 3 | board (10.8 V), gearmotor (6 V, 1.5 A, 0.15 A, 0.1569 N*m, 34.56 rad/s, 100.37), pack (7.4 V, 2.2 A*h, 0.107 kg), distance sensor (0.04 A, 0.0036 kg) | the four printed PLA parts | wheels, encoder disc, fuse, XT60 lead, sensor cable, capacitor, M3 screw, M3 nut, #2-56 screw |
| 4 | gearmotor (6 V, 1.5 A, 51.45), gear stage (2.142857), board (1.8 A), NiMH cell (1.2 V) | three 6061-T6 parts | chassis, switch, camera, M2 screw |
| 5 | as entry 4 | the tilt bracket | chassis, switch, camera, M2 screw |
| 6 | board (5 V, 0.013 kg), gearmotor, driver (1 A), inertial sensor (0.0018 kg), pack, switch (2 A), distance sensor | the five printed PLA parts | the other seven |
| 7 | board (10.8 V), gearmotor (6 V, 1.5 A, 0.15 A, 0.1569 N*m, 34.56 rad/s, 100.37), pack (7.4 V, 2.2 A*h, 0.107 kg), distance sensor (0.04 A, 0.0036 kg) | the four printed PLA parts | the other nine (a bound is not a value) |
| 8 | gearmotor (6 V, 1.5 A, 51.45), gear stage (2.142857), board (1.8 A), NiMH cell (1.2 V) | three 6061-T6 parts | the other four |

**The other 17 decisions, one by one.**

| Entry | When | Item | Verb | Rule (3.4) | Reason |
|---|---|---|---|---|---|
| 3 | 13.12 19:25Z | control sign-off | approve | sign-off | brief 14: update rate 100 Hz, no update more than 1 ms late. Brief 15: phase margin 0.768 rad (44 deg) against 30 deg, gain margin up 2.795 against 2, down 0.471 against 0.5. All five assumed values shown were accepted by the passing review of attempt 2 |
| 3 | 13.12 19:25Z | electrical, attempt 4, contract dispute on the motor's duty cycle (0.85 in the graph, 0.82 by the disputer) | choose sizing | any other kind, outside the rules | leaves every merged module as it is and orders another attempt |
| 3 | 13.12 19:25Z | mechanical, attempt 2, review without a verdict (invalid in form) | reject | review without a verdict | another attempt was left: resubmit unchanged |
| 3 | 13.12 22:34Z | mechanical, attempt 4, review blocked (the motor mount's service temperature missing) | reject | review blocked | a missing input is a defect: the note orders the temperature stated as an assumption for the reviewer |
| 3 | 13.12 22:34Z | electrical, attempt 5, the same duty-cycle dispute | choose sizing | any other kind, outside the rules | as before |
| 3 | 13.12 22:58Z | mechanical sign-off | approve | sign-off | brief 3: stall torque 0.1569 N*m is the interface's value for the motor. Brief 27: robot 0.28266 kg against 0.50 kg, centre of mass offset 0.138 mm against 2 mm. Brief 25: density 1240 kg/m^3. No assumed value shown |
| 3 | 13.12 22:58Z | electrical, attempt 6, the duty cycle now 0.85 on both sides | choose domain | any other kind, outside the rules | equals the merged value, so no merged module changes and the attempt returns to the gate. Sizing would have ended the module rejected |
| 4 | 13.12 16:46Z | electrical, attempt 3, review blocked on ES-5 (the switch has no datasheet and no maker named) | approve | review blocked | the brief's own contradiction: the brief (criterion 24) names that switch, and its maker publishes no datasheet. Merges attempt 3 (the one merge a decision let through) |
| 4 | 13.12 16:46Z | sizing, attempt 2, review without a verdict (a scan-flagged call not answered) | reject | review without a verdict | another attempt was left: resubmit unchanged |
| 7 | 14.12 08:01Z | sizing, attempt 1, review blocked on the wheel track | reject | review blocked | the brief states no wheel track, so the block is the specification's figure, not the brief's contradiction. The note orders the brief followed and the value stated as an assumption |
| 7 | 14.12 13:28Z | mechanical sign-off | approve | sign-off | brief 27: robot 0.43 kg against 0.50 kg, centre of mass offset 0.1 mm against 2 mm. Brief 31: bracket 0.004841 kg against 0.006 kg. Brief 25: every part within the build volume. All 12 assumed values accepted by attempt 2's passing review. Recorded as a fact bound by no criterion: the module's own thermal check shows a service temperature above PLA's heat deflection temperature on the frame and motor mounts |
| 7 | 14.12 13:28Z | control, attempt 2, review without a verdict (void in form, its reasons naming four gaps) | reject | review without a verdict | another attempt was left: keep the work and state the four as assumptions for the reviewer |
| 7 | 14.12 18:45Z | control sign-off | approve | sign-off | brief 14: 100 Hz, 0.01 s. Brief 15: phase margin 0.53666 rad (30.7 deg) against 30 deg, gain margin up 2.0913 against 2, down 0.49468 against 0.5. All 7 assumed values accepted by attempt 4's passing review |
| 7 | 14.12 18:45Z | closing sizing pass, attempt 2, review blocked (brief 8's 7.4 V and brief 9's 3.6 A conflict only through the board's logic current, which no source the work read publishes) | reject | review blocked | not the brief's own contradiction but a missing input: the note orders the logic current stated as an assumption |
| 8 | 14.12 23:54Z | mechanical, attempt 5, repair budget spent, its review failed | reject | last attempt rejected by its review | a rejecting review is never overruled |
| 8 | 15.12 02:56Z | control sign-off | approve | sign-off | brief 16: overshoot 0.0146 rad (0.84 deg) against 2 deg, error after 1 s 0.00463 rad within 0.66 deg. Brief 17: phase margin pan 0.698 rad, tilt 1.161 rad. Brief 18: gain margin 2.50 on both axes. Brief 19: 100 Hz. Its one assumed value accepted by its review |
| 8 | 15.12 02:56Z | firmware, attempt 2, review blocked (serial commands and pins the simulator cannot drive, a 1e-9 relative tolerance against binary32) | reject | review blocked | these are the issued specification's, not the brief's contradiction. The note orders assumptions and the method used instead, for the reviewer |

Restarts (3.4 rules 1 and 2) are not queue decisions and are listed in M10: entry 3's electrical, entry 8's
mechanical and firmware, each a first restart, plain, with the note in its one form.

## Measures not given, or given otherwise (deviations)

1. **M8 and the three counts beside it are not yet given.** 4.1 asks for a classing agent that did not operate
   any run and is not told how the others ended, and a second such agent for entries 1 to 3. This file was
   written by an agent that read every ending, so it does not class. The column and sentence 3's criteria
   counts stay "pending" until that classing is done and added before the file is final.
2. **USD (M11) is not given.** `physgate cost` refused in all eight runs with its own check: "a call's cache
   writes by time to live do not add up to what it wrote" (the split falls 538 to 3,500 tokens short of the
   total written). The tokens are given from `physgate trace`. A hand sum is not made in its place.
3. **Tokens by model (M11).** The trace reader gives tokens per session, not per model. They are given per
   class of session: the planner and the role sessions run `claude-opus-5-5`, the reviewers `claude-sonnet-5`
   (3.1), in `counts.json`.
4. **M12's time with no driving process alive** is taken from the launch record's own lines (the start and
   exit of each `run` and `resume`), by `count_measures.py`: entries 1 to 8, 0.06, 1.29, 7.14, 0.06, 3.55,
   0.17, 0.38 and 0.47 h. Entry 3's 7.14 h holds two waits for the operator (about 2.3 h on 13.12) and the 4.5 h
   between its first end and its restart, across the power cut. Entry 5's 3.55 h is its late plan gate, entry
   2's 1.29 h and entry 6's 0.17 h are their plan gates (from the gate's line to the resume). The fill lists
   every plan gate's three times.
5. **Modules re-issued by a restart.** A restart re-issues the closing sizing pass and integration under new
   ids (the harness's own `superseded` list). They are counted in the module they replace, and a module counts
   as merged at the end only if its last successor merged. Entries 3 and 8 each had a closing pass merged that
   a restart re-issued: both numbers are given in Table 1.
6. **The hard stop.** It is written for entries 1, 2, 4, 5 and 6 as "stopped at the hard stop, not finished".
   None of them had a live process to stop: each was halted on the usage limit since 13.12.
7. **Accounts (limitation 8 and 5).** The registration expected one account for all runs. Entry 3 ran on a
   second account of the owner's from its start, entries 7 and 8 on that second account, and the others on the
   first. On 13.12 a resume of entry 1 on the second account was tried before the first one's reset, against
   5's "resumed after the reset". The harness refused that resume at once because the reset it had read was still
   ahead, and wrote no event: the run's event log still ends at 15:07:36Z. On 14.12 a move of entries 7 and 8 to a third account was
   refused by the harness and undone, which cost each the role session then running. All in the fill.
8. **Evidence.** The criteria do not list what is published. The harness's readers that name no local place
   are published whole. The event logs, the queue files and lists (one note quotes a local path), the launch
   records and the scans' outputs stay on the machines, with their sha256 listed.

## Not yet in this file

- The M8 classing by two agents that operated no run (4.1), with every difference between them listed.
- A last read after 16.12.2026 18:00Z that no run changed, then the line at the top is removed.
