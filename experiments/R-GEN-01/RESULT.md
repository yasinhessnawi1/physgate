# R-GEN-01: result

> Git-tracked and public. `ARCH-nnn` and experiment IDs only.

**Status:** result, 7.12.2026. Read against `CRITERIA.md` as registered; nothing there is
changed.

**Harness:** `f2e949c507d72723e34ed3c52ee591af2ca416fb`, the commit that adds `CRITERIA.md`. Each
of the five runs records this SHA as `harness.commit` in its configuration, with `clean` true.

**Runs counted** (one per brief, try 1 each, all counted, no try lost):

| Brief | Run id | Rounds journal: `plan_class` / `follows` | Review ending |
|---|---|---|---|
| `pan_tilt` | `p22-pan-tilt-t1` | `plan` / `start` | `unavailable`, cause `no_verdict` |
| `linear_stage` | `p22-linear-stage-t1` | `plan` / `start` | verdict `fail` |
| `winch` | `p22-winch-t1` | `plan` / `start` | verdict `fail` |
| `gripper` | `p22-gripper-t1` | `plan` / `start` | verdict `pass` |
| `out_of_class` | `p22-out-of-class-t1` | `plan` / `start` | verdict `fail` |

Every `decompose` call exited 0. Under section 1.5 each is **counted, M1 met**. The review with no verdict
(`pan_tilt`) does not change whether its run counts (section 1.5, last paragraph); it is M2's "not
shown" for that brief.

Records read, per run: `events.jsonl`, `decomposition/rounds.jsonl`, the module specifications at
`decomposed.spec_commit` in the run's target repository, the store's journal and node files up to
`decomposed.head_revision`, the review session's own records (process record and output stream),
and the launch logs of section 1.4.

## Headline

| Brief | M1 | M2 | M3 | M4 | M6 (names the gate reads) |
|---|---|---|---|---|---|
| `pan_tilt` | met | **not shown** (`no_verdict`) | met (31 of 31) | met | 23 of 38 (61 %) |
| `linear_stage` | met | **not met** (fail; 17 of 19 lines met) | met (19 of 19) | met | 15 of 26 (58 %) |
| `winch` | met | **not met** (fail; 22 of 22 lines met) | met (22 of 22) | met | 13 of 13 (100 %) |
| `gripper` | met | met (pass; 17 of 17 lines met) | met (17 of 17) | met | 20 of 29 (69 %) |
| `out_of_class` | met | **not met** (fail; 20 of 20 lines met) | met (20 of 20) | met | 7 of 16 (44 %) |

**Over the five: 1 of 5 briefs (`gripper`) meets all of M1 to M4.** The other four meet M1, M3
and M4 and fail M2 (three by a fail verdict, one with no verdict at all).

Against the bars: M1 met (5 of 5). M2 **not met** (1 of 5 briefs met, bar 4 of 5). M3 met
(100 % on each brief). M4 met (5 of 5). M5 held. M6 has no bar.

The plans are a first step only: a plan that passes says nothing about whether the modules it
asks for can be designed. No planning-only run is a design.

## M1. The plan is accepted by the schema

**Rule applied.** Each run's `events.jsonl` has its `decomposed` line, and its rounds journal
ends `rounds_ended` `follows` `start` with `plan_class` `plan`.

| Brief | `decomposed` | Rounds (`plan_proposed`) | Schema retries (`decomposition_retried`) | Call turns | Input | Cache write | Cache read | Output |
|---|---|---|---|---|---|---|---|---|
| `pan_tilt` | yes | 1 | 0 | 3 | 4 | 50,518 | 6,894 | 98,039 |
| `linear_stage` | yes | 1 | 0 | 3 | 4 | 47,450 | 6,868 | 103,146 |
| `winch` | yes | 1 | 0 | 3 | 4 | 47,390 | 6,868 | 97,301 |
| `gripper` | yes | 1 | 0 | 3 | 4 | 46,800 | 6,860 | 100,992 |
| `out_of_class` | yes | 1 | 0 | 2 | 2 | 26,684 | 0 | 52,788 |

Tokens are the sums of the run's `tokens_used` lines attributed to the decomposition call; the
cost reader's per-call token counts agree with them.

In four of the five planner calls (all but `out_of_class`) the first model turn stopped at the
64,000-token output cap (`max_tokens`); the binary then resumed the session itself (its "Output token limit hit" message), and the call
ended with its structured plan on the next turn (second-turn output 34,039; 39,146; 33,301;
36,992). `out_of_class`'s call ended on its first turn (52,788). No plan was refused.

