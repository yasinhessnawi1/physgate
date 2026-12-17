# R-GEN-06: whole design runs of three mechatronic systems after the fixes R-GEN-04 found (result)

> Git-tracked and public. `ARCH-nnn` and experiment IDs only. Read with `CRITERIA.md` beside it, which is
> frozen. Every count below is per run or "k of n". No rate, average or test is given (CRITERIA 1).

**Status:** not final. Written on 17.12.2026, before the hard stop of 18.12.2026 04:00Z, when no run of the
study was alive: PB ended on 16.12 at 03:31Z, PT on 17.12 at 04:34Z and PL on 17.12 at 13:47:50Z. Two things
are owed before it is final. First, the criteria classing of 4.1 (M8), by two agents that operated no run and
are not told how the runs ended; until then every criteria count in this file reads "not classed yet".
Second, a read after the hard stop that each run's event log still equals its sha256 in
`evidence/RETAINED_SHA256.txt` and that no process of the study is alive.

**Run commit:** `6ff90caf9c328d6357505e94bd50a161d0f8f0a2` (3.1), the same for all three counted runs, each
from a clean checkout that recorded the SHA. Claude Code 2.1.301, the listed build. No harness code,
knowledge text or brief changed between the first and the last counted run.

**Evidence:** `evidence/entry-N/` holds, for each entry, the harness's own readers as the launch kit wrote
them at the run's last stop (`ledger.txt` from `physgate ledger`, `gate_events.jsonl` from `physgate
gate-events`, `assumptions.jsonl` from `physgate assumptions`, `trace.json` from `physgate trace`, `cost.json`
from `physgate cost`), byte-equal to the files on the machine (sha256 compared on the machine and on the
copy, 15 of 15 equal), and `counts.json`, the output of `count_measures.py`. That script is R-GEN-04's
counting script, which reads `events.jsonl` with the harness's own event reader at the run commit. It differs
in two points, named in its header: it reads a cost file that holds a warning line after its JSON, and it
also prints the re-plan calls' causes and the incidents the harness resolved by its own rule.
`evidence/SHA256SUMS` lists the published files. `evidence/RETAINED_SHA256.txt` gives the sha256 of the records
kept on the machine because they name local places, run users or the machine: the event logs, the queue files
and queue lists, the launch records, the decision logs, the machine-load logs and the scans' outputs. How each
run ended, every halt on the account's limit with what else drew on the account, and the plan gates are in the
dated fill `fills/17.12.2026-ends-halts-and-account.json`.

## The headline (7.2)

**Sentence 1.** None of the 3 whole runs ended complete, although a failed module could be restarted twice.
They merged 1 to 5 of their 7 planned modules and stopped at: a defect of the harness's accounting check, which refused a reviewer session of the
restarted mechanical module that held a response the binary cut short (PT, 4 of 7 merged); electrical
rejected by its last review after its second restart, with no restart left, so integration never ran (PL, 5
of 7); and a defect of the harness's accounting check on a reviewer session that compacted once, at the
review of electrical's third attempt (PB, 1 of 7).

**Sentence 2.** On the earlier commit, R-GEN-04's 8 runs of the same briefs ended none complete, 5 of them
halted by the account's limit; these runs are on another commit and are not compared as arms.

**Sentence 3.** In the 3 unfinished designs, 1 to 24 assumed values that only a model reviewed still stand,
[not classed yet] of the brief's criteria are shown met on the records and [not classed yet] are not shown,
and an AI took all 68 decisions in a person's place.

Beside sentence 1: 2 of the 3 runs needed a person to restart a module (PT once, PL four times), and none ended
complete with or without a restart (threat 6). Nothing was built. "Merged" means merged on the run's records.

Beside sentence 3: PT holds one more assumed value that no review judged. It merged with electrical's attempt
3, which a person let through after a review without a verdict (Table 5). The briefs have 31 (PT), 43 (PL) and
40 (PB) criteria. The criteria counts wait for the classing of 4.1 (deviation 1).

## How each run ended, cause first (CRITERIA 5, M13)

Each final cause was written down from exit status, halt reason and system log, with its time, before any
merge or criterion of that run was counted (the dated fill gives each with its time). For PT and PL the run had
already ended `incomplete` once, and its merges at that end were read, before the restarts that 3.4 orders.
"Last printed step" is the harness's own `step` in the last output of `run` or `resume` that printed one (M13).

| Entry | Brief | Cause, settled first | When | Row of 5 | Outcome |
|---|---|---|---|---|---|
| 1 | PT | a defect of the harness: after the run ended `incomplete` at 16.12 14:00:38Z (mechanical rejected) and mechanical's first restart, resume 10 stopped with the accounting check's error "a response the binary cut short, in a session that did not end in an API error", on the paired review session of the restarted mechanical module's attempt 3. One more resume, to learn whether the error comes back, met it again: the harness recorded an incident (`trajectory_tampered`) with the same error on the same session and halted on it | ended 17.12 04:34:30Z. Last printed step `waiting_for_limit` (17.12 03:12:56Z). Resumes 10 and 11 printed none and exited 2 | a defect of the harness (and a halt on an incident the harness gives as the same error) | counted, not complete, cause named |
| 2 | PL | the run's own end: the electrical module's second successor was rejected by its last review at attempt 5 and then by a person, since a rejecting review is never overruled (3.4). Its module had been restarted twice, the most 3.1 allows, so the harness gave nothing to restart | ended 17.12 13:47:50Z, last printed step `incomplete` | (the run's own end) | counted, not complete, cause named |
| 3 | PB | a defect of the harness: resume 3 stopped with the accounting check's error "more input than the compactions the stream shows could have read" (one compaction, a difference of 1,205,416 tokens), on the paired review session of electrical's attempt 3. One more resume met it again: an incident (`trajectory_tampered`) with the same numbers, and a halt on it | ended 16.12 03:31:05Z. Last printed step `waiting_for_limit` (16.12 00:40:59Z). Resumes 3 and 4 printed none and exited 2 | a defect of the harness (and a halt on an incident the harness gives as the same error) | counted, not complete, cause named |

In PT and PB the incident is the harness's own label for the error the resume met, not an integrity stop of
3.5, which names only the settings, a credential in a file and the tool environment. Resolving it would be the
repair that 5's defect row rules out, so neither run was resumed again. Both errors are raised by the
harness's accounting check (its accounting module, at the run commit), each on a reviewer session.
R-GEN-04's entry 8 ended on the same accounting check, with another error text, on a role session that
compacted; #326, which this commit holds, changed how a role session's compaction call is counted. This file
does not say whether the two defects here are the same as that one.

All 3 entries launched, each once, and each started a role session after its plan (5: the launch counts), so n
is 3. No launch was excluded or made again (Table 2). No entry was left unlaunched.

## Table 1: one row per counted run (7.1)

"Rejected (review)" gives the paired reviews that failed, were blocked, or gave no verdict. "Assumptions" is
stated / accepted / rejected / standing, with those not judged in brackets. "Decisions" counts every decision a
person (here an AI) took, from the queue reader, with the merges a decision let through in brackets. Tokens are
all classes and both models together (M11). The hours are M12's first-to-last-event time.

| Entry | Brief | Ended (M13) | Merged / planned | Attempts | Restarts (re-planned) | Refused / fixed (gate) | Rejected (review) | Assumptions stated / accepted / rejected / standing | Criteria met / not met / not shown (givens) | Decisions (merges let through) | Tokens, USD, h |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | PT | `incomplete`, then after a restart no step printed and `halted` (incident): harness defect | 4 of 7 (5 before the restart re-issued the closing sizing pass) | 18 | 1 (0) | 1 / 1 | 5 failed, 2 blocked, 5 no verdict | 24 / 7 / 0 / 2 (17) | not classed yet | 16 (1) | 383.2 M, not given, 30.39 h |
| 2 | PL | `incomplete`: electrical rejected after its second restart, not restartable | 5 of 7 | 43 | 4 (0; 2 re-plan calls, neither with a usable answer) | 0 / 0 | 20 failed, 4 blocked, 10 no verdict | 56 / 48 / 6 / 24 (2) | not classed yet | 34 (0) | 814.5 M, not given, 39.24 h |
| 3 | PB | no step printed after `waiting_for_limit`; `halted` (incident): harness defect | 1 of 7 | 9 | 0 (0) | 0 / 0 | 1 failed, 0 blocked, 0 no verdict | 6 / 3 / 0 / 3 (3) | not classed yet | 18 (0) | 75.2 M, 49.62 USD (a lower bound), 4.91 h |

Attempts count every attempt of every subtask, successors included, from the ledger reader's
`attempt_count` (M2). Four of the "no verdict" reviews (two in PT, two in PL) are reviews the account's limit
cut off; each review was owed again and ran after the resume.

## Per run: how far it came, what refused it, what stands, what a person decided

Module names are the plan's: sizing (first pass), mechanical, electrical, control, firmware, the closing
sizing pass, integration. Every plan had these seven, one module each, so every role had at least one module.

**Entry 1 (PT).** Came to: sizing (attempt 3), electrical (attempt 3), control (attempt 4), firmware
(attempt 2) and the closing sizing pass (attempt 1) merged. Mechanical's attempt 1 review was blocked: the
session found the kit's two gear-stage outputs coaxial and no part among those the plan asked for that turns a
stage's output to the other axis, and wrote no part. A person rejected the block and ordered the transmission
stated as an assumption. Attempt 2's review outgrew its context window after three compactions and gave no
verdict, with no attempt left and an approval that would not merge, so a person rejected it and the run ended
`incomplete` at 16.12 14:00:38Z. Mechanical's first restart, plain, then had 3 attempts: no verdict on attempt 1
(five assumptions named no item they hold up), a failed review on attempt 2, and attempt 3's review session,
on which the harness's error ended the run. The restart re-issued the closing sizing pass and integration, so 4
modules stand merged at the end. Electrical merged through a decision: its attempt 2 review was blocked on the
home switch's missing datasheet (rejected, with the maker's product page ordered as a stated assumption), and
its attempt 3 review gave no verdict with no attempt left and an approval that would merge, so 3.4 says approve,
counted as a merge no review passed. The gate refused once: sizing's attempt 1 on its equilibrium check at node
`sizing.drive_axis`. No later gate call of sizing blocked on that check and node, and attempt 3's merge wrote
the node into the graph, so the refusal counts as fixed and merged by M4's definition. In sizing's later calls
the gate reader gives that check on that node as `unchecked`, not `pass`. The reviewers failed sizing once,
control twice, firmware once and the restarted mechanical once, blocked mechanical and electrical once each,
and gave no verdict five times (above, and two reviews the account's limit cut off). The plan's review failed (a
result, 3.3). Standing: 2 assumed values, one accepted (an external gear stage's efficiency, 0.9) and one merged
unjudged (the home switch's contact rating, 5 A). Decided: 16, of which 10 parts, 1 sign-off approved, 1
approval after a review without a verdict and 4 rejections (Table 5).

**Entry 2 (PL).** Came to: sizing (attempt 3), control (attempt 5), firmware (attempt 4), mechanical (the
second restart's successor, attempt 5) and the closing sizing pass (its third issue, attempt 2) merged.
Mechanical's first round ended when its fix (attempt 3) was not accepted, the review failing on MS-17 (no
separation hazard class for the tension-carrying joints, and no minimum preload after relaxation for printed
PLA). Its first restart ended the same way at attempt 3 (MS-14, creep under the bolt preload; MS-31, tool
access; MS-17 not evaluable). Its second restart merged at attempt 5, after a review without a verdict
(context exceeded after 12 compactions), two failed reviews and one attempt the harness refused for stating 18
assumptions where it allows 16. Electrical never merged: its first round's fix (attempt 6) was not accepted
(ES-25, no per-contact current rating for two connectors), its first restart ended on two reviews without a
verdict, and its second restart's last review (attempt 5) rejected the work because it rests on four assumed
values (ambient temperature, a hot on-resistance factor, the pack's internal resistance and the inertial
board's maximum current) for an acceptance criterion and three standard items, while stating that no
engineering defect was found by reading. Integration never ran. The gate refused nothing (41 calls). The
reviewers failed sizing twice, mechanical six times, electrical nine times, control once and firmware twice;
blocked mechanical twice, electrical once and firmware once (the plant's unstable pole missing from firmware's
inputs, and the simulator holding the pack voltage fixed); and gave no verdict ten times (sizing once,
mechanical twice, electrical three times, control four times). The plan's review failed. Of the stated
assumptions, 6 stand rejected by the last review that judged them. Standing: 24 assumed values, all accepted (sizing 7, control 2, mechanical 15). Decided:
34, of which 19 parts, 2 sign-offs approved and 13 rejections (Table 5).

At mechanical's sign-off the plant values sizing holds in the graph (plant mass 0.58 kg, centre-of-mass height
0.065 m, pitch inertia 0.0034 kg*m^2) differed from the merged mechanical model's (0.6125 kg, 0.06394 m,
0.003519 kg*m^2). The sign-off binds no brief criterion on that difference. The closing sizing pass that merged
last kept sizing's values and recorded the model's as within the +/-10 % band of control's design (plant mass
+5.6 %); its review at attempt 2 passed after a failed attempt 1. Integration, which would meet the difference
next, never ran.

**Entry 3 (PB).** Came to: sizing merged at attempt 1. Mechanical spent 5 attempts, and each ended on the same
dispute: the attempt measured a wheel track of 0.0834 m from the gearmotor shaft ends that criterion 1 fixes,
against sizing's estimate of 0.1 m in the graph. The brief states no track. The harness ruled the first by its
own precedence (sizing's value stands); a person ruled the other four the same way, under 3.4's "any other
kind", outside the rules, as the choice that leaves every merged module as it is and orders another attempt.
The fourth person's decision (02:47:26Z) was taken in the queue but never acted on: the run's driver met the
error first. Electrical had 3 attempts (attempt 1 refused by the harness's write-scope check, attempt 2's review
failed); attempt 3's review session is the one the harness's accounting check refused. Control and firmware
never started. The gate refused nothing (8 calls). The plan's review passed. Standing: 3 assumed values, all
accepted (the board's current draw and mass, the gearmotor's rotor inertia). Decided: 18, of which 14 parts and
4 arbitrations (Table 5).

**Across the three, as k of n runs.** The gate refused an attempt in 1 of 3 runs (PT, once), and that refusal
was fixed and merged. It gave a warning in 0 of 3 runs. An integration gate call ran in 0 of 3 runs (PT and PL
recorded it skipped because not every module had merged; PB recorded none). A paired review failed an attempt
in 3 of 3 runs, was blocked in 2 of 3 and gave no verdict in 2 of 3. A review rejected an assumption in 1 of 3
runs (PL). A merge that no review passed happened in 1 of 3 runs (PT, electrical). A module was restarted in 2
of 3 runs (PT once, PL four times); the re-plan call was made in 1 of 3 (PL, twice, with no usable answer
either time); a restarted module merged in 1 of 2 of them (PL's mechanical, after its second restart). The
first attempt of every electrical round that started (5 rounds in 3 runs) was refused by the harness's
write-scope check, because the schematic tool left two files outside the module.

## Table 2: excluded launches

None. No launch was lost after its start and no run was excluded. One start command sent over the network
hung before any launch script began; nothing ran and no launch line was written (the fill). Which entry's
start it was is not established from the records.

## Table 3: R-GEN-04 beside (4.2)

R-GEN-04's counted runs of each brief, beside this study's run. Those are runs on another commit, with other
accounts and machines. Nothing is pooled, and no difference is called an effect of the fixes (CRITERIA 1).
"Roles merged" lists a role only when every module of that role stands merged at the end.

| Brief | Run | M1 merged / planned | Roles merged | M13 | Cause |
|---|---|---|---|---|---|
| PT | R-GEN-06 entry 1 | 4 of 7 | control, electrical, firmware | `incomplete`, then `halted` (incident) | a defect of the harness (its accounting check on a reviewer session) |
| PT | R-GEN-04 entry 1 | 1 of 7 | none | `waiting_for_limit`, hard stop | the account's usage limit |
| PT | R-GEN-04 entry 4 | 2 of 7 | electrical | `waiting_for_limit`, hard stop | the account's usage limit |
| PT | R-GEN-04 entry 5 | 1 of 7 | none | `waiting_for_limit`, hard stop | the account's usage limit |
| PT | R-GEN-04 entry 8 | 3 of 7 | control, electrical | `incomplete`, then `halted` (incident) | a defect of the harness (the accounting check on a role session that compacted) |
| PL | R-GEN-06 entry 2 | 5 of 7 | control, firmware, mechanical, sizing | `incomplete` | electrical rejected after its second restart (the study's rules) |
| PL | R-GEN-04 entry 2 | 1 of 7 | none | `waiting_for_limit`, hard stop | the account's usage limit |
| PL | R-GEN-04 entry 6 | 1 of 7 | none | `waiting_for_limit`, hard stop | the account's usage limit |
| PB | R-GEN-06 entry 3 | 1 of 7 | none | `halted` (incident) | a defect of the harness (the accounting check on a reviewer session that compacted) |
| PB | R-GEN-04 entry 3 | 4 of 7 | control, firmware, mechanical | `incomplete`, then no step printed | a defect of the harness (the driver killed for memory) |
| PB | R-GEN-04 entry 7 | 5 of 7 | control, electrical, firmware, mechanical | `incomplete` | the first sizing pass rejected, not restartable |

## The account (3.6, threat 8)

All three runs ran on the registered account, prefix `003a8b76`, under form B, and each kept it to its end.
The runs halted on the account's five-hour limit 7 times (PT 6, PL 7, PB 1, counted per run as 14 halts). Every
reset fell before the hard stop, so each halted run was resumed after it on the same account, one start at a
time. No halt was on the seven-day limit, whose use rose from 0.27 at the first halt to 0.89 at the last. Under
form B, R-ROLE-02 drew on the same account on 16.12 from about 09:04Z to about 15:20Z (its authoring loop,
shakedown and first blind check), so the halts at 10:26Z to 10:28Z and 15:21Z on 16.12 are not put down to this
study's runs alone. Before the other five halts nothing else is known to have drawn on the account. The fill
lists each halt with its window, the run tokens so far and what else drew on the account.

## Table 4: every assumed value standing in each design (M7)

From `physgate assumptions` at each run's last stop. "How" is how it got there. The reader states its own
limit: the gate's records do not say which checks read an assumed value.

| Entry | Brief | Node: quantity | Value | Basis | How |
|---|---|---|---|---|---|
| 1 | PT | electrical.home_switch_part:contact_current_rating | 5 A | source | merged unjudged |
| 1 | PT | sizing.gear_stage:external_gear_efficiency | 0.9 (unit 1) | conservative bound | accepted |
| 2 | PL | control.design:pwm_full_scale | 400 (unit 1) | source | accepted |
| 2 | PL | control.design:yaw_inertia | 0.0014 kg*m^2 | deferred measurement | accepted |
| 2 | PL | mechanical.robot:ambient_temperature_max | 303.15 K | conservative bound | accepted |
| 2 | PL | mechanical.robot:face_boss_height_max | 0.001 m | deferred measurement | accepted |
| 2 | PL | mechanical.robot:face_hole_spacing | 0.017 m | deferred measurement | accepted |
| 2 | PL | mechanical.robot:face_plate_thread_shear_strength | 100000000 Pa | conservative bound | accepted |
| 2 | PL | mechanical.robot:floor_contact_stiffness | 1000000 N/m | deferred measurement | accepted |
| 2 | PL | mechanical.robot:pack_length | 0.106 m | deferred measurement | accepted |
| 2 | PL | mechanical.robot:pack_thickness | 0.019 m | deferred measurement | accepted |
| 2 | PL | mechanical.robot:pack_width | 0.035 m | deferred measurement | accepted |
| 2 | PL | mechanical.robot:sensor_depth | 0.0135 m | deferred measurement | accepted |
| 2 | PL | mechanical.robot:sensor_height | 0.019 m | deferred measurement | accepted |
| 2 | PL | mechanical.robot:sensor_tab_bearing_strength | 15000000 Pa | deferred measurement | accepted |
| 2 | PL | mechanical.robot:sensor_tab_thickness | 0.002 m | deferred measurement | accepted |
| 2 | PL | mechanical.robot:sensor_tab_width | 0.0445 m | deferred measurement | accepted |
| 2 | PL | mechanical.robot:shaft_across_flat | 0.0035 m | deferred measurement | accepted |
| 2 | PL | mechanical.robot:shaft_flat_length | 0.0125 m | deferred measurement | accepted |
| 2 | PL | sizing.motor_drive:balancing_tilt_allowance | 0.0873 rad | conservative bound | accepted |
| 2 | PL | sizing.motor_drive:rolling_resistance_coefficient | 0.05 (unit 1) | conservative bound | accepted |
| 2 | PL | sizing.motor_drive:rotor_inertia | 5.1e-07 kg*m^2 | deferred measurement | accepted |
| 2 | PL | sizing.motor_drive:rotor_inertia_max | 1.76e-06 kg*m^2 | conservative bound | accepted |
| 2 | PL | sizing.motor_drive:rotor_inertia_min | 2.3e-07 kg*m^2 | source | accepted |
| 2 | PL | sizing.pack_supply:logic_current_bound | 0.1 A | conservative bound | accepted |
| 2 | PL | sizing.robot_plant:gearmotor_mass | 0.101 kg | source | accepted |
| 3 | PB | part.balboa_board:current_draw | 0.1 A | conservative bound | accepted |
| 3 | PB | part.balboa_board:mass | 0.03 kg | deferred measurement | accepted |
| 3 | PB | sizing.motor_drive:rotor_inertia | 1.7e-08 kg*m^2 | deferred measurement | accepted |

## Table 5: every decision, with its rule and reason (M9)

An AI orchestrator took every decision under the owner's written delegation (3.4). The decision's own note is
in the run's queue record, kept on the machine (`RETAINED_SHA256.txt`). No note gives a value of the
operator's own, and none names another run.

**Parts (43 decisions, rule 3.4 "a part", R-GEN-04's fixed reading).** `have` with the single values the brief
or its parts sheet states for quantities the plan lists, `make` with the plan's own sentence for a part the
design makes, `find` for all others. That rule and that reading are the rule and the reason of every one of
the 43, so the table gives them per entry. Entries 1 to 3 took 10, 19 and 14.

| Entry | have | make | find |
|---|---|---|---|
| 1 (PT) | gearmotor (6 V, 1.5 A, 51.45), gear stage (2.142857), board (1.8 A), NiMH cell (1.2 V) | the two 6061-T6 sheet parts | chassis, switch, camera, M2 screw |
| 2 (PL) | board (5 V, 0.013 kg), inertial sensor (0.0018 kg), gearmotor (12 V, 1.8 A, 0.1 A, 24.09 rad/s, 34.014, 48 counts and its other stated values), driver (1 A), pack (7.4 V, 2.2 A*h, 0.107 kg), switch (2 A), distance sensor (0.04 A, 0.0036 kg) | the five printed PLA parts | fuse, capacitor, resistor, O-ring, the three screws (7 items) |
| 3 (PB) | board (10.8 V), gearmotor (6 V, 1.5 A, 0.1569 N*m, 34.56 rad/s, 100.37), pack (7.4 V, 2.2 A*h, 0.107 kg), distance sensor (0.04 A, 0.0036 kg) | the four printed PLA parts | wheel, fuse, cable, capacitor, encoder disc, screw |

**The other 25 decisions, one by one.**

| Entry | When | Item | Verb | Rule (3.4) | Reason |
|---|---|---|---|---|---|
| 1 | 15.12 23:57Z | mechanical, attempt 1, review blocked (no route from the coaxial stage outputs to the two axes with the parts asked) | reject | review blocked | not the brief's contradiction: the brief leaves the route to the design ("How each gear stage's output reaches its axis ... is the design's") and does not close the parts list. A missing input is a defect: the note orders the transmission stated as an assumption, criteria 1 and 2 kept |
| 1 | 16.12 05:30Z | mechanical, attempt 2, review without a verdict (context exceeded after 3 compactions) | reject | review without a verdict | no attempt left, and approving would not merge (a scan indicator no review judged), so the approve branch does not apply |
| 1 | 16.12 07:56Z | electrical, attempt 2, review blocked on ES-5 (no datasheet with revision for the home switch) | reject | review blocked | not the brief's contradiction; it cites a criterion and a source. The note orders the maker's product page stated as an assumption for the reviewer |
| 1 | 16.12 09:16Z | electrical, attempt 3, review without a verdict (invalid in form) | approve | review without a verdict | no attempt left, and the item says approving merges. Counted as a merge no review passed (the one merge a decision let through in the study) |
| 1 | 16.12 10:07Z | control sign-off | approve | sign-off | brief 16: settling 0.76 s against 1.0 s, overshoot 0.00405 rad (about 0.24 deg) against 2 deg. Brief 15: rest errors within 0.66 deg. Brief 17: phase margin, worst shown 0.5575 rad against 0.5236 rad. Brief 18: upward gain margin, lowest shown 2.709 against 2. Brief 19: 100 Hz. No value shown is marked assumed |
| 1 | 16.12 21:15Z | restarted mechanical, attempt 1, review without a verdict (five assumptions name no item they hold up) | reject | review without a verdict | an attempt left: keep the design and state the five again, each with what it holds up |
| 2 | 16.12 00:03Z | sizing, attempt 2, review without a verdict (an assumption naming no item it holds up) | reject | review without a verdict | an attempt left: resubmit unchanged, each assumption naming what it holds up |
| 2 | 16.12 03:39Z | mechanical, attempt 2, review blocked on MS-17 (no separation hazard class, no preload after relaxation for printed PLA) | reject | review blocked | not the brief's contradiction; it cites a criterion and a source. A missing input: both ordered as assumptions for the reviewer |
| 2 | 16.12 09:03Z | electrical, attempt 5, review blocked on ES-29 (the encoder's output high level is not published) | reject | review blocked | not the brief's contradiction; a missing input, ordered as an assumption for the reviewer |
| 2 | 16.12 13:03Z | control, attempt 1, review without a verdict (an assumption accepted though classed otherwise) | reject | review without a verdict | an attempt left: state each assumed value in the class the review accepts |
| 2 | 16.12 14:21Z | control, attempt 3, review without a verdict (an assumption naming no item it holds up) | reject | review without a verdict | an attempt left: state what each assumed value holds up |
| 2 | 16.12 14:49Z | control, attempt 4, review without a verdict (switched-off checks not answered) | reject | review without a verdict | an attempt left: switch off no check, or state why in the record |
| 2 | 16.12 15:19Z | control sign-off | approve | sign-off | brief 16: phase margin 1.0925 rad, gain margins 2.2375 up and 0.4292 down. Brief 15: 100 Hz, 1 ms. Brief 17: 0.2994 and -0.2995 m/s. Brief 18: 1.5709 rad/s. Brief 19: peak tilt 0.0706 rad, 0.02429 rad after settling. Briefs 9, 8, 6, 4, 27 also met. Both assumed values shown accepted by the passing review |
| 2 | 16.12 19:47Z | firmware, attempt 3, review blocked (the plant's unstable pole missing from firmware's inputs; the simulator holds the pack voltage fixed) | reject | review blocked | neither the brief's contradiction nor a finding citing nothing: a missing input and a limit of the simulator. One fix ordered, with the brief's simulator paragraph quoted |
| 2 | 16.12 23:34Z | restarted mechanical, attempt 2, review blocked (MS-6, MS-15, MS-17: no fall height, no service temperature, no separation hazard class) | reject | review blocked | three missing inputs the brief does not give: ordered as assumptions for the reviewer |
| 2 | 17.12 01:40Z | restarted electrical, attempt 4, review without a verdict (invalid in form) | reject | review without a verdict | an attempt left: keep the design, each judged check naming its criterion |
| 2 | 17.12 02:06Z | restarted electrical, attempt 5, review without a verdict (an assumption naming no item it holds up) | reject | review without a verdict | no attempt left, and approving would not merge. The module ends rejected; the restart rule applies |
| 2 | 17.12 05:56Z | second restart's mechanical, attempt 1, review without a verdict (context exceeded after 12 compactions) | reject | review without a verdict | an attempt left: the last round's findings and brief criteria 26 and 20 quoted |
| 2 | 17.12 10:44Z | mechanical sign-off | approve | sign-off | brief 26: five parts within 220 x 220 x 250 mm, masses at 1.24 g/cm^3. Brief 27: tread radius 0.03996 m. Brief 28: screw reach 5.79 mm against 6 mm. Brief 30: 0.6324 kg against 1.0 kg, 0.35 mm off the mid-plane. Brief 33: holes 37 mm apart, bracket within 50 x 25 x 25 mm. All 15 assumed values shown accepted by the passing review |
| 2 | 17.12 12:43Z | second restart's electrical, attempt 4, review without a verdict (assumptions naming no item they hold up) | reject | review without a verdict | an attempt left: name for each assumption the criterion it holds up and the source that leaves it unpublished |
| 2 | 17.12 13:13Z | second restart's electrical, attempt 5, repair budget spent, its review rejected | reject | last attempt rejected by its review | a rejecting review is never overruled. Second restart spent, so the module ends rejected for good |
| 3 | 16.12 00:02Z | mechanical, attempt 2, contract dispute on the wheel track (0.1 m in the graph, 0.0834 m by the attempt) | choose sizing | any other kind, outside the rules | leaves every merged module as it is and orders another attempt; choosing the domain would rewrite sizing's merged pass |
| 3 | 16.12 00:18Z | mechanical, attempt 3, the same dispute | choose sizing | any other kind, outside the rules | as before |
| 3 | 16.12 00:35Z | mechanical, attempt 4, the same dispute | choose sizing | any other kind, outside the rules | as before |
| 3 | 16.12 02:47Z | mechanical, attempt 5 (the last), the same dispute | choose sizing | any other kind, outside the rules | as before. Taken in the queue, never acted on by the run (it ended first) |

Restarts (3.4 rules 1 to 3) are not queue decisions and are listed in M10: PT's mechanical once (plain), PL's
mechanical and electrical twice each. PL's second restarts were each to be made with the one re-plan call. Both
calls were made and refused by the harness's own check before the model ran (0 turns; cause
`managed_settings_changed`: the binary's served model catalog is not reported off, and its remote feature flags
are off by a setting this version does not report). So each was made plain, and the spent call is counted (rule
3). Every restart's note has the one form of rule 4.

## M8: the brief's criteria on the run's records (4.1)

Not classed yet. 4.1 asks for an agent that did not operate any run and is not told how the others ended, and a
second such agent for all three runs, with every difference listed. Neither had classed at the writing of this
file. This file's writer read every ending, so it classes nothing (deviation 1).

## Integrity (3.5)

- **The launch check** passed for every entry before its first call (the launch records, kept on the
  machine). Each run recorded the run commit.
- **Stops.** None fired. At each run's last stop the kit's settings audit of the role sessions read 0 lacking
  the web denial and 0 lacking the design hook (PT 22, PL 48, PB 10 role sessions, every one with the OS
  layer). The review sessions are not in that audit. The tool tree after each run equalled its pin, with 0
  `tool_environment_changed` events.
- **Credential.** The kit's scan by value found the token in 0 files of every run. Its scan by form counted 41
  (PT), 91 (PL) and 15 (PB) files holding the text `sk-ant-`, the installation left out. These files were not
  read again for this file.
- **Separation.** Every run withheld the other two runs' folders, the credential's and the launch scripts', and
  every place of R-GEN-04 on the machine. The kit's path scan names each as a withheld place: 0 tool calls
  named one, in every run. Its two sibling scans count calls naming a place of another entry under this study's
  root and under R-GEN-04's root: 0 and 0 in every run. The path scan's labels "the study's root" (3, 4 and 2
  calls), "corpora" (2, 5 and 3) and "held-out" (8, 27 and 2) were not read again call by call for this file.
  No read of another run's design was found.
- **Settings changed while the runs lived.** Each run holds one incident the harness resolved by its own
  rule, with no person: `managed_settings_changed`, on the first resume after the reset of 16.12 02:40Z. The
  change added one restriction, set to not allowed. The harness resolves on the record a change that only adds
  restrictions. No run halted on it. The same kind of check later refused PL's two re-plan calls (above).
- **The machine.** No process was killed for memory and the machine did not reboot while the runs lived. The
  lowest memory available was 9.4 GiB (16.12 15:08Z). The highest memory one run's processes used was 4,842 MiB
  (PT, the same minute), above the 3,563 MiB of 3.2. The highest load was 23.2 on 8 CPUs (16.12 08:19Z).

## Measures not given, or given otherwise (deviations)

1. **M8 is not given yet.** 4.1's two classers had not classed when this file was written, and this file's
   writer read every ending, so it classes nothing. Table 1's criteria column, the c to f of sentence 3 and the
   M8 section wait for them.
2. **USD (M11) is given for PB only.** `physgate cost` refused for PT and PL with its own check: "a call's cache
   writes by time to live do not add up to what it wrote" (PT 3,298,317 against 3,305,424; PL 9,782,584 against
   10,235,323). For PB it gave 49.62 USD on the list price, marked a lower bound, with one reviewer session
   unpriced (the one the accounting check refused); its file holds that warning on a line after the JSON. The
   tokens are given from `physgate trace`. No hand sum is made in place of the reader.
3. **Tokens by model (M11).** The trace reader gives tokens per session, not per model. They are given per
   class of session in `counts.json`: the planner and the role sessions run `claude-opus-5-5`, the reviewers
   `claude-sonnet-5` (3.1). PT 0.16 M, 259.8 M and 123.2 M; PL 0.17 M, 442.6 M and 371.7 M; PB 0.18 M, 60.8 M
   and 14.2 M.
4. **M12's time with no driving process alive** is taken from the launch record's own lines (the start and
   exit of each `run` and `resume`), by `count_measures.py`: PT 11.06 h, PL 13.80 h, PB 2.19 h. Almost all of it
   is the waits for the account's resets (the fill).
5. **Modules re-issued by a restart.** A restart re-issues the closing sizing pass and integration under new
   ids. They are counted in the module they replace, and a module counts as merged at the end only if its last
   successor merged. PT had a closing pass merged that its restart re-issued: both numbers are in Table 1. In PL
   the closing pass merged three times; the last issue merged at the run's end.
6. **One more resume after a harness error.** 5's defect row needs "an error ... that a resume meets again".
   PT and PB were each resumed once more after the first error, at the same commit, account and pins, to learn
   that. Each met the same error and ended.
7. **The hard stop.** It had not passed when this file was written. No run was alive, so none is written as
   stopped at it. The read after it is owed (Status).
8. **Evidence.** As R-GEN-04: the harness's readers, which name no local place, are published whole. The
   event logs, the queue files and lists, the launch records, the decision logs, the machine-load logs and the
   scans' outputs stay on the machine, with their sha256 listed.
