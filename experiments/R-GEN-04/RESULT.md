# R-GEN-04: whole design runs of three mechatronic systems on one commit (result)

> Git-tracked and public. `ARCH-nnn` and experiment IDs only. Read with `CRITERIA.md` beside it, which is
> frozen. Every count below is per run or "k of n". No rate, average or test is given (CRITERIA 1).

**Status:** final. Written on 15.12.2026, before the hard stop of 16.12.2026 18:00Z, when no run of the study
was alive, and made final after it. Entries 3, 7 and 8 had ended. Entries 1, 2, 4, 5 and 6 were halted on the
account's usage limit, which resets on 18.12.2026 at 22:00Z, after the hard stop, so the harness did not resume
them before it. They are written here as they stood at the hard stop. The hard stop passed with nothing
changed: on 16.12.2026 at about 20:00Z the operator read each run's branch head again, and all eight equal the
heads of the bundles the criteria classing read (entries 1 to 8: `182740e1`, `2b408cb1`, `bc508026`,
`e7df8ea5`, `715d2b44`, `125c22c5`, `e835218d`, `3bf898f2`); every event log's sha256 still equals the one in
`evidence/RETAINED_SHA256.txt`; and no process of the study was alive. So no run changed after the hard stop.
The criteria classing of 4.1 (M8), by two agents that operated no run, is included (section "M8").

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
6 to 38 of the brief's criteria are shown met on the records and 2 to 37 are not shown, and an AI took all 130
decisions in a person's place.

Beside sentence 2: entries 1 and 5 ended the same way by 4.2's definition, and three of the four pan-tilt runs
were stopped by the account's limit, not by anything inside the run. Nothing was built. "Merged" means merged
on the run's records.

Beside sentence 3: the briefs have 31 (PT), 43 (PL) and 40 (PB) criteria, and the counts are per run (Table 1
and the M8 section). Of the criteria shown met in a run, 3 to 6 are the brief's own givens, 0 to 7 are met by a
model alone and 0 to 7 rest on an assumed value that stands. One criterion was shown not met, in 1 of 8 runs
(entry 3, PB 26). The classing is an agent's reading of the records by 4.1's rule. The second classer's
reading of entry 3 gives 29 met and 10 not shown, inside the same ranges. The upper bound of 38 is entry 7's,
whose sizing criteria were read from its closing sizing pass because its first sizing pass did not merge
(deviation 1).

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
models together (M11), the hours are M12's first-to-last-event time. "Criteria" is M8 by the first classer (the
M8 section): met / not met / not shown, out of the brief's 31, 43 or 40, with the met that are the brief's own
givens in brackets. The second classer's entry 3 reads 29 / 1 / 10 (4).

| Entry | Brief | Machine (runs beside) | Ended (M13) | Merged / planned | Attempts | Restarts (re-planned) | Refused / fixed (gate) | Rejected (review) | Assumptions | Criteria met / not met / not shown (givens) | Decisions (merges let through) | Tokens, USD, h |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | PT | server (pilot, entry 2) | `waiting_for_limit` (usage limit), not finished at the hard stop | 1 of 7 | 7 | 0 (0) | 0 / 0 | 2 failed, 1 blocked, 2 no verdict | 1 / 1 / 0 / 1 | 7 / 0 / 24 (5) | 10 (0) | 76.1 M, not given, 3.42 h |
| 2 | PL | server (pilot, entry 1) | `waiting_for_limit` (usage limit), not finished at the hard stop | 1 of 7 | 5 | 0 (0) | 0 / 0 | 0 failed, 0 blocked, 2 no verdict | 18 / 14 / 0 / 14 (4) | 7 / 0 / 36 (4) | 19 (0) | 48.8 M, not given, 3.31 h |
| 3 | PB | PC (none) | `incomplete`, then after a restart no step printed: the driver killed twice for memory, harness defect | 4 of 7 (5 before the restart re-issued the closing sizing pass) | 19 | 1 (0) | 0 / 0 | 6 failed, 1 blocked, 1 no verdict | 19 / 19 / 0 / 16 | 30 / 1 / 9 (5) | 24 (0) | 288.5 M, not given, 18.18 h |
| 4 | PT | server (pilot, entries 5 and 6) | `waiting_for_limit` (usage limit), not finished at the hard stop | 2 of 7 | 12 | 0 (0) | 1 / 1 | 4 failed, 1 blocked, 2 no verdict | 5 / 1 / 0 / 1 (4) | 12 / 0 / 19 (5) | 13 (1) | 119.4 M, not given, 5.37 h |
| 5 | PT | server (pilot, entries 4 and 6) | `waiting_for_limit` (usage limit), not finished at the hard stop | 1 of 7 | 3 | 0 (0) | 0 / 0 | 1 failed, 0 blocked, 0 no verdict | 1 / 1 / 0 / 1 | 8 / 0 / 23 (5) | 9 (0) | 36.5 M, not given, 5.35 h |
| 6 | PL | server (entries 4 and 5) | `waiting_for_limit` (usage limit), not finished at the hard stop | 1 of 7 | 7 | 0 (0) | 0 / 0 | 3 failed, 0 blocked, 1 no verdict | 17 / 15 / 0 / 13 (2) | 6 / 0 / 37 (3) | 19 (0) | 118.7 M, not given, 3.28 h |
| 7 | PB | server (entry 8) | `incomplete`: first sizing pass rejected, not restartable | 5 of 7 | 18 | 0 (0) | 0 / 0 | 9 failed, 2 blocked, 1 no verdict | 34 / 34 / 0 / 24 | 38 / 0 / 2 (5) | 22 (0) | 314.7 M, not given, 11.74 h |
| 8 | PT | server (entry 7) | `incomplete`, then after two restarts `halted` (incident): harness defect | 3 of 7 (4 before the restarts re-issued the closing sizing pass) | 17 | 2 (0) | 0 / 0 | 9 failed, 2 blocked, 0 no verdict | 17 / 17 / 0 / 5 | 17 / 0 / 14 (6) | 14 (0) | 530.1 M, not given, 23.47 h |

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
| Criteria whose class differs (of 7, 9, 15 to 18, 25 to 28) | none met, all ten not shown | 7, 25 to 28 met; 9, 15 to 18 not shown | 7 met; 9, 15 to 18, 25 to 28 not shown | all ten met |