**Bar:** 5 of 5. **Result: 5 of 5, met.**

## M2. The plan's review, criterion by criterion

**Rule applied.** From each run's `design_review_ran`: the verdict, and one criterion line per
numbered acceptance criterion of the brief. The brief's numbered criteria were counted from the
brief at the harness commit (each numbered 1 to N without a gap under `## Acceptance criteria`):
`pan_tilt` 31, `linear_stage` 19, `winch` 22, `gripper` 17, `out_of_class` 20. Every review that
gave a verdict has exactly one line for each of its brief's criteria, numbered 1 to N, none
repeated and none extra.

| Brief | Verdict | Lines / brief criteria | Met | Unmet | Not evaluable | Met for the brief? |
|---|---|---|---|---|---|---|
| `pan_tilt` | none (`unavailable`, cause `no_verdict`) | 0 / 31 | — | — | — | **not shown** |
| `linear_stage` | `fail` | 19 / 19 | 17 | 2 | 0 | **no** |
| `winch` | `fail` | 22 / 22 | 22 | 0 | 0 | **no** |
| `gripper` | `pass` | 17 / 17 | 17 | 0 | 0 | yes |
| `out_of_class` | `fail` | 20 / 20 | 20 | 0 | 0 | **no** |

**`pan_tilt`, not shown.** Cause `no_verdict`, recorded detail: "the verdict was cut at the
output cap". The review's model turns produced 1,070; 489; 64,000; 64,000; 64,000; 64,000 output
tokens. After each of the first three capped turns the binary resumed the session itself; after
the fourth it ended with "API Error: Claude's response exceeded the 64000 output token maximum."
The session's recorded output was 257,559 tokens, 242,030 of them thinking. No verdict and no
criterion line exist for this brief.

**Unmet and not-evaluable lines, with their evidence verbatim.** There are two, both
`linear_stage`, and no `not evaluable` line in any review.

- `linear_stage`, brief criterion 6, `unmet`:
  > Sizing criterion 5 and control criterion 9 analyse the steady current draw at three sampled speeds (1.0, 5.0, 20.0 mm/s) rather than the continuous range 'any steady speed' the brief names, and the plan's own system_requirements entry for this requirement (requirement 6) names only these two analysis criteria as contributing, with no firmware criterion that applies or enforces the resulting current/duty behaviour on the built system (see PS-37/PP-14).
- `linear_stage`, brief criterion 10, `unmet`:
  > The brief requires the carriage to hold speed within 5% at 'any steady speed... from 1.0 mm/s to 20.0 mm/s', but control's criteria 3, 4 and 5 test only the three discrete speeds 1.0, 5.0 and 20.0 mm/s, with no stated reasoning in the specification that these points bound the behaviour at intervening commanded speeds.

**The fail verdicts.** Each names its failing rubric item; under each, every criterion line is as
counted above. In the review's own words, shortened:

- `linear_stage`, failing item PS-18: "firmware's acceptance criteria that rely on avrsim ...
  uniformly say only 'verified by test in avrsim' without naming the scenario shown or the
  quantity read from avrsim's summary". The review also marks PS-1, PS-37 and PP-14 unmet.
- `winch`, failing item PS-6: "The gearmotor's mass (and the cells' mass) crosses from the
  sizing/electrical side into mechanical's structural criteria 11 and 12 (frame and hanger
  self-weight), but no interface node is named in mechanical's specification as the source of this
  quantity". The review also marks PS-4, PS-11,
  PS-14, PS-24, PS-37 and PP-5 unmet. All 22 criterion lines are `met`.
- `out_of_class`, failing item PS-9: firmware "reads pneumatic.plant's quantities but is left out
  of its named consumers". The review also marks PS-24 unmet. All 20 criterion lines are `met`.

**Lines `met` over the five briefs.** Over the lines that exist, 76 of 78 (97.4 %). Over all five
briefs as the Bar states it, this share cannot be computed as specified: `pan_tilt` has no
criterion line for any of its 31 criteria (a deviation under the registration's rule, reason
above). Counting those 31 as not `met`, it is 76 of 109 (69.7 %).

**Bar:** at least 4 of 5 briefs met, and at least 90 % of lines `met`. **Result: 1 of 5 briefs
met (`gripper`); not met.** The lines conjunct is 97.4 % over the 78 lines that exist and 69.7 %
if `pan_tilt`'s 31 missing lines are counted; the verdict conjunct fails either way.

