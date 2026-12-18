# R-GEN-06: whole design runs of three mechatronic systems after the fixes R-GEN-04 found (result)

> Git-tracked and public. `ARCH-nnn` and experiment IDs only. Read with `CRITERIA.md` beside it, which is
> frozen. Every count below is per run or "k of n". No rate, average or test is given (CRITERIA 1).

**Status:** final. Written on 17.12.2026, before the hard stop of 18.12.2026 04:00Z, when no run of the
study was alive: PB ended on 16.12 at 03:31Z, PT on 17.12 at 04:34Z and PL on 17.12 at 13:47:50Z. The
criteria classing of 4.1 (M8), by two agents that operated no run and were not told how any run ended, was
added on 17.12.2026 (section "M8"). The read after the hard stop was made on 18.12.2026 from 04:05Z: each
run's event log equals its sha256 in `evidence/RETAINED_SHA256.txt` (3 of 3), each run's queue list equals
its retained sha256 (3 of 3), the five published readers of each run equal their copies in `evidence/` (15 of
15), each run branch's head equals the head the classing read (PT `9f2b6feb`, PL `e3c11b4c`, PB `5932380c`),
and no process of the study is alive (0).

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
kept on the machine because they name local places, run users or the machine: for each entry the event log
(`events.jsonl`), the queue file and queue list (`queue.jsonl`, `queue_list.json`), the launch record
(`launch.log`), the halt record (`halts.txt`), the state record (`state.txt`), the machine window
(`machine_window.txt`), the decision log (`decisions.log`), the machine-load log (`machine_load.tsv`) and the
scans' outputs (`tool_calls.txt`, `path_scan.txt`, `sibling_scan.txt`, `sibling_scan_g04.txt`). How each
run ended, every halt on the account's limit with what else drew on the account, and the plan gates are in the
dated fill `fills/17.12.2026-ends-halts-and-account.json`.

## The headline (7.2)

**Sentence 1.** None of the 3 whole runs ended complete, although a failed module could be restarted twice.
They merged 1 to 5 of their 7 planned modules and stopped at: a defect of the harness's accounting check,
which refused a reviewer session of the restarted mechanical module that held a response the binary cut
short (PT, 4 of 7 merged), electrical rejected by its last review after its second restart, with no restart
left, so integration never ran (PL, 5 of 7), and a defect of the harness's accounting check on a reviewer
session that compacted once, at the review of electrical's third attempt (PB, 1 of 7).

**Sentence 2.** On the earlier commit, R-GEN-04's 8 runs of the same briefs ended none complete, 5 of them
halted by the account's limit; these runs are on another commit and are not compared as arms.

**Sentence 3.** In the 3 unfinished designs, 1 to 24 assumed values that only a model reviewed still stand,
7 to 26 of the brief's criteria are shown met on the records and 9 to 33 are not shown, and an AI took all 68
decisions in a person's place.

Beside sentence 1: 2 of the 3 runs needed a person to restart a module (PT once, PL four times), and none ended
complete with or without a restart (threat 6). Nothing was built. "Merged" means merged on the run's records.

Beside sentence 3: PT holds one more assumed value that no review judged. It merged with electrical's attempt
3, which a person let through after a review without a verdict (Table 5). The briefs have 31 (PT), 43 (PL) and
40 (PB) criteria, and the counts are per run (Table 1 and the M8 section). Of the criteria shown met in a run,
4 to 5 are the brief's own givens, 0 to 8 are met by a model alone and 1 to 10 rest on an assumed value that
stands (the second classer reads 1 to 12). One criterion was shown not met, in 1 of 3 runs (PL 29). The
classing is an agent's reading of the records by 4.1's rule. The second classer's counts of met, not met and
not shown are the same in all three runs.

## How each run ended, cause first (CRITERIA 5, M13)

Each final cause was written down from exit status, halt reason and system log, with its time, before any
merge or criterion of that run was counted (the dated fill gives each with its time). For PT and PL the run had
already ended `incomplete` once, and its merges at that end were read, before the restarts that 3.4 orders.
"Last printed step" is the harness's own `step` in the last output of `run` or `resume` that printed one (M13).