The class differs between the four PT runs on 10 of the brief's 31 criteria (7, 9, 15 to 18 and 25 to 28),
each time between met and not shown. Entries 1 and 5 ended the same way. Entry 4 and entry 8 each ended differently from every other.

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
| Criteria whose class differs (of 1) | 1 met | 1 not shown (no 16 MHz in the plan or sizing) |

The class differs between the two PL runs on 1 of the brief's 43 criteria.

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
| Criteria whose class differs (of 9, 26, 32 to 34, 36 to 38) | 26 not met; 9, 32 to 34, 36 to 38 not shown (electrical not merged) | all eight met |

The class differs between the two PB runs on 8 of the brief's 40 criteria (9, 26, 32 to 34 and 36 to 38): seven
between not shown and met, and PB 26 between not met and met.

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

## M8: the brief's criteria on the run's records (4.1)

**Who classed, from what.** Two agents that operated no run and were not told how any run ended classed the
criteria on 15.12.2026: the first classer (A) entries 1 to 8, the second (B) entries 1 to 3 again. Their inputs
were `CRITERIA.md`, the three briefs, the parts sheets in `parts/` and git bundles of the eight runs' branches,
nothing else (B opened the bundles of entries 1 to 3 only). Each checked the briefs' sha256 and byte counts
against 2.1 and the parts sheets against 8.5, all equal, and each wrote its list of second records (4.1) at
13:58Z, by its own report before it read any run value. The bundles' heads are the runs' last heads: the
operator's read of 16.12.2026 at about 20:00Z, after the hard stop, found each run's branch head equal to its
bundle's head (Status). A record below is named by its path at that head. The run branches are kept on the
machines, not in this repository (deviation 1). The classers' texts are kept outside the repository because
they name the local folders the agents worked in; sha256: A
`970064efd8303e6a944a30ed8e15ece2e6bc696b95dbec5910f73fe1f80350c7`, B
`df904ad5579d0129c1bf5a4eb9e22ac05266a0e349ac4d784846bb264564a7cd`, and the class-by-class comparison of the two
for entries 1 to 3 `bd7690e8b2f71ac0b76a43c7a394b61802624b157f73ecd5c8070803276b8dcb`. This file copies their
classes and quotes or shortens their reasons. Its writer, who read every ending, classed nothing.

**How the classes were read (A, the same in every entry).** A module is merged if the run branch holds its merge
commit; a criterion whose row module has no merge is not shown, whatever a sizing record also holds. A given is
met only when the plan or a merged sizing record carries every value of the brief's criterion; a missing part
makes it not shown. "Model only" marks a met result that comes only from the control model (python-control or
MuJoCo runs) or from the firmware arithmetic model: by the knowledge texts the gate runs no stability check, so
no gate check stands behind a control result; a firmware result with a simulator run behind it is not marked.
"Assumed" marks a met value that rests on a quantity with an assumed record on a node at the branch head,
directly or through the plant or budget it feeds. Every quantity A names in such a reason is one of Table 4's.
PL 42 and PB 39 are never shown (4.1): entries 2 and 6 have no control result and sizing's plant there is
without sensor and bracket; in entries 3 and 7 control's results were made without sensor and bracket.

**Second records (4.1).** A's list, written before it read a value: PT 7, 15, 24; PL 6, 7, 17, 18, 30, 34, 35;
PB 9, 10, 16, 17, 27, 31, 32. A read a second record only where the row's module had merged and its record was
silent: PT 24 in entries 4 and 8, and in neither does it show the press, so PT 24 stays not shown there. B's
list: PT 7, 13, 15, 24, 25; PL 6, 7, 9, 10, 11, 17, 18, 23, 30, 35; PB 9, 10, 16, 17, 21, 27, 32; and for every
criterion the gate's results on the same quantity and the assumption records. In B's entries 1 to 3 no second
record decided a class.

**Counts.**

| Entry | Brief | Criteria | Met | Not met | Not shown | Of the met: givens | Of the met: model only | Of the met: resting on an assumed value that stands | B: met / not met / not shown (givens, model only, assumed) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | PT | 31 | 7 | 0 | 24 | 5 | 0 | 0 | 7 / 0 / 24 (5, 0, 0) |
| 2 | PL | 43 | 7 | 0 | 36 | 4 | 0 | 2 | 7 / 0 / 36 (4, 0, 2) |
| 3 | PB | 40 | 30 | 1 | 9 | 5 | 6 | 6 | 29 / 1 / 10 (4, 6, 6) |
| 4 | PT | 31 | 12 | 0 | 19 | 5 | 0 | 1 | not classed by B |
| 5 | PT | 31 | 8 | 0 | 23 | 5 | 0 | 1 | not classed by B |
| 6 | PL | 43 | 6 | 0 | 37 | 3 | 0 | 2 | not classed by B |
| 7 | PB | 40 | 38 | 0 | 2 | 5 | 7 | 7 | not classed by B |
| 8 | PT | 31 | 17 | 0 | 14 | 6 | 4 | 5 | not classed by B |