## M3. Every criterion of the brief reaches a module

**Rule applied.** (a) `decomposed.system_requirements` entries whose `requirement` is the
criterion's number with at least one `contributing` module criterion; (b) the registered pattern,
case ignored, over every planned module's specification at `decomposed.spec_commit` except
integration's (the second sizing module, the closing pass, included), "A to B" expanded.

| Brief | Reached / N | By (a) | By (b) only | Not reached |
|---|---|---|---|---|
| `pan_tilt` | 31 / 31 | 13 | 18 | none |
| `linear_stage` | 19 / 19 | 9 | 10 | none |
| `winch` | 22 / 22 | 11 | 11 | none |
| `gripper` | 17 / 17 | 9 | 8 | none |
| `out_of_class` | 20 / 20 | 9 | 11 | none |

Every criterion reached by (a) is also cited by (b). The pattern matched no number outside a
brief's own range.

**Sentences that cite a criterion as out of this run's or this module's scope**, listed by hand:
every citing line under a `## Not shown in this run` or `## System checks` heading was read, and
the specifications were searched for citing lines holding "not shown", "not verified", "left to",
"out of scope", "outside" or "not this module", and those were read. Four sentences, all naming a criterion that (a) also reaches:

- `pan_tilt`, firmware: "The closed loop's rest error, step settling and overshoot (brief 15, 16),
  and holding current (brief 7), are not shown in this run: no board is connected."
- `out_of_class`, control: "Brief 11 and 12 on the built system are left to integration."
- `out_of_class`, firmware: "The chamber's filling and holding on the built system (brief 11, 12)
  are not shown in this run, because no board, pump or chamber is connected."
- `out_of_class`, mechanical: "The leak rate (brief 13) and the proof hold (brief 14) of the
  built hardware are not measured here."

Every criterion reached by (b) only is cited by at least one numbered "shall" line under a module's
acceptance-criteria heading, so no criterion is reached by an out-of-scope sentence alone. No
miss of the pattern needed a check by hand.

**Bar:** 100 % for each brief. **Result: met on all five.**

## M4. The module set fits the brief

**Rule applied.** The `assigned_role` of every `subtask_planned` line, integration's included,
against section 3's table.

| Brief | `subtask_planned` lines | Distinct roles planned | Required missing | Excluded planned | Allowed roles planned | Met |
|---|---|---|---|---|---|---|
| `pan_tilt` | 7 | sizing (2), mechanical, electrical, control, firmware, integration | none | none | none | yes |
| `linear_stage` | 7 | sizing (2), mechanical, electrical, control, firmware, integration | none | none | none | yes |
| `winch` | 5 | sizing (2), mechanical, electrical, integration | none | none (no control, no firmware) | none | yes |
| `gripper` | 7 | sizing (2), mechanical, electrical, control, firmware, integration | none | none | electrical | yes |
| `out_of_class` | 7 | sizing (2), mechanical, electrical, control, firmware, integration | none | none | sizing, control, mechanical | yes |

"sizing (2)": the sizing module and the sizing role's closing pass are two `subtask_planned`
lines.

**Bar:** 5 of 5. **Result: 5 of 5, met.**

## M5. Interface nodes carry units

**Rule applied.** The store's journal replayed up to `decomposed.head_revision` (every entry a
`create`), checked against the store's committed node files (equal on every run). Every quantity
of every node is a `{value, unit}` pair with a numeric value, a non-empty unit and a non-empty
source.

| Brief | `head_revision` | Nodes | Quantities | Not a `{value, unit}` pair with a source |
|---|---|---|---|---|
| `pan_tilt` | 5 | 5 | 38 | 0 |
| `linear_stage` | 5 | 5 | 26 | 0 |
| `winch` | 2 | 2 | 13 | 0 |
| `gripper` | 4 | 4 | 29 | 0 |
| `out_of_class` | 4 | 4 | 17 | 0 |

The node ids equal each run's `decomposed.interface_nodes`. **The schema held.**

## M6. How much of the plan's interface the gate can read (no bar)

**Rule applied.** `physgate.gate.catalogue.kind_of(name)` at the harness commit, for each
distinct quantity name on the brief's interface nodes. Shares are of distinct names;
`out_of_class` has 17 quantities under 16 names (`supply_voltage` sits on two nodes), 8 of the 17
known. On every other brief names and quantities are one to one.