| Entry | Brief | Cause, settled first | When | Row of 5 | Outcome |
|---|---|---|---|---|---|
| 1 | PT | a defect of the harness: after the run ended `incomplete` at 16.12 14:00:38Z (mechanical rejected) and mechanical's first restart, resume 10 stopped with the accounting check's error "a response the binary cut short, in a session that did not end in an API error", on the paired review session of the restarted mechanical module's attempt 3. One more resume, to learn whether the error comes back, met it again: the harness recorded an incident (`trajectory_tampered`) with the same error on the same session and halted on it. At the run commit no command resolves that incident | ended 17.12 04:34:30Z. Last printed step `waiting_for_limit` (17.12 03:12:56Z). Resumes 10 and 11 printed none and exited 2 | a defect of the harness (and a halt on an incident the harness gives as the same error) | counted, not complete, cause named |
| 2 | PL | the run's own end: the electrical module's second successor was rejected by its last review at attempt 5 and then by a person, since a rejecting review is never overruled (3.4). Its module had been restarted twice, the most 3.1 allows, so the harness gave nothing to restart | ended 17.12 13:47:50Z, last printed step `incomplete` | (the run's own end) | counted, not complete, cause named |
| 3 | PB | a defect of the harness: resume 3 stopped with the accounting check's error "more input than the compactions the stream shows could have read" (one compaction, a difference of 1,205,416 tokens), on the paired review session of electrical's attempt 3. One more resume met it again: an incident (`trajectory_tampered`) with the same numbers, and a halt on it. At the run commit no command resolves that incident | ended 16.12 03:31:05Z. Last printed step `waiting_for_limit` (16.12 00:40:59Z). Resumes 3 and 4 printed none and exited 2 | a defect of the harness (and a halt on an incident the harness gives as the same error) | counted, not complete, cause named |

In PT and PB the incident is the harness's own label for the error the resume met, not an integrity stop of
3.5, which names only the settings, a credential in a file and the tool environment. At the run commit
`physgate incident resolve` takes only a `managed_settings_changed` incident
(`src/physgate/orchestrator/incident.py`, its module text and its check on the halt). No command resolves a
`trajectory_tampered` incident, so under CRITERIA 5 each run ends there, as R-GEN-04's entry 8 did. Both
errors are raised by the harness's accounting check (its accounting module, at the run commit), each on a
reviewer session. R-GEN-04's entry 8 ended on the same accounting check, with another error text, on a role
session that compacted. #326, which this commit holds, changed how a role session's compaction call is
counted. This file does not say whether the two defects here are the same as that one.

All 3 entries launched, each once, and each started a role session after its plan (5: the launch counts), so n
is 3. No launch was excluded or made again (Table 2). No entry was left unlaunched.

## Table 1: one row per counted run (7.1)

"Rejected (review)" gives the paired reviews that failed, were blocked, or gave no verdict. "Assumptions" is
stated / accepted / rejected / standing, with those not judged in brackets. "Decisions" counts every decision a
person (here an AI) took, from the queue reader, with the merges a decision let through in brackets. Tokens are
all classes and both models together (M11). The hours are M12's first-to-last-event time. "Criteria" is M8 by
the first classer (the M8 section): met / not met / not shown, out of the brief's 31, 43 or 40, with the met
that are the brief's own givens in brackets. The second classer's counts are the same.

| Entry | Brief | Ended (M13) | Merged / planned | Attempts | Restarts (re-planned) | Refused / fixed (gate) | Rejected (review) | Assumptions stated / accepted / rejected / standing | Criteria met / not met / not shown (givens) | Decisions (merges let through) | Tokens, USD, h |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | PT | `incomplete`, then after a restart no step printed and `halted` (incident): harness defect | 4 of 7 (5 before the restart re-issued the closing sizing pass) | 18 | 1 (0) | 1 / 1 | 5 failed, 2 blocked, 5 no verdict | 24 / 7 / 0 / 2 (17) | 22 / 0 / 9 (5) | 16 (1) | 383.2 M, not given, 30.39 h |
| 2 | PL | `incomplete`: electrical rejected after its second restart, not restartable | 5 of 7 | 43 | 4 (0; 2 re-plan calls, neither with a usable answer) | 0 / 0 | 20 failed, 4 blocked, 10 no verdict | 56 / 48 / 6 / 24 (2) | 26 / 1 / 16 (4) | 34 (0) | 814.5 M, not given, 39.24 h |
| 3 | PB | no step printed after `waiting_for_limit`; `halted` (incident): harness defect | 1 of 7 | 9 | 0 (0) | 0 / 0 | 1 failed, 0 blocked, 0 no verdict | 6 / 3 / 0 / 3 (3) | 7 / 0 / 33 (4) | 18 (0) | 75.2 M, 49.62 USD (a lower bound), 4.91 h |

Attempts count every attempt of every subtask, successors included, from the ledger reader's
`attempt_count` (M2). Four of the "no verdict" reviews (two in PT, two in PL) are reviews the account's limit
cut off. Each review was owed again and ran after the resume.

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
PLA). Its first restart ended the same way at attempt 3 (MS-14, creep under the bolt preload, MS-31, tool
access, and MS-17 not evaluable). Its second restart merged at attempt 5, after a review without a verdict
(context exceeded after 12 compactions), two failed reviews and one attempt the harness refused for stating 18
assumptions where it allows 16. Electrical never merged: its first round's fix (attempt 6) was not accepted
(ES-25, no per-contact current rating for two connectors), its first restart ended on two reviews without a
verdict, and its second restart's last review (attempt 5) rejected the work because it rests on four assumed
values (ambient temperature, a hot on-resistance factor, the pack's internal resistance and the inertial
board's maximum current) for an acceptance criterion and three standard items, while stating that no
engineering defect was found by reading. Integration never ran. The gate refused nothing (41 calls). The
reviewers failed sizing twice, mechanical six times, electrical nine times, control once and firmware twice.
They blocked mechanical twice, electrical once and firmware once (the plant's unstable pole missing from
firmware's inputs, and the simulator holding the pack voltage fixed). They gave no verdict ten times (sizing
once, mechanical twice, electrical three times, control four times). The plan's review failed. Of the stated
assumptions, 6 stand rejected by the last review that judged them. Standing: 24 assumed values, all accepted
(sizing 7, control 2, mechanical 15). Decided:
34, of which 19 parts, 2 sign-offs approved and 13 rejections (Table 5).

At mechanical's sign-off the plant values sizing holds in the graph (plant mass 0.58 kg, centre-of-mass height
0.065 m, pitch inertia 0.0034 kg*m^2) differed from the merged mechanical model's (0.6125 kg, 0.06394 m,
0.003519 kg*m^2). The sign-off binds no brief criterion on that difference. The closing sizing pass that merged
last kept sizing's values and recorded the model's as within the +/-10 % band of control's design (plant mass
+5.6 %). Its review at attempt 2 passed after a failed attempt 1. Integration, which would meet the difference
next, never ran.