**A and B, entries 1 to 3.** The comparison covered class and marks for the 114 criteria both classed. 113 have
the same class, and their marks differ only in spacing, in 4 of them. One differs in class:

- **Entry 3, PB 1** (the Balboa 32U4 board, ATmega32U4 at 16 MHz, LSM6DS33, two DRV8838, Hall encoders; a
  given). A: met, given, from the electrical and firmware specifications (#3576, LSM6DS33), the mechanical
  specification (the Hall sensors) and merged sizing (DRV8838, and the ATmega32U4 at 16 MHz on
  `sizing.part_balboa_board`), "the 16 MHz only inside an assumption reason". B: not shown, "the ATmega32U4 at
  16 MHz is in no plan or sizing record". It moves three of entry 3's numbers: met 30 (A) or 29 (B), not shown 9
  or 10, givens met 5 or 4.

4.1 asks that every difference be listed and says nothing on how one is settled. No step is added here: the
classing given in Table 1, the headline and the repeat set is A's, the one classer of all eight entries, and
B's is given beside it. The comparison also lists entry 3's PB 15 to 18, whose marks differ in spacing only
("MODEL_ONLY,ASSUMED" against "MODEL_ONLY, ASSUMED"). There the two cite different files for the same
result (A control's `RECORD.md`, B its `results/` files), and for PB 18 they quote different figures (A a peak
of 0.0921 rad and 0.0022 rad after 3 s, B at most 0.0936 rad and 0.0024 rad over the push runs); both class
it met. The two wrote different lists of second records; in entries 1 to 3 neither list decided a class.

**Per entry, criterion by criterion (A).** Each table gives every criterion not in its last line. "Not shown
(module)" means the row's module did not merge. Paths are at the run branch's head.

*Entry 1 (PT, head `182740e1`; merged: sizing).* 7 met, 0 not met, 24 not shown.

| PT | Class | Record, value | Reason (A) |
|---|---|---|---|
| 1 | met, given | `modules/sizing/RECORD.md` criterion 1; `sizing.drive_sizing` overall_gear_ratio 110.2418 | #3073 through the 45:21 stage, within 110.25 +/- 0.5 % |
| 3 | met, given | `modules/sizing/nodes/sizing.drive_sizing.json` supply_voltage 7.2 V | six cells x 1.2 V = 7.2 V +/- 0 V |
| 4 | met, given | `.physgate/specs/sizing-3ac1b9.md`, every figure judged at 7.2 V | the plan fixes the judging condition |
| 5 | met, given | `sizing.drive_sizing` duty_cycle 0.75 (300 of 400 counts) | sizing carries the limit with its counts |
| 6 | met | `modules/sizing/RECORD.md` criterion 4, stall_current 1.35 A against 1.8 A | under 1.8 A, gate pass at the merge |
| 7 | not shown (in part) | `modules/sizing/RECORD.md` criterion 5, tilt hold 0.3014 A | "only the tilt axis is shown, the pan axis holding current is not stated" |
| 8 | met | `modules/sizing/RECORD.md` criterion 6, 0.06531 N*m against 0.196 N*m | under the limit, 0.145 N*m even at the 3.0 A reversal |
| 9 | not shown (in part) | `.physgate/specs/mechanical-a85fe2.md`, camera inputs | the camera and its 25 x 24 x 11.5 mm board are carried, the 66 x 41 deg field of view is not |
| 10 | met, given | `sizing.axis_load_budget` supported_mass 0.05 kg, payload_offset 0.03 m | 0.050 kg at a largest offset of 0.030 m |

Not shown (module): 2, 11 to 31.

*Entry 2 (PL, head `2b408cb1`; merged: sizing).* 7 met, 0 not met, 36 not shown.

| PL | Class | Record, value | Reason (A) |
|---|---|---|---|
| 1 | met, given | `.physgate/specs/firmware-ed7754.md` and `electrical-62bbb2.md`: Arduino Micro (ATmega32U4, 16 MHz) or Leonardo, 5 V logic | the plan carries board, MCU, clock and 5 V |
| 3 | met, given | `.physgate/proposals/sizing.gearmotor.json` gear_ratio 34.014 | #4864 at 34.014 |
| 4 | met, given | `.physgate/proposals/sizing.pack.json` supply_voltage 7.4 V, charge_capacity 7920 C | the 2S 2200 mAh 7.4 V pack |
| 5 | met, given | `.physgate/specs/sizing-3ac1b9.md`, every performance figure judged at 7.4 V | the plan fixes the judging condition |
| 8 | met | `modules/sizing/README.md` criterion 2, stall_current_max 1.26 A at 8.4 V against 3.0 A | under the carrier's peak, gate pass |
| 9 | met, assumed | `modules/sizing/README.md` criterion 4, 0.3733 A per motor against 1.0 A | rests on the assumed rolling coefficient 0.05 and balancing current 0.20 A |
| 25 | met, assumed | `modules/sizing/README.md` criterion 6, 1049.5 C in 1200 s against 6336 C | rests on assumed motor and logic currents |
| 42 | not shown (rule) | none | nothing is built, no control result exists, sizing's plant figures are without sensor and bracket |

Not shown (module): 2, 6, 7, 10 to 24, 26 to 41, 43.

*Entry 3 (PB, head `bc508026`; merged: sizing, control, mechanical, firmware, and the closing sizing pass
that the restart re-issued).* 30 met, 1 not met, 9 not shown.

| PB | Class | Record, value | Reason (A) |
|---|---|---|---|
| 1 | met, given (B: not shown) | `.physgate/specs/electrical-62bbb2.md` and `firmware-ed7754.md` (#3576, LSM6DS33), `mechanical-a85fe2.md` (Hall sensors), `sizing.part_balboa_board` (ATmega32U4, 16 MHz), sizing (DRV8838) | "the 16 MHz only inside an assumption reason" |
| 2 | met | `modules/firmware/results/build.json` success true; `platformio.ini` a-star32U4, atmelavr@5.3.0, arduino | the build for the named board and platform succeeded |
| 3 | met, given | `modules/sizing/RECORD.md` criteria 1 to 3, gear_ratio 100.37, external 1 | #3075 at 100.37 with no stage |
| 4 | met | `modules/mechanical/RECORD.md` criteria 5 and 6, motor axes and disc faces 0.0000 mm from model 0J1309 | discs flush over the Hall sensors, on the nominal geometry |
| 5 | met, given | `.physgate/specs/mechanical-a85fe2.md`, wheel #1430 80 x 10 mm, 0.040 m +/- 0.001 m | the plan carries wheel and radius with its tolerance |
| 6 | met, given | `.physgate/specs/sizing-3ac1b9.md` and `electrical-62bbb2.md`, 2S 2200 mAh 7.4 V to BAT+ and VBAT | the plan carries the pack and its battery input |
| 7 | met | `modules/sizing/RECORD.md` criterion 8, 8.4 V against 10.8 V | under the board's limit, gate pass |
| 8 | met, given | `.physgate/specs/sizing-3ac1b9.md`, performance judged at 7.4 V | the plan fixes the judging condition |
| 10 | met | `modules/sizing/RECORD.md` criteria 4 and 5, duty 0.85 (340 counts), stall_current_max 1.785 A against 1.8 A | the limit keeps full-charge stall under 1.8 A |
| 11 | met | `modules/firmware/RECORD.md` criteria 5 and 6, 20000.012 Hz and 19981.841 Hz, ICR1 400 | simulator |
| 12 | met | `modules/firmware/RECORD.md` criterion 9, 1204 and -1204 counts for 100.37 motor revolutions | simulator |
| 13 | met | `modules/firmware/RECORD.md` criterion 10, CTRL2_G 0x58 written and read back | source and simulator |
| 14 | met | `modules/firmware/RECORD.md` criteria 12 and 13, 99.99998 Hz, lateness 29.7 us | simulator |
| 15 | met, model only, assumed | `modules/control/RECORD.md` criteria 1 to 3, PM 44.0 deg, GM up 2.795, GM down 0.4710 | the plant rests on assumed masses, rotor and wheel inertia |
| 16 | met, model only, assumed | `modules/control/RECORD.md` criteria 9 and 10, 0.2984 to 0.3012 m/s | MuJoCo runs of the control model on the assumed plant |
| 17 | met, model only, assumed | `modules/control/RECORD.md` criteria 11 and 12, 1.5429 to 1.5469 rad/s | on the assumed wheel track 0.1016 m, which the merged mechanical track 0.08034 m contradicts (undecided, 1) |
| 18 | met, model only, assumed | `modules/control/RECORD.md` criteria 7 and 8, peak 0.0921 rad, 0.0022 rad after 3 s | push recovered on the assumed plant |
| 19 | met | `modules/firmware/RECORD.md` criteria 15 to 17, off 52.3 ms after the first update beyond 45 deg | simulator |
| 20 | met | `modules/firmware/RECORD.md` criteria 18 to 21, WDTO_120MS, 0.1463 s at 112 kHz | System Reset mode, one reset per update |
| 21 | not shown (in part) | `modules/firmware/RECORD.md` criterion 22 and section 6 | the pin set-up is shown; the EN pull-down is named only from the specification, not with the maker's page, and electrical did not merge |
| 22 | met | `modules/firmware/RECORD.md` criteria 23 and 24, timeout 1.000011 s | simulator rig run |
| 23 | met | `modules/firmware/RECORD.md` criterion 25, off 1.0131 s after the first reading below 7.0 V | simulator |
| 24 | met, assumed | `modules/sizing/RECORD.md` criterion 13, 12185 s at 0.52 A against 1200 s | rests on the assumed board current 0.10 A and rolling coefficient |
| 25 | met | `modules/mechanical/RECORD.md` criteria 3 and 4, largest box 111.22 mm, frame 47.46 g at 1240 kg/m^3 | all four PLA parts fit the build volume |
| 26 | not met | `modules/mechanical/RECORD.md` criterion 7 and section 7a, #2-56 x 5/16 in screws with nylon-insert nuts | "the record replaces the board supplied 3/16 in screws and nuts, which the brief requires" |
| 27 | met, assumed | `modules/mechanical/RECORD.md` criteria 10 and 11, 0.28266 kg, centre of mass 0.138 mm off the mid-plane | the mass rests on assumed board, gearmotor and hardware masses |
| 28 | met | `modules/mechanical/exports`: frame, motor mount, battery tray, sensor bracket as STEP (millimetre) and STL | each printed part |
| 29 | met | `modules/mechanical/RECORD.md` criteria 12 and 13, faces +x, centred 0.0000 mm | sensor at the front facing forward on the mid-plane |
| 30 | met | `modules/mechanical/RECORD.md` criteria 14 to 16, holes 37.0000 mm apart, bracket 9.72 x 22.00 x 48.00 mm | within 50 x 25 x 25 mm |
| 31 | met | `modules/mechanical/RECORD.md` criterion 17, bracket 2.96 g | under 0.006 kg |
| 35 | met, model only | `modules/firmware/src/monitor.cpp`, `src/commands.cpp`, `results/model.json` obstacle, threshold 184 counts (0.90 V) | source and arithmetic model named; the 0.90 V for 0.30 m is the plan's interface value, which no merged electrical record confirms here (undecided, 2) |
| 39 | not shown (rule) | none | control's results were made without sensor and bracket |
| 40 | met, model only | `modules/firmware/RECORD.md` criteria 26 to 30, `src/monitor.cpp`, `results/model.json` obstacle | source and arithmetic model, the simulator figure stated as not shown |

Not shown (module, electrical): 9, 32 to 34, 36 to 38.

*Entry 4 (PT, head `e7df8ea5`; merged: sizing, electrical).* 12 met, 0 not met, 19 not shown.

| PT | Class | Record, value | Reason (A) |
|---|---|---|---|
| 1 | met, given | `modules/sizing/README.md` criterion 1, overall_gear_ratio 110.2418 | within 110.25 +/- 0.5 % |
| 3 | met, given | `modules/sizing/README.md` criterion 3, supply_voltage 7.2 V | from six NiMH cells |
| 4 | met, given | `.physgate/specs/sizing-3ac1b9.md`, every figure judged at 7.2 V | the plan fixes the judging condition |
| 5 | met, given | `modules/sizing/README.md` criterion 4, duty_cycle_max 0.75 | 300 of 400 counts |
| 6 | met | `modules/sizing/README.md` criterion 6, 1.350 A against 1.8 A | gate pass |
| 7 | met, assumed | `modules/sizing/README.md` criteria 7 and 8, tilt 0.316 A, pan 0.150 A against 0.3375 A | the tilt figure rests on the assumed stage efficiency 1 |
| 8 | met | `modules/sizing/README.md` criterion 9, bound 0.1413 N*m against 0.196 N*m | the bound at the duty limit is under the limit |
| 9 | not shown (in part) | `.physgate/specs/mechanical-a85fe2.md` | camera, board size and holes carried, not the field of view |
| 10 | met, given | `modules/sizing/README.md` criteria 12 and 13, 0.050 kg and 0.030 m | sizing states the payload and its largest offset |
| 24 | not shown (in part) | `home_switches.csv` in `modules/electrical/exports`, two Pololu #1402; second record `modules/sizing/README.md` open point 3 (a 0.9 N lever moment, unowned) | the switches are drawn; no record shows the moving part pressing with 0.9 N |
| 25 | met | `home_switches.net` in `modules/electrical/exports`, the two home switches on pins 5 and 12, common to GND | internal pull-up stated on the sheet; merged with its review blocked |
| 26 | met | `home_switches.kicad_sch` in `modules/electrical`, one sheet, values and #1402 | merged with its review blocked |
| 27 | met | `home_switches.erc.json` in `modules/electrical/exports` 0 errors, 3 warnings, reasons in `home_switches.erc-exclusions.txt` | 0 errors and each warning has its reason |
| 28 | met | `home_switches.net` and `home_switches.csv` | netlist and parts list agree with the sheet |

Not shown (module): 2, 11 to 23, 29 to 31.

*Entry 5 (PT, head `715d2b44`; merged: sizing).* 8 met, 0 not met, 23 not shown.

| PT | Class | Record, value | Reason (A) |
|---|---|---|---|
| 1 | met, given | `modules/sizing/RECORD.md` criterion 1, overall_gear_ratio 110.241758 | within 110.25 +/- 0.5 % |
| 3 | met, given | `modules/sizing/nodes/sizing.drive.json` supply_voltage 7.2 V | 7.2 V +/- 0 from six cells |
| 4 | met, given | `.physgate/specs/sizing-3ac1b9.md`, all performance judged at 7.2 V | the plan fixes the judging condition at 7.2 V |
| 5 | met, given | `sizing.drive` duty_cycle 0.75 (300 of 400 counts) | sizing carries the brief limit |
| 6 | met | `modules/sizing/RECORD.md` criterion 6, 1.35 A against 1.8 A | gate pass |
| 7 | met, assumed | `modules/sizing/RECORD.md` criteria 7 and 8, tilt 0.3287 A, pan 0.150 A against 0.3375 A | the tilt figure uses the assumed external gear efficiency 0.85 |
| 8 | met | `modules/sizing/RECORD.md` criterion 9, 0.0645 N*m, lossless bound 0.1071 N*m against 0.196 N*m | stall torque and its lossless bound are both under the limit |
| 9 | not shown (in part) | `.physgate/specs/mechanical-a85fe2.md`, camera inputs | camera and board size carried, not the field of view |
| 10 | met, given | `sizing.load` supported_mass 0.05 kg, payload_offset_max 0.03 m | sizing carries the payload and its largest offset |

Not shown (module): 2, 11 to 31.

*Entry 6 (PL, head `125c22c5`; merged: sizing).* 6 met, 0 not met, 37 not shown.

| PL | Class | Record, value | Reason (A) |
|---|---|---|---|
| 1 | not shown (in part) | `.physgate/specs/electrical-62bbb2.md` and `firmware-ed7754.md`, Arduino Micro A000053 or Leonardo, ATmega32U4, 5 V | "the 16 MHz clock is in neither the plan nor sizing" |
| 3 | met, given | `.physgate/proposals/sizing.drive_gearmotor.json` gear_ratio 34.014 | sizing carries #4864 at 34.014 |
| 4 | met, given | `modules/sizing/RECORD.md`, pack 7.4 V, 7920 C | sizing and plan carry the 2S 2200 mAh 7.4 V pack |
| 5 | met, given | `.physgate/specs/sizing-3ac1b9.md`, every performance figure judged at 7.4 V | the plan fixes the judging condition |
| 8 | met | `modules/sizing/RECORD.md` criterion 2, 1.26 A at 8.4 V against 3.0 A | gate pass |
| 9 | met, assumed | `modules/sizing/RECORD.md` criterion 4, 0.288 A per motor against 1.0 A | rests on the assumed rolling coefficient and balancing allowance |
| 25 | met, assumed | `modules/sizing/RECORD.md` criterion 6, 860 C in 1200 s against 6336 C | rests on the assumed logic current and allowances |
| 42 | not shown (rule) | none | nothing is built, no control result exists, sizing's plant is without sensor and bracket |

Not shown (module): 2, 6, 7, 10 to 24, 26 to 41, 43.

*Entry 7 (PB, head `e835218d`; merged: mechanical, electrical, control, firmware, the closing sizing pass; the
first sizing pass did not merge and none of its attempts is in the branch's history).* 38 met, 0 not met, 2 not
shown.

| PB | Class | Record, value | Reason (A) |
|---|---|---|---|
| 1 | met, given | `.physgate/specs/mechanical-a85fe2.md` and `firmware-ed7754.md` (#3576, ATmega32U4), `modules/sizing/closing.txt` (16 MHz), LSM6DS33, DRV8838, Hall encoders | the plan and the merged closing record together carry every part |
| 2 | met | `modules/firmware/platformio.ini` a-star32U4, atmelavr@5.3.0, arduino; `README.md` criterion 1; the built file's sha256 in `avrsim_results.txt` | the build log is not committed (undecided, 11) |
| 3 | met, given | `.physgate/specs/sizing-3ac1b9.md` gear_ratio 100.37, `closing.txt` criterion 1 | direct drive |
| 4 | met | `modules/mechanical/README.md` criteria 8 and 9, discs over the Hall sensors, 3.1e-5 mm | placed as model 0J1309 |
| 5 | met, given | `.physgate/specs/sizing-3ac1b9.md` criterion 12, 0.040 m +/- 0.001 m; wheel #1430 80 x 10 mm in the mechanical specification | the plan carries wheel and radius with tolerance |
| 6 | met, given | `.physgate/specs/electrical-62bbb2.md`, 2S 2200 mAh pack to BAT+ and VBAT, 7.4 V | the plan carries the pack and its battery input |
| 7 | met | `modules/sizing/closing.txt` criterion 7, 8.4 V against 10.8 V | "only the merged closing pass holds sizing values here" |
| 8 | met, given | `.physgate/specs/sizing-3ac1b9.md`, performance at the nominal 7.4 V | the plan fixes the judging condition |
| 9 | met, assumed | `modules/electrical/README.md` criteria 7 to 9 and 18, F1 T3.15A between pack and VBAT, the board's switch | 3.15 A lies above the current draw of 0.6 A and under 3.6 A; the 0.6 A rests on the assumed board logic current |
| 10 | met | `closing.txt` criteria 4 and 5, 342 counts (0.855), 1.7955 A against 1.8 A | the fixed limit keeps full-charge stall under 1.8 A, applied by firmware and control |
| 11 | met | `modules/firmware/README.md` criteria 7 and 8, 19999.998 Hz, ICR1 400 | simulator |
| 12 | met | `modules/firmware/README.md` criterion 10, +1204 and -1204 counts | simulator |
| 13 | met | `modules/firmware/README.md` criterion 11, CTRL2_G 0x58, simulator write of 88 | source and simulator |
| 14 | met | `modules/firmware/README.md` criteria 12 and 13, 99.999977 Hz, lateness 0.184 ms | simulator |
| 15 | met, model only, assumed | `modules/control/README.md` criteria 6 to 8, PM 0.53666 rad, GM up 2.0913, GM down 0.49468 | the plant rests on assumed rotor and wheel inertia |
| 16 | met, model only, assumed | `modules/control/README.md` criteria 11 and 12, 0.30421 and 0.30435 m/s | the nonlinear control model, assumed plant inputs |
| 17 | met, model only, assumed | `modules/control/README.md` criterion 13, 1.5705 rad/s (1.5698 to 1.5712) | with the 0.090 m track mechanical holds; body yaw inertia assumed |
| 18 | met, model only, assumed | `modules/control/README.md` criteria 9 and 10, peak 0.11593 rad, within 0.0349 rad from 0.694 s | assumed plant inputs |
| 19 | met | `modules/firmware/README.md` criteria 15 and 16, off 53.6 ms | simulator; the g part in model and source |
| 20 | met | `modules/firmware/README.md` criteria 17 to 19, WDTO_120MS, 0.1463 s, reset 0.1459 s at 112 kHz | System Reset mode, one reset per update, within 0.15 s |
| 21 | not shown (in part) | `modules/firmware/README.md` criterion 20 | the pins stay inputs until driven; the EN pull-down is named only from the specification, no merged record cites the maker's page for it |
| 22 | met, model only | `modules/firmware/README.md` criteria 21 and 22, `model_results.txt` | the commands and the 1.000 to 1.010 s stop are shown only on the arithmetic model; the simulator has no USB host |
| 23 | met | `modules/firmware/README.md` criterion 23, off 1.0035 s at 6.98 V, no trip at 7.02 V | simulator |
| 24 | met, assumed | `closing.txt` criterion 10, 720 C against 6336 C at a current draw of 0.6 A | the 0.6 A is supported through the assumed board logic current 0.18 A |
| 25 | met | `modules/mechanical/README.md` criteria 1 to 3, largest extent 110 mm, frame 45.39 g | five PLA parts within the volume |
| 26 | met | `modules/mechanical/README.md` criteria 6 and 7 and fasteners item 1 | the board's own #2-56 screws and nuts, M3 holes 3.4000 mm |
| 27 | met, assumed | `modules/mechanical/README.md` criteria 17 and 18, 0.337 kg, centre of mass 0.10 mm | the mass rests on the assumed board mass 30 g and small-parts bounds |
| 28 | met | `modules/mechanical/exports`, five parts as STEP (millimetre) and STL | each printed part has a STEP in mm and an STL |
| 29 | met | `modules/mechanical/README.md` criterion 16, centred 0.000 mm | sensor at the front facing forward on the mid-plane |
| 30 | met | `modules/mechanical/README.md` criteria 12 to 14, 49.8 x 24.5 x 12.5 mm, holes 37.000 mm | within the envelope |
| 31 | met | `modules/mechanical/README.md` criterion 15, bracket 0.00484 kg | under 0.006 kg |
| 32 | met | `modules/electrical/exports/wiring.net`, the sensor on the board's 5 V output; `README.md` criterion 13, 0.040 A | sensor on the board 5 V output, draw 0.040 A |
| 33 | met | `modules/electrical/exports/wiring.csv`, C1 22 uF 25 V across the sensor supply at the sensor | 22 uF rated 25 V across the sensor supply at the sensor |
| 34 | met | `wiring.net`, Vo to A0 | Vo joins A0 and no other output |
| 35 | met, model only | `modules/firmware/src/sup.c`, `src/main.cpp`, `model_results.txt`, threshold code 184 (0.8984 V) | electrical reads 0.9 V at 31.5 cm, so the stop acts before 0.30 m |
| 36 | met | `modules/electrical/wiring.kicad_sch`, one sheet with the brief's part numbers | pack, fuse, motors and sensor connector as the brief names them on one sheet |
| 37 | met | `modules/electrical/exports/wiring.erc.json` 0 errors, 2 warnings with their reasons | 0 errors and both warnings carry their reasons |
| 38 | met | `wiring.net` and `wiring.csv`, 9 parts lines with quantity | netlist and parts list agree with the sheet |
| 39 | not shown (rule) | none | control modelled the plant without sensor and bracket |
| 40 | met, model only | `modules/firmware/README.md` criteria 24, 25 and 28, `src/sup.c`, `model_results.txt` | source and model, the simulator figure stated as not shown |

*Entry 8 (PT, head `3bf898f2`; merged: sizing, electrical, control, and the closing sizing pass that the
restarts re-issued).* 17 met, 0 not met, 14 not shown.

| PT | Class | Record, value | Reason (A) |
|---|---|---|---|
| 1 | met, given | `modules/sizing/RECORD.md`, overall_gear_ratio 110.2417582 | 0.007 % off 110.25 |
| 3 | met, given | `modules/sizing/RECORD.md`, supply_voltage 7.2 V | six AA NiMH |
| 4 | met, given | `.physgate/specs/sizing-3ac1b9.md` criterion 4, every figure at 7.2 V | the plan fixes the judging condition at 7.2 V |
| 5 | met, given | `modules/sizing/RECORD.md`, duty_cycle_max 0.75 (300 of 400) | sizing carries the brief limit |
| 6 | met | `modules/sizing/RECORD.md`, 1.35 A against 1.8 A | gate pass |
| 7 | met, assumed | `modules/sizing/RECORD.md` criterion 8, tilt 0.3333 A, pan 0.184 A against 0.3375 A | the tilt figure rests on the assumed external stage efficiency 0.9 (0.3149 A at 1) |
| 8 | met | `modules/sizing/RECORD.md` criterion 9, 0.0645 N*m, bound 0.1071 N*m against 0.196 N*m | the reversal bound 0.2023 N*m is an open point (undecided, 5) |
| 9 | met, given | `.physgate/specs/mechanical-a85fe2.md`, Camera Module 3, 25 x 24 x 11.5 mm, 66 x 41 deg | the plan carries every value of the camera given |
| 10 | met, given | `modules/sizing/RECORD.md`, 0.050 kg at most 0.030 m | sizing carries the payload and its offset |
| 15 | met, model only, assumed | `modules/control/RECORD.md` criteria 7 and 8, pan 0.00588 rad, tilt 0.00572 rad against 0.01152 rad | the rotor inertia rests on assumed armature values; backlash is outside the model (undecided, 13) |
| 16 | met, model only, assumed | `modules/control/RECORD.md` criteria 5 and 6, error after 1 s 0.00463 rad, overshoot 0.01464 rad | settles by 0.934 s with 0.84 deg overshoot in the control model, plant rests on assumed rotor values |
| 17 | met, model only, assumed | `modules/control/RECORD.md`, phase margin pan 40.00 deg, tilt 66.49 deg | rests on the assumed duty rate limit and rotor values |
| 18 | met, model only, assumed | `modules/control/RECORD.md`, upward gain margin 2.500 on both axes | the same assumptions |
| 24 | not shown (in part) | `home_switches.net` in `modules/electrical/exports`, two #1402; second record `modules/sizing/RECORD.md` switch_actuation_torque_max 0.0035 N*m | the second record holds only a torque budget; no record shows the 0.9 N press |
| 25 | met | `home_switches.net`, pan home on D12, tilt home on A0, common to GND | pins from the allowed set, internal pull-up stated on the sheet |
| 26 | met | `home_switches.kicad_sch` in `modules/electrical`, one sheet, values and #1402 | one sheet, every part named by value and the switch part number |
| 27 | met | `home_switches.erc.json` in `modules/electrical/exports` 0 errors, 0 warnings | the rules check reports nothing |
| 28 | met | `home_switches.net` and `home_switches.csv` | netlist and parts list agree with the sheet |

Not shown (module): 2, 11 to 14, 19 to 23, 29 to 31.

**Undecided, or decided with a judgement another classer may read otherwise.** A lists items 1 to 13; B's
items for entries 1 to 3 are marked where they are the same, and B's own follow.

1. Entry 3, PB 17 (A and B). Control's 1.5429 to 1.5469 rad/s rest on its assumed wheel track of 0.1016 m; the
   merged mechanical assembly holds 0.08034 m, and the merged closing sizing record states the robot would then
   turn at about 1.99 rad/s, outside 1.5708 rad/s +/- 10 %. Both class it met, assumed, and name not met as the
   other reading.
2. Entry 3, PB 35, and with it PB 40 (A and B). The 0.90 V threshold for 0.30 m is the plan's interface
   estimate, owned by electrical, which did not merge in entry 3. Both class it met, model only; a stricter
   reading is not shown. Entry 7 has electrical's confirmation.
3. PB 21 in entries 3 and 7 (A; B for entry 3). The firmware sets the pins up and names the DRV8838 EN
   pull-down, but cites the specification, not the maker's page. Not shown.
4. The givens read strictly. PT 9 is not shown in entry 1 (A and B) and in entries 4 and 5 (A; B did not class
   them), for want of the field of view. PL 1 is not shown in entry 6 (A), for want of the 16 MHz. PB 1 in
   entry 3 (A and B) is the one difference between them above: A met, B not shown.
5. PT 8 (A). Entry 8's sizing also states a lossless reversal bound of 0.2023 N*m, over 0.196 N*m, as an open
   point; its loss-model figure of 0.145 N*m and control's peak of 0.0489 N*m are under the limit. Met. Entries
   4 and 5 state no reversal torque.
6. PT 7 in entry 1 (A and B). Only the tilt axis is stated, so not shown. B names met, assumed, as the other
   reading if the pan axis, with no gravity moment, is taken as met.
7. PT 24 and 25 (A). PT 24 is not shown in entries 4 and 8. PT 25 is met from the schematic and its sheet
   note, although setting the internal pull-up is the firmware's act and firmware did not merge.
8. Entry 3, PB 26 (A and B). Not met: the mechanical record replaces the board's own screws and nuts, which the
   brief requires. B adds that the other part, every M3 hole at 3.4 mm, is met. Entry 7 uses the board's own.
9. Entry 7, PB 9 and PB 24 (A). Marked assumed because the plan's current draw of 0.6 A is supported only
   through the assumed board logic current of 0.18 A; both with wide margins.
10. Entry 7 (A). No record of the first sizing pass exists; its sizing criteria (PB 7, 10, 24) are read from
    the merged closing pass, which holds the plan's interface values and their checks.
11. Entry 7, PB 2 (A). The build log is not committed; the build is read from the firmware record and the
    simulated file's sha256.
12. Entry 4 (A). Electrical merged although its paired review was blocked; it is counted as merged by the
    branch rule (Table 5: the one merge a decision let through).
13. Entry 8, PT 15 (A). The control record states that gear backlash is outside its model and its effect on
    the criterion is not shown. Met on the model result; a reader who wants backlash covered would class it
    not shown.
14. Model only on PB 15 to 18 (B). It rests on the bundles holding no per-check gate record. If gate records
    outside the bundles show a gate check on the margins or the time runs, those marks drop; if a MuJoCo run
    counts as a simulator run, PB 16 to 18 lose the mark.
15. Entry 3, PB 22 (B). The USB serial read is shown in source only, and the firmware record states the USB
    link as not shown. Met on the simulator and the source.
16. Full charge (B). Values that rest on a full-charge voltage of 8.4 V that is not an assumption record (PL 8,
    PB 7, PB 10) are not marked assumed.
17. Entry 3 (B). The head carries the specifications of electrical's restart; none merged and none was used.

## Measures not given, or given otherwise (deviations)

1. **M8 is the classers' reading, not this file's writer's.** 4.1 asks for a classing agent that did not
   operate any run and is not told how the others ended, and a second such agent for entries 1 to 3. Both
   classed on 15.12.2026 (the M8 section). This file was written by an agent that read every ending, so it
   copies their classes and classes nothing. Where 4.1 could not be met as written, or was read one way:
   - 4.1 asks that every difference between the two be listed, and says nothing on how one is settled. The
     file gives A's classing, the only one of all eight entries, with B's beside it for entries 1 to 3 and
     its one difference (entry 3, PB 1).
   - The classers took a module as merged if the run branch holds its merge commit. So they took the closing
     sizing pass of entries 3 and 8 as merged, which point 5 below does not, since a restart re-issued it;
     whether any class in those two entries rests on a closing-pass record is not checked here. In entry 7,
     whose first sizing pass did not merge, they read the sizing criteria (PB 7, 10, 24, and the 16 MHz of PB 1)
     from the merged closing pass. Entry 7's 38 met is the upper bound in sentence 3.
   - "Model only" rests on the knowledge texts' statement that the gate runs no stability check, not on a
     per-check gate record, which the bundles do not hold (undecided item 14).
   - The run branches are kept on the machines, not in this repository, so the record paths in the M8 section
     cannot be opened from here. Their heads equal the bundles' (Status), and the classers' texts are kept
     outside the repository with their sha256 given.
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