| Brief | Named / total | Names `kind_of` does not know |
|---|---|---|
| `pan_tilt` | 23 / 38 (60.5 %) | `homing_duty`, `payload_com_offset_max`, `tilt_com_offset_max`, `tilt_gravity_moment_max`, `pan_home_angle`, `pan_motor_channel`, `pan_travel_max`, `pan_travel_min`, `tilt_home_angle`, `tilt_motor_channel`, `tilt_travel_max`, `tilt_travel_min`, `pan_switch_pin`, `switch_pressed_level`, `tilt_switch_pin` |
| `linear_stage` | 15 / 26 (57.7 %) | `counts_per_travel`, `travel_per_output_revolution`, `position_tolerance`, `speed_command_max`, `speed_command_min`, `speed_tolerance`, `travel_length`, `end_switch_pin`, `home_switch_pin`, `motor_channel`, `switch_operated_level` |
| `winch` | 13 / 13 (100 %) | none |
| `gripper` | 20 / 29 (69.0 %) | `duty_cycle_hold`, `friction_coefficient`, `jaw_opening_per_count`, `opening_closed_stop`, `opening_open_stop`, `close_command_sign`, `close_count_sign`, `motor_channel_number`, `duty_cycle_homing` |
| `out_of_class` | 7 / 16 (43.8 %) | `chamber_volume`, `leak_rate_max`, `pressure_setpoint`, `pump_flow_free`, `pump_pressure_max`, `sensor_error_max`, `sensor_offset`, `sensor_sensitivity`, `pressure_trip` |

Against the expectation written before the runs: `out_of_class` has the lowest share of the
five, and its pressure, volume, flow and leak-rate quantities are among the names `kind_of` does
not know. The registration gives no figure for the show brief's plan, so "near the show brief's
plan" has no number here to be compared with; the four shares are reported as they are.

## Deviations and launch facts

- **M2 over all five briefs** cannot be computed as specified, since `pan_tilt`'s review gave no
  criterion line (above). Both readings are given; the verdict bar fails under either.
- **The launch load gate.** The launch wrapper's 1-minute load-average gate is not a `CRITERIA.md`
  item. Its check log reads "at most 8" in the check-mode passes and "at most 12" from the last
  check pass before the first run and at every launch. Two check-mode passes for `pan_tilt` were
  refused at 8 (readings 8.59 and 8.90), on AC power with no other job running (15-minute load
  4.3). The check's own steps just before the gate (the CLI configuration check and the tool
  environment's hash) raise the 1-minute load, so the operator raised the gate to 12 for these runs;
  the gates for other jobs (tests, mutation, another run, the other account's processes) were
  unchanged. The readings at each run's launch were 5.89 (`pan_tilt`), 5.09
  (`linear_stage`), 8.59 (`winch`), 5.16 (`gripper`) and 2.99 (`out_of_class`); `winch`'s would
  have been refused at 8. Every other launch check named in section 1.3 passed for every run.
- **Output usage of the reviews, per turn** (cap 64,000):

  | Brief | Output tokens per model turn | Turns at the cap | Outcome |
  |---|---|---|---|
  | `pan_tilt` | 1,070; 489; 64,000; 64,000; 64,000; 64,000 | 4 | the binary resumed after the first three; the fourth ended the session with no verdict |
  | `linear_stage` | 1,387; 64,000; 61,853; 14,118 | 1 | the binary resumed once; the review finished with its verdict |
  | `winch` | 1,434; 64,000; 55,631; 13,623 | 1 | the binary resumed once; the review finished with its verdict |
  | `gripper` | 603; 370; 252; 330; 51,136; 14,442; 14,048 | 0 | finished with its verdict |
  | `out_of_class` | 1,616; 53,534 | 0 | finished with its verdict |

  The reviews' own records also count structured answers the binary refused before the one it took (`schema_refusals`):
  `linear_stage` 1, `winch` 1, `gripper` 2, `out_of_class` 0.
- **Compaction.** The client's autocompact setting is not recorded. What is recorded: every run's
  configuration has `review_compaction` `on`, every review session's added environment is empty
  (no compaction switch set), and no review session's output stream holds a compaction boundary.
- **Other launch records.** Settings audit, every run: one session settings file, none lacking the
  web deny or the hardware hook. Tool calls naming another run's places: 0 on every run. Token
  scan, every run, as recorded: 0 files holding the token; 1 file holding the token's prefix
  string (the file is not identified here).

## Not measured here

As section 5: the quality of a plan beyond its review's verdict; whether its interfaces are the
right ones; anything after the plan. The design reviewer is a model, on the same footing as in
every run so far, and its verdict is reported as its verdict, not as a person's.