**Entry 3 (PB).** Came to: sizing merged at attempt 1. Mechanical spent 5 attempts, and each ended on the same
dispute: the attempt measured a wheel track of 0.0834 m from the gearmotor shaft ends that criterion 1 fixes,
against sizing's estimate of 0.1 m in the graph. The brief states no track. The harness ruled the first by its
own precedence (sizing's value stands), and a person ruled the other four the same way, under 3.4's "any other
kind", outside the rules, as the choice that leaves every merged module as it is and orders another attempt.
The fourth person's decision (02:47:26Z) was taken in the queue but never acted on: the run's driver met the
error first. Electrical had 3 attempts (attempt 1 refused by the harness's write-scope check, attempt 2's review
failed). Attempt 3's review session is the one the harness's accounting check refused. Control and firmware
never started. The gate refused nothing (8 calls). The plan's review passed. Standing: 3 assumed values, all
accepted (the board's current draw and mass, the gearmotor's rotor inertia). Decided: 18, of which 14 parts and
4 arbitrations (Table 5).

**Across the three, as k of n runs.** The gate refused an attempt in 1 of 3 runs (PT, once), and that refusal
was fixed and merged. It gave a warning in 0 of 3 runs. An integration gate call ran in 0 of 3 runs (PT and PL
recorded it skipped because not every module had merged, and PB recorded none). A paired review failed an
attempt in 3 of 3 runs, was blocked in 2 of 3 and gave no verdict in 2 of 3. A review rejected an assumption
in 1 of 3 runs (PL). A merge that no review passed happened in 1 of 3 runs (PT, electrical). A module was restarted in 2
of 3 runs (PT once, PL four times). The re-plan call was made in 1 of 3 (PL, twice, with no usable answer
either time). A restarted module merged in 1 of 2 of them (PL's mechanical, after its second restart). The
first attempt of every electrical round that started (5 rounds in 3 runs) was refused by the harness's
write-scope check, because the schematic tool left two files outside the module.

## Table 2: excluded launches

None. No launch was lost after its start and no run was excluded. One start command sent over the network
hung before any launch script began. Nothing ran and no launch line was written (the fill). Which entry's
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

All three runs ran on the registered account (its prefix is in the dated fill of 15.12.2026), under form B, and each kept it to its end.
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
in the run's queue record, kept on the machine (`RETAINED_SHA256.txt`). By the operator's read of the notes, no
note gives a value of its own and none names another run.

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
calls were made and refused by the harness's own check before the model ran (0 turns, cause
`managed_settings_changed`: the binary's served model catalog is not reported off, and its remote feature flags
are off by a setting this version does not report). So each was made plain, and the spent call is counted (rule
3). Every restart's note has the one form of rule 4.

## M8: the brief's criteria on the run's records (4.1)

**Who classed, from what.** Two agents that operated no run and were not told how any run ended each classed
all three runs on 17.12.2026: the first classer (A) and the second (B). Their inputs were the briefs, the
parts sheets and read-only git bundles of the three run branches, at heads PT `9f2b6feb` (not a merge: the
specifications for mechanical's restart 1, on top of the last merge `42596b5c`), PL `e3c11b4c` and PB
`5932380c` (bundle sha256: PT `cd388d086953c7b5eca31e86ebf7c17e90ecb5a76b3b8e4332d902335707a1e6`, PL
`d3bdce81a0f1e8e152fa4db6623644646f81a1c6d385d7bcea600d9368be8b0f`, PB
`8f2e8b3604d63bec669fb3357e14f33c696293786dc262980fc53b74017f7294`). Each checked the briefs' sha256 and byte
counts against 2.1, the parts sheets against 8.5 and the bundles against their sha256, all equal, and each
wrote its list of second records (4.1), by its own report, before it read any run value. A record below is
named by its path at the branch head. The run branches are kept on the machine, not in this repository. The
classers' texts are kept outside the repository because they name the local folders the agents worked in.
Their sha256: A `ad561124d540351d317bcd2157a3363424004ac52476f4faf9a423decc6b5233`, B
`ce465c137b2adce773f61664aba7220a4b5aaf2cf96fa5d3c867c2757bcc1100`, and the class-by-class comparison of the two
`aaa12d4a7a0a813adb322e0a6e96ce3f7d990c44501c2473d77c8ccb08188eef`. This file copies their classes and quotes
or shortens their reasons. Its writer, who read every ending, classed nothing.

**How the classes were read (A, the same in every run).** A module is merged if the run branch holds its merge
commit. A criterion whose row module did not merge is not shown, and a second record never rescues it. A
given is met only when the plan or a merged sizing record carries every value the criterion states, with its
unit and comparison. A given with a stated value missing is shown only in part, so not shown. "Model only"
marks a met result that comes only from the control scripts or the firmware's arithmetic model, with no
simulator run on that behaviour: the bundles hold no result for each gate check, so no gate check could be
named behind a control result. "Assumed" marks a met value computed with a quantity marked assumed on a node
of a merged module at the branch head. The bundles hold no review verdict for each assumption, so "stands"
is read from that mark. PL 42 and PB 39 are never shown (4.1).

**Second records (4.1).** A's list, written before it read a value: PT 6, 7, 15 to 18, 24, 25 and 29, PL 6, 7,
10, 11, 16 to 19, 23, 25 and 30, PB 9, 10, 15 to 18, 21, 24 and 27, and the assumption records for the
"assumed" mark. A
used second records for PT 6, PT 25, PL 17 and 18 and PL 30 (supporting only), and for the mark. For PT 24, PL
10, PL 11, PL 23 and PB 21 the second record was unmerged or absent. B's list: PT 7, 13, 15, 16, 24 and 25,
PL 6, 9, 17, 18, 25, 30 and 35, PB 7, 9, 10, 16, 17, 24 and 27, and the graph nodes of each row's merged
module. B used one second record, for PT 25.

**Counts.**

| Entry | Brief | Criteria | Met | Not met | Not shown | Of the met: givens | Of the met: model only | Of the met: resting on an assumed value that stands | B: met / not met / not shown (givens, model only, assumed) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | PT | 31 | 22 | 0 | 9 | 5 | 4 | 5 | 22 / 0 / 9 (5, 4, 5) |
| 2 | PL | 43 | 26 | 1 | 16 | 4 | 8 | 10 | 26 / 1 / 16 (4, 8, 12) |
| 3 | PB | 40 | 7 | 0 | 33 | 4 | 0 | 1 | 7 / 0 / 33 (4, 0, 1) |

**A and B.** The comparison covered class and marks for all 114 criteria. All 114 have the same class. Two
differ in their marks:

- **PL 26** (printed parts in PLA within 220 x 220 x 250 mm, masses at 1.24 g/cm^3). A: met, no mark, "no
  assumed value enters them". B: met, assumed, "pack dimensions and ambient temperature assumed".
- **PL 32** (the distance sensor at the front, facing forward, centred). A: met, no mark, "no assumed value
  enters them". B: met, assumed, "sensor height assumed".

A flags a met value only when it is computed with an assumed value, not when an assumption's list of what it
affects names the criterion's module (A's item 10 below). 4.1 asks that every difference be listed and says
nothing on how one is settled. No step is added here: the classing in Table 1 and the headline is A's, with
B's beside it.

**Per entry, criterion by criterion (A).** Each table gives every criterion not in its last line. "Not shown
(module)" means the row's module did not merge. Paths are at the run branch's head.

*Entry 1 (PT, head `9f2b6feb`, which is not a merge but the specifications for restart 1 of
mechanical-a85fe2, on top of the last merge `42596b5c`, the closing sizing pass at attempt 1. Merged: sizing,
electrical (let through by a person's decision after a review without a verdict), control, firmware, the
closing sizing pass).* 22 met, 0 not met, 9 not shown.

| PT | Class | Record, value | Reason (A) |
|---|---|---|---|
| 1 | met, given | `.physgate/specs/sizing-3ac1b9.md`, `sizing.drive_axis` overall ratio 110.2418 (51.446 x 45/21) | plan and merged sizing carry parts, value and comparison |
| 3 | met, given | `sizing.drive_axis` supply_voltage 7.2 V, six cells x 1.2 V | plan and sizing carry value and comparison |
| 4 | met, given | `.physgate/specs/sizing-3ac1b9.md` "Nominal pack voltage 7.2 V only (brief 4)" | the plan fixes 7.2 V for every judgement |
| 5 | met, given | `sizing.drive_axis` duty_cycle 0.75, "300 of 400 counts" | plan and sizing carry it |
| 6 | met | `sizing.drive_axis` stall_current 1.35 A against 1.8 A; second record `modules/firmware/src/config.h` 300-count limit | sizing shows it, and the merged firmware holds the limit |
| 7 | met, assumed | `modules/sizing/RECORD.md` criterion 7, holding 0.3333 A against 0.3375 A | sizing's budget torque rests on the assumed external gear efficiency 0.90; the bracket masses are sizing's estimates and mechanical did not merge |
| 8 | met | `modules/sizing/RECORD.md` criterion 11, 0.1071 N*m at stall current with efficiency 1 | under 0.196 N*m with no assumed value; control's simulated 0.0596 N*m agrees |
| 9 | not shown (in part) | `.physgate/specs/mechanical-a85fe2.md`, board 25 x 24 mm, 11.5 mm tall | neither plan nor sizing carries the 66 by 41 deg field of view |
| 10 | met, given | `sizing.drive_axis` supported_mass 0.05 kg, payload offset at most 0.03 m | plan and sizing carry both values |
| 14 | met | `modules/firmware/RECORD.md` criteria 9 and 10, 12.000 counts per motor turn; `src/config.h` 1322.901 per output turn | simulated count and source constant |
| 15 | met, model only, assumed | `control.position_loop` rest errors 0.232 and 0.223 deg | control's simulation only (the simulator runs open loop); assumed gear efficiency; backlash not modelled |
| 16 | met, model only, assumed | `control.position_loop` settling 0.76 s, overshoot 0.232 deg | met at the nominal and low rotor inertia; the record shows a miss at 3.1e-8 to 3.6e-8 kg*m^2, inside sizing's range |
| 17 | met, model only, assumed | `control.position_loop` pan phase margin 31.94 deg at the highest rotor inertia, tilt 64.37 deg | control's analysis only, on the assumed efficiency |
| 18 | met, model only, assumed | `control.position_loop` lowest upward gain margins 17.20 (pan), 4.106 (tilt) | control's analysis only, on the assumed efficiency |
| 19 | met | `modules/firmware/RECORD.md` criterion 4, 100.0000 Hz | simulator |
| 20 | met | `modules/firmware/RECORD.md` criterion 5, largest lateness 0.0309 ms | simulator |
| 21 | met | `modules/firmware/RECORD.md` criteria 6 and 7, 19,999.997 to 20,000.000 Hz, full scale 400 | simulator and source |
| 22 | met | `modules/firmware/RECORD.md` criteria 13 and 14, off 0.2694 to 0.2698 s after the last edge | simulator |
| 23 | met | `modules/firmware/RECORD.md` criteria 15 to 17, homing and clamp to the travel ends | simulator, buttons standing in for the switches; the travel ends are the plan's |
| 24 | not shown (in part) | `modules/electrical/exports/home_switch.csv` two Pololu #1402; second record (mechanical) not merged | the switch is drawn; the press with 0.9 N is mechanical's, which did not merge |
| 25 | met | `modules/electrical/exports/home_switch.net` pan home pin 12, tilt home pin 5, common to ground; second record `modules/firmware/src/config.h` INPUT_PULLUP | netlist and firmware set-up; the electrical merge passed no review |
| 26 | met | `modules/electrical/home_switch.kicad_sch`, one sheet, values and part numbers | one sheet |
| 27 | met | `modules/electrical/exports/home_switch.erc.json` 0 errors, 1 warning with its reason | zero errors, the warning explained |
| 28 | met | `home_switch.net` and `home_switch.csv` | both agree with the sheet |

Not shown (module, mechanical): 2, 11, 12, 13, 29, 30, 31.

*Entry 2 (PL, head `e3c11b4c`. Merged: sizing, control, firmware, mechanical (its second restart), the closing
sizing pass (its third issue). Not merged: electrical, integration).* 26 met, 1 not met, 16 not shown.

| PL | Class | Record, value | Reason (A) |
|---|---|---|---|
| 1 | met, given | `.physgate/specs/firmware-ed7754.md` "Arduino Micro, 16 MHz", `electrical-62bbb2.md` "Arduino Micro A000053 (or Leonardo)", 5 V | the plan carries board, chip, clock and voltage |
| 2 | met | `modules/firmware/platformio.ini` atmelavr@5.3.0, board micro, framework arduino | the merged firmware builds as stated |
| 3 | met, given | `sizing.motor_drive` gear_ratio 34.014, Pololu #4864 | plan and sizing carry it |
| 4 | met, given | `sizing.pack_supply` 7.4 V, 7920 C | plan and sizing carry it |
| 5 | met, given | `.physgate/specs/sizing-3ac1b9.md` "All figures at the nominal pack voltage 7.4 V" | the plan fixes 7.4 V |
| 8 | met | `modules/sizing/README.md` criterion 5, 1.26 A at 8.4 V against 3.0 A | sizing shows it |
| 9 | met, assumed | `modules/sizing/README.md` criterion 6, 0.26 A per motor | rests on the assumed rolling resistance 0.05 and tilt allowance |
| 10 | not shown (in part) | `modules/firmware/README.md` criteria 7 and 8, 20,000.0000 Hz on D9 and D10; second record (electrical netlist) not merged | the wiring to the carrier's PWM inputs is electrical's |
| 11 | not shown (in part) | `modules/firmware/README.md` criterion 13, STBY low through set-up | no merged record names the carrier's pull-down with the maker's page |
| 12 | met, model only | `modules/firmware/src/encoders.cpp`, `src/config.h` 1632.67, `model/law_model.py` 48 counts per turn | source and arithmetic model, both named |
| 13 | not shown (in part) | `modules/firmware/src/config.h` address 0x68, 65.5 LSB per deg/s | source only; the model does not cover the reading |
| 15 | met | `modules/firmware/README.md` criteria 5 and 6, mean 100.0000 Hz, lateness 12.31 us | simulator |
| 16 | met, model only, assumed | `control.design` phase margin 1.0925 rad (62.6 deg), gain margins 2.2375 up, 0.4292 down | control's analysis only, on the assumed rotor inertia and its lower bound |
| 17 | met, model only, assumed | `control.design` 0.2994 and -0.2995 m/s | control's simulation only, on the assumed rotor inertia |
| 18 | met, model only, assumed | `control.design` yaw rate 1.5709 rad/s | control's simulation only; the turn law rests on the assumed yaw inertia |
| 19 | met, model only, assumed | `control.design` peak tilt 0.0706 rad, 0.02429 rad after settling | control's simulation only, on the assumed rotor inertia |
| 20 | met, model only | `modules/firmware/src/safety.cpp`, `law_model.py` check_fall, off at the 6th update, at most 51.61 ms | source and model, both named |
| 21 | met | `modules/firmware/README.md` criteria 9 to 12, 0.1463 s at 112 kHz, simulator reset 0.145 s | source and simulator |
| 22 | met, model only | `src/commands.cpp`, `law_model.py` check_commands, stop 0.9950 to 1.0085 s after the last command | the model of the code only |
| 23 | not shown (in part) | `modules/firmware/README.md` criterion 23, off 1.0114 to 1.0118 s at 6.95 and 6.99 V; second record (electrical) not merged | the trip is shown; the 1/3 divider to A1 is electrical's |
| 25 | met, assumed | `modules/sizing/README.md` criterion 9, 816 C in 1200 s against 6336 C | the current rests on assumed rolling resistance, tilt allowance and logic current |
| 26 | met (B: met, assumed) | `modules/mechanical/README.md` criteria 1 to 3, largest part 62 x 140 x 178 mm, masses at 1240 kg/m^3 | boxes and volumes from the geometry helper |
| 27 | met, assumed | `modules/mechanical/README.md` criteria 4 to 7, outer radius 39.96 mm, groove for a 72 x 3 O-ring, M3 set screw on the flat | the fit on the flat rests on assumed shaft and boss values |
| 28 | met, assumed | `modules/mechanical/README.md` criteria 8 and 9, reach 5.01 to 5.79 mm | the hole positions rest on the assumed 17 mm spacing |
| 29 | not met | `modules/mechanical/*.fits.json`, 29 printed holes of 5.0 mm and one of 3.4 mm | the 5.0 mm holes seat steel sleeves with a 3.4 mm bore; the brief's plain words ask for a 3.4 mm hole through the printed part |
| 30 | met, assumed | `modules/mechanical/mass_report.tsv` 0.6324 kg, 0.000352 m off the mid-plane | rests on the assumed gearmotor mass and sensor depth |
| 31 | met | `modules/mechanical/exports`, five STEP files in millimetres and five STL files | present |
| 32 | met (B: met, assumed) | `modules/mechanical/README.md` criteria 15 and 16, sensor at x 20.1 to 33.6 mm facing +x, holes at y +/-18.5 mm | the bracket's hole positions |
| 33 | met, assumed | `modules/mechanical/README.md` criteria 17 to 19, holes 37.0 mm apart, bracket 18.75 x 49.6 x 22 mm | rests on the assumed sensor tab values |
| 34 | met | `modules/mechanical/README.md` criterion 20, bracket 7.17 g | under 8 g |
| 38 | met, model only | `modules/firmware/src/main.cpp`, `src/config.h` 0.33 m, `law_model.py` check_obstacle | source and model, both named; the sensor's curve is from its data sheet as recalled, not as read |
| 42 | not shown (rule) | none | nothing is built; control's results were made without sensor and bracket |
| 43 | not shown (in part) | `modules/firmware/README.md` criterion 35 and "Not shown" | 12, 20 and 38 have source and model; the MPU-6050 reading (13) has no model result |

Not shown (module, electrical): 6, 7, 14, 24, 35, 36, 37, 39, 40, 41.

*Entry 3 (PB, head `5932380c`. Merged: sizing only).* 7 met, 0 not met, 33 not shown.

| PB | Class | Record, value | Reason (A) |
|---|---|---|---|
| 1 | not shown (in part) | `.physgate/specs/firmware-ed7754.md` (Balboa 32U4, LSM6DS33, DRV8838, ATmega32U4), `mechanical-a85fe2.md` (Hall sensors) | neither plan nor sizing carries the 16 MHz clock |
| 3 | met, given | `sizing.motor_drive` gear_ratio 100.37, external ratio 1.0 | plan and sizing carry it |
| 5 | met, given | `sizing.mass_properties` wheel_radius 0.04 m, "0.040 m +/- 0.001 m" | sizing carries value and tolerance |
| 6 | met, given | `sizing.pack` 7.4 V, 7920 C; `.physgate/specs/electrical-62bbb2.md` fuse to the battery input | plan and sizing carry it |
| 7 | met | `sizing.pack` 8.4 V against 10.8 V | sizing shows it |
| 8 | met, given | `.physgate/specs/sizing-3ac1b9.md` "Performance is judged at 7.4 V" | the plan fixes 7.4 V |
| 10 | met | `sizing.motor_drive` limit 342 counts (0.855), 1.796 A at 8.4 V against 1.8 A | sizing states the limit; the firmware that applies it did not merge |
| 24 | met, assumed | `sizing.pack` current_draw 0.219 A against 5.28 A | the current includes the assumed board current 0.1 A |
| 39 | not shown (rule) | none | nothing is built; no control or firmware result exists |

Not shown (module): 2, 4, 9, 11 to 23, 25 to 38, 40.

**Undecided, or decided with a judgement another classer may read otherwise.** Items 1 to 12 are A's, marked
"A and B" where B names the same. Items 13 and 14 are B's own.

1. PL 29 (A and B). Not met. The printed holes for the M3 joints are 5.0 mm seats for steel sleeves whose bore
   is 3.4 mm. Both classed it on the brief's plain words. The module and its review read it as met, and the
   mechanical record says that if the brief means a printed 3.4 mm hole in every case the sleeve design and the
   brief conflict, and leaves that to a person. Read the module's way, it is met.
2. PL 10 and PL 23 (A and B). Not shown. The firmware shows the PWM on D9 and D10 and the pack trip, but the
   wiring to the carrier's inputs and the one-third divider are electrical's, which did not merge. Taking the
   firmware row alone as the whole record, both are met. The same rule makes PT 24 not shown.
3. PL 11 (A and B). Not shown. The firmware names the pull-down only through the specification's part number,
   not from the maker's page, and lists the reset state as not shown. Read leniently, it is met.
4. PL 13 and PL 43 (A). Not shown. The arithmetic model does not cover the MPU-6050 reading or its scaling.
   The record says the reading is shown by inspection. If source alone were enough for 13, both would be met.
5. PT 9 and PB 1 (A and B). Givens, not shown. The plan names the camera and the board, but carries neither
   the 66 by 41 deg field of view nor the 16 MHz clock. Read as identity givens, both are met, given.
6. PT 7 (A and B). Met, assumed, on sizing's budget torque. The tilt structure's real torque is mechanical's to
   show, and mechanical did not merge. Under the several-modules reading it is not shown. A adds that PT 23 is
   similar: the firmware clamps to the plan's travel ends, which mechanical owns and did not confirm.
7. PT 16 (A and B). Met at the nominal and low rotor inertia. The same record shows the step missing 1.0 s at
   rotor inertias inside sizing's stated range, and the rotor inertia is unmeasured.
8. PT 8 (A and B). Met. Sizing leaves an open point: the reversal current can reach 2.55 A on a command outside
   the judged moves, and no record gives the torque at that current.
9. PB 10 (A and B). Met at sizing's full charge of 8.4 V. At the charger's tolerance (8.5 V) sizing's own
   figure is 1.817 A, over 1.8 A, and the firmware that applies the limit did not merge.
10. The "assumed" mark (A). A flags a met value only when it is computed with an assumed value. So PL 26 and PL
    32 are not flagged, though an assumption's list of what it affects names their module's criteria (B flags
    both: the two differences above). The control assumptions name no control criterion in their lists, but
    the control records use them as plant inputs, so A flags PT 15 to 18 and PL 16 to 19. A reader who flags
    only through those lists would drop these.
11. PT 24 to 28 (A). Electrical merged with no review's verdict, let through by a person's decision (Table 5).
    It counts as merged. Its one assumed value (the switch's product page in place of a datasheet) stands
    unjudged and feeds none of 24 to 28.
12. "Model only" (A, and B gives the same ground in a note). The bundles hold no result for each gate check,
    and the run's knowledge texts say no gate check computes a loop's margins or runs a controller. If a gate
    check on the margins or the time runs exists outside the bundles, those marks drop.
13. PL 22 (B). Met. The model stops driving 0.995 s to 1.0085 s after the last command, so the stop can come
    up to 5 ms before the brief's 1.0 s.
14. PT 20 and PL 15 (B). Met on the simulator, which has no USB host, and each firmware record states the USB
    load as not shown.

## Integrity (3.5)

- **The launch check** passed for every entry before its first call (the launch records, kept on the
  machine). Each run recorded the run commit.
- **Stops.** None fired. At each run's last stop the kit's settings audit of the role sessions read 0 lacking
  the web denial and 0 lacking the design hook (PT 22, PL 48, PB 10 role sessions, every one with the OS
  layer). The review sessions are not in that audit. The tool tree after each run equalled its pin, with 0
  `tool_environment_changed` events.
- **Credential.** The kit's scan by value found the token in 0 files of every run. Its scan by form counted 41
  (PT), 91 (PL) and 15 (PB) files holding an API-key pattern, the installation left out. These files were not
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

1. **M8 is the classers' reading, not this file's writer's.** 4.1 asks for a classing agent that did not
   operate any run and is not told how the others ended, and a second such agent for all three runs. Both
   classed on 17.12.2026 (the M8 section). This file was written by an agent that read every ending, so it
   copies their classes and classes nothing. Where 4.1 could not be met as written, or was read one way:
   - 4.1 asks that every difference between the two be listed, and says nothing on how one is settled. The
     file gives A's classing, with B's beside it and its two differences (PL 26 and PL 32, a mark only).
   - "Assumed" is read from the assumed mark on a node at the branch head, because the bundles hold no review
     verdict for each assumption. "Model only" rests on the bundles holding no result for each gate check.
   - The run branches are kept on the machine, not in this repository, so the record paths in the M8 section
     cannot be opened from here. That their heads still equal the bundles' is part of the read owed after the
     hard stop (Status). The classers' texts are kept outside the repository with their sha256 given.
2. **USD (M11) is given for PB only.** `physgate cost` refused for PT and PL with its own check: "a call's cache
   writes by time to live do not add up to what it wrote" (PT 3,298,317 against 3,305,424, PL 9,782,584 against
   10,235,323). For PB it gave 49.62 USD on the list price, marked a lower bound, with one reviewer session
   unpriced (the one the accounting check refused). Its file holds that warning on a line after the JSON. The
   tokens are given from `physgate trace`. No hand sum is made in place of the reader.
3. **Tokens by model (M11).** The trace reader gives tokens per session, not per model. They are given per
   class of session in `counts.json`: the planner and the role sessions run `claude-opus-5-5`, the reviewers
   `claude-sonnet-5` (3.1). PT 0.16 M, 259.8 M and 123.2 M, PL 0.17 M, 442.6 M and 371.7 M, PB 0.18 M, 60.8 M
   and 14.2 M.
4. **M12's time with no driving process alive** is taken from the launch record's own lines (the start and
   exit of each `run` and `resume`), by `count_measures.py`: PT 11.06 h, PL 13.80 h, PB 2.19 h. Almost all of it
   is the waits for the account's resets (the fill).
5. **Modules re-issued by a restart.** A restart re-issues the closing sizing pass and integration under new
   ids. They are counted in the module they replace, and a module counts as merged at the end only if its last
   successor merged. PT had a closing pass merged that its restart re-issued: both numbers are in Table 1. In PL
   the closing pass merged three times, and the last issue merged at the run's end.
6. **One more resume after a harness error.** 5's defect row needs "an error ... that a resume meets again".
   PT and PB were each resumed once more after the first error, at the same commit, account and pins, to learn
   that. Each met the same error and ended.
7. **The hard stop.** It had not passed when this file was written. No run was alive, so none is written as
   stopped at it. The read after it was made on 18.12.2026 and found nothing changed (Status).
8. **Evidence.** As R-GEN-04: the harness's readers, which name no local place, are published whole. The
   event logs, the queue files and lists, the launch records, the decision logs, the machine-load logs and the
   scans' outputs stay on the machine, with their sha256 listed.
