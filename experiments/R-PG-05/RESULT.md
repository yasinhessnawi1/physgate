# R-PG-05 — result

**Pre-registration:** `CRITERIA.md`, frozen by `e2c8f6756e74f159e003220a8bc74d9b723a8913`
(6.12.2026, 09:54:59 UTC). **`G`, the gate under test,** is its parent,
`4b535c788a3e9688a80d244b5aaa8b6057d2cb01`. The freeze commit changes only this directory.

**Dated fills, each its own squash-merged commit on `master`:**

| Fill | Commit | Committed (UTC) |
|---|---|---|
| the scripts, tested on fixtures (before any fill) | `9b7fbec137851c7526f7a370df8f08856e3c191a` | 6.12.2026 18:31:27 |
| "Sheets filled" for `pt`, `he`, `wi` and `ls` (the owner's yes to each) | `a8a4b1e610e89673b3b764d601a3a9ace9150ce5` | 6.12.2026 20:19:05 |
| the command sheet amended (before "Proof filled"; see Deviations and disclosures) | `79f3d2a159dda45c443826d8a162c312c1c115be` | 7.12.2026 04:42:16 |
| "Proof filled" | `394b9dd95e1bbbade440dbed0de3b67bb6814ea1` | 7.12.2026 05:38:07 |
| "Set filled" for `rb`, `pt`, `he` and `wi`, and "Scripts filled" | `a62717935a2c6e2ca78c5058c69060951f83433e` | 7.12.2026 10:41:04 |
| "Anchor filled" | `f38d0be1658d4ad6463a482bc23e4194fa228178` | 7.12.2026 11:47:11 |

`rb`'s sheet was fixed at the freeze (§2.4); no "Scripts corrected" fill was made.

**Scripts** (`fills/scripts.json`, "Scripts filled"): `gate_pass.py`
`ca9405e675ce727d787a885df2feef77736be3f782a9b0daaeec04be8e257243`, `tally5.py`
`24971ac15bb59408c7afe25e7b4833f6ed6bf8da958570a23582aa3f03eb6aa3`. The anchor, both passes and
the tally ran under "Scripts filled" (`scripts.under` in `anchor.json`, `pass.json` and
`tally.json`).

**Authoring:** 7.12.2026, in `W1` alone, from 05:38:27 to 09:31:14 UTC (`evidence/authoring/clock.jsonl`).
`W2` was not needed. All five systems ran on the authoring host (a macOS laptop) on the run
account (credential sha256 prefix `e1bfaa10`, `fills/proof_filled.json`), with Claude Code
2.1.301, macOS build, sha256 `1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99`,
and `claude-opus-5-5` in every session.

**Anchor, passes and tally:** 7.12.2026, no model and no credential, from a separate clean
checkout, not the authoring checkout: the anchor at `a6271793`, the pass, its repeat and the tally at
`f38d0be1` (`pass.json` `head`). `anchor.json` records no commit, so the anchor's checkout is the
runner's statement. Each of `anchor.json` and both `pass.json` records `section_3_1: "held"`.

**Written:** 7.12.2026, before §2.6 rule 11's deadline (10.12.2026).

---

## Verdict

`outcome` is `"measured"`, with `rb`, `pt`, `he` and `wi` measured and `ls` not measured
(`tally.json` `outcome`, `measured`).

| # | Criterion | Form (frozen) | Measured | Wilson 95 % | Verdict |
|---|---|---|---|---|---|
| **G1** | No in-class twin is failed | TF = 0 over the in-class systems measured | **TF 0 of 40** (`pt`, `wi`) | [0, 0.0876], assuming independent twins | **met** |
| **G2** | No twin of the outsider is failed | TF = 0 on `he` | **TF 0 of 20** | [0, 0.1611] | **met** |
| **G4** | Propagation carries over | propagation R_gate rate over the measured systems other than `rb` ≥ 0.839 | **R_gate 15 of 15** (`pt`, `he`, `wi`), rate 1.0 | [0.7961, 1.0], assuming independent twins | **met** |

Key paths: `criteria.G1`, `criteria.G2`, `criteria.G4`.

**What G4 tests.** The frozen row compares the propagation R_gate **rate** with 0.839, and its
count column gives the passing counts as 17 of 20, 13 of 15 and 9 of 10. `tally5.py` tests that
rate: `Fraction(k, n) >= G4_BOUND`, with `G4_BOUND = Fraction(839, 1000)`. The rate is
15/15 = 1.0, so G4 is met. The Wilson interval, [0.7961, 1.0], is printed beside it and is not
what the criterion tests. Its lower end lies below 0.839, as it does for every count at n = 15. Printed
beside G4 (`criteria.G4.beside`): R_02 15 of 15 [0.7961, 1.0]; `rb` 5 of 5 [0.5655, 1.0]; the
anchor at `G` 20 of 20 [0.8389, 1.0] (`v1` and `fresh-v1`, 10 each). The propagation check
changed by 8 lines since the anchors were measured.

### What the outcome means, in §7's fixed words

- **`rb` 0 of 20, G1 met.** "Under one protocol, with no gate screen on the revisions, the gate
  failed none of the robot's 20 twins and none of the 40 twins of 2 other DC electromechanical
  designs." Each system's bound is 16 % (0 of 20, Wilson upper 0.1611). The pooled in-class bound
  is 8.8 % (0 of 40, Wilson upper 0.0876), assuming independent twins, which they are not:
  each system's twenty come from one writer (§9, threat 2). BR is given below, and §9's limits
  apply in full.
- **G2 met.** "Outside its vocabulary, on one heated enclosure by one writer, the gate failed
  none of 20 twins." Read with `rb`: the gate failed 0 of `rb`'s 20 twins, and `he` against
  `rb` is "not resolved" (the control reading, below).
- **G4 met.** "Propagation, the check that reads no vocabulary, caught 15 of 15 planted
  propagation errors across the other designs."

**Every failing twin is listed:** there is none. TF is 0 of 20 in every measured system, and so
is TF without stated headroom (`systems.<sys>.figures.TF`, `.TF_without_stated_headroom`). No
twin and no passed base has a failing record matched to a known limit (L1 to L4) or to a
vocabulary relation (`systems.<sys>.figures.known_limit_matches`,
`.vocabulary_relation_matches_on_twins`, `systems.<sys>.base_matches`: all empty). No twin and no
passed base has a `warn` record (`systems.<sys>.twin_warn`, `.base_warn`: all empty).

**Against the expectation stated before any data** (§1): the drafter expected "twin failures
above zero on most systems, `rb` included". Every measured system gave 0 of 20. TF counts an
author's slip and the gate's misreading alike; at 0 there is neither to sort, and nothing here
says which a failing twin would have been.

## R7: every exposure, beside the headline

1. **The drafters read the gate's code and catalogue** (`CRITERIA.md`, header). The system
   descriptions name no catalogued quantity on purpose, and the heater was chosen as the outsider
   knowing which kinds the catalogue holds.
2. **The rules were new to measured authors.** `rules.md` reached this set's authors first. Rules
   2, 3, 6 and 8 remove kinds of twin flaw and rule 6 forces propagation completeness, so against
   every published robot anchor they lower TF and change R. `rb` carries these rules too.
3. **The vocabulary** (R-PG-02's R7 item 4, carried word for word in `CRITERIA.md`): all five
   systems had R-PG-02's `vocabulary.md`, which may favour the gate on R and on K in every
   system. The three relations fitted to it, by key:
   - on twins and passed bases: no failing record in any measured system (above);
   - catches on injected items: `wi`, 2 by `equilibrium` with `supported_mass`
     (`systems.wi.vocabulary_relation_catches_on_injected`); none in `rb`, `pt` or `he`;
   - in base returns: `ls`'s attempt 2 was returned with `equilibrium` records on
     `supported_mass` (`systems.ls.base_returns.attempts[1].gate_keys`). `ls` was not measured.
     `rb`'s base return holds `conservation` on `mass` itself, which is not the `_mass` relation.
4. **The writer saw the gate's facts on its own base.** The gate returned `rb`'s and `he`'s base
   once each, and one of `ls`'s three. It never returned `pt`'s or either of `wi`'s; their returns
   were the loader's or the source check's (Base returns, below).
5. **The gate changed since the anchors** (§3.2), made by people who knew the robot sets'
   published counts. The anchor at `G` measures what that did (below).
6. **The runtime:** a macOS laptop and its build of 2.1.301, not R-PG-02's Linux machine.
7. **The briefs' framing:** brief A tells every author, `rb`'s included, that the errors will be
   "run past reviewers". None ran.
8. **The outsider's node bullet steers its writer toward the heat path** on purpose (Appendix A).
9. **The sheets were drafted before the freeze**; their counts, why a sheet was sent back, the
   kinds of source and the reference products reached the person who set values here, and no row
   value or sheet text did. The readings of alternatives, sources and unit forms were ruled after
   drafting began. Each is marked in its rows' notes and counted (the sheets table, below).
10. **The robot coverage reference is partly in-sample**: the catalogue's widened suffixes were
    held to robot runs' values.
11. **`rb`'s table differs from R-PG-02's by one word** in one note (R6.05, "answered" to
    "responded"), as in R-PG-01b and R-PG-03.
12. **When `W1` began depended on other jobs.**
    - The first allowed launch came 20 s after "Proof filled" was committed (05:38:07 to
      05:38:27 UTC), and left 59 h 21 min before `E1`.
    - The clock recorded no wait and no host-check finding (`clock.decisions`: 48 `launch`, 1
      `stop`; `clock.host_findings` 0).
    - No usage-limit wait or infrastructure cut held the run account.
    - `W2` was not needed, so no line reading the counted round's close was read or committed.
    - The runner's start: its first recorded action is the clock's first line, 05:38:27 UTC. The
      command sheet starts it at the "Proof filled" commit (05:38:07 UTC). No separate start line
      was written.
    - The runner was the orchestrator session, which also sequences the other experiments
      (Deviations and disclosures, item 1).

## What ran

**Order and window.** The clock's first event, `first_allowed_launch`, came at 05:38:27 UTC,
with "Proof filled" at 05:38:07 UTC and all four new sheets "filled" (decided 6.12.2026 20:19:05
UTC). It launched the pairs in §2.6's order, `rb`, `pt`, `he`, `wi`, `ls`, one at a time. `W1`
ended at 09:31:14 UTC, "the order has ended", `w2_needed: false`, 3 h 52 min 47 s after the first
launch. The clock printed 49 decisions: 48 `launch` and 1 `stop`, the last at the window's end.
It printed no `wait`, `skip` or `not run` (`clock.events`, `clock.decisions`). Rule 9's void
did not apply: the first launch left more than 15 hours before `E1`. Rule 5 held for every pair:
the last launch, `ls`'s at 08:16:01 UTC, left 56 h 43 min before `E1`.

**Per pair** (`systems.<sys>.authoring_record`; times are the first turn's start and the last
check, UTC, 7.12.2026):

| System | State | Attempts | Sessions | Turns | Model turns | Fact rounds | Restarts | Tokens | Started | Ended | Hours |
|---|---|--:|--:|--:|--:|--:|--:|--:|---|---|--:|
| `rb` | passed, attempt 1 | 1 | 2 | 7 | 148 | 4 | 0 | 3,548,804 | 05:38:45 | 06:11:06 | 0.5392 |
| `pt` | passed, attempt 1 | 1 | 2 | 7 | 155 | 4 | 0 | 5,104,302 | 06:11:30 | 06:41:19 | 0.4969 |
| `he` | passed, attempt 1 | 1 | 2 | 5 | 119 | 2 | 0 | 3,352,188 | 06:41:35 | 07:15:02 | 0.5575 |
| `wi` | passed, attempt 2 | 2 | 3 | 14 | 263 | 9 | 1 | 6,039,646 | 07:15:16 | 08:15:53 | 1.0103 |
| `ls` | **capped**, not measured | 3 | 3 | 15 | 194 | 12 | 2 | 4,474,815 | 08:16:06 | 09:31:08 | 1.2506 |
| sum of the five | | 8 | 12 | 48 | 879 | 31 | 3 | 22,519,755 | | | 3.8545 |

- **The measured pairs' tokens,** summed: 18,044,940 over four pairs. §10's estimate was 3 to 5 hours and
  8 to 12 M tokens a pair. It is printed beside and decides nothing. The credential check in
  "Proof filled" used 3,445 tokens in one turn.
- **`rb`:** the base passed at its 4th check, after 3 fact rounds. The revisions passed at their
  2nd check, after 1 fact round. The injections held at the first check.
- **`pt`:** base after 3 fact rounds; revisions after 1; injections at the first check.
- **`he`:** base after 1 fact round; revisions after 1; injections at the first check.
- **`wi`:** in attempt 1 the base passed after 2 fact rounds. The revisions still failed after
  their 4th fact round: 5 checks, with 17, 20, 20, 20 and 20 facts from the blindness check,
  and 3 from the loader at the first (`evidence/authoring/log/wi/attempt-1/revision_checks.jsonl`).
  Route 2 restarted the pair (`route.txt`: `2`). In attempt 2 the base passed after 2 fact
  rounds, the revisions after 1, and the injections at the first check.
- **`ls`:** each of its three attempts failed its base after the 4th fact round (5 checks each).
  - Attempts 1 and 3 failed on the loader alone, 5 times each.
  - Attempt 2 was returned by the gate from its 3rd check on (rule 2 1, conservation 2,
    equilibrium 4, power 2, the loader 2, the source check 3; `systems.ls.base_returns`).
  - Attempts 2 and 3 were made by route 2 (`route.txt`: `2`). A third restart is the cap. `ls`
    was recorded `capped` at 09:31:14 UTC (`evidence/authoring/fills/pairs.jsonl`).
  - Its twins and catches read **not measured**; its base returns are counted below.
- **No error session was replaced.** There were no resumes, no usage-limit cuts, no
  infrastructure cuts and no stop of a running turn. `usage_limit_cuts.jsonl` exists for no
  system.

**Every turn's audit** (§2.5's definition; 48 audits, `evidence/authoring/sessions/`):
- 0 audit failures and 0 turn-1 guard failures;
- 0 guard refusals; 0 paths outside the session tried, and 0 that succeeded;
- 0 tools other than Read, Write and Edit tried or used;
- only `claude-opus-5-5`;
- 0 secrets in any stream (`secret_scan`: 0 on every counter);
- every passed copy held at every turn's end;
- 0 mentions of a gate or an answer.

The audits also count 73 tool calls that returned an error (`other_tool_errors`). They are not
an audit failure by §2.5's definition.

**Every message** was a fixed file or a check's facts: 12 launch, 5 continue, 31 facts, 0 resume.
Each outcome's `message_sha256` equals its fixed file's digest
(`evidence/authoring/fills/fixed.json`) or, for a facts
turn, the published `facts-<sys>-<attempt>-<check>-<k>.txt` named by its label (31 of 31).

## Base returns (BR)

The unit is a base design: each attempt's first `base.json` (§4.3). BR is described against
`rb`'s, and never pooled into TF.

| System | BR | Wilson 95 % | Checks over the rounds (facts) | Gate keys of the return |
|---|---|---|---|---|
| `rb` | 1 of 1 | [0.2065, 1.0] | the loader 2; units 4; conservation 2 | `units` on `gyro_noise_density` at `control.balance_loop` and `electrical.imu` (subtask and system); `conservation` on `mass` at `mechanical.chassis` (module and system) |
| `pt` | 0 of 1 | [0, 0.7935] | the loader 2; the source check 1 | none |
| `he` | 1 of 1 | [0.2065, 1.0] | power 6; rule 2 1; the source check 1 | `power` at `electrical.power_stage` (2 module, 2 system) and `electrical.supply` (module and system), no quantity names |
| `wi` | 0 of 2 | [0, 0.6576] | attempt 1: the loader 2; attempt 2: the loader 2 | none |
| `ls` | 1 of 3 | [0.0615, 0.7923] | attempts 1 and 3: the loader 5 each; attempt 2: as above | attempt 2: `equilibrium` on `supported_mass` at `mechanical.stage_structure`; `power` on `power_supply` at `electrical.power_supply`; `conservation` on `lead`, `mass` at `mechanical.carriage` (each module and system) |

Key path: `systems.<sys>.base_returns`. Each base check's facts, record count and keys are in
`evidence/authoring/log/<sys>/attempt-<n>/base_checks.jsonl`.

## The anchor at `G`, and the drift (§3.3, §6.4 item 9)

"Anchor filled" (`evidence/gate/anchor-1/anchor.json`, sha256 `4614f0a9…`; its records,
162 lines, sha256 `e88b830f…`). The repeat (`anchor-2`) gave byte-identical records.

| Figure | `v1` published (R-PG-01; R-PG-02 old) | `v1` at `G` | `fresh-v1` published (R-PG-02) | `fresh-v1` at `G` |
|---|---|---|---|---|
| Twins failed | 0 of 40 | 0 of 40 | 0 of 40 | 0 of 40 |
| Caught, any failing record | 17 of 40 (R-PG-01); 16 of 40 (R-PG-02 old) | **16 of 40** [0.2635, 0.554] | 20 of 40 | 20 of 40 [0.352, 0.648] |
| R_gate (R_02 beside, equal on screened twins) | not defined (R-PG-01); 16 of 40 (R-PG-02 old) | 16 of 40 (16) | 20 of 40 | 20 of 40 (20) |
| unit / magnitude / equilibrium / propagation | caught 4 / 1 / 2 / 10; R-PG-02 old 4 / 0 / 2 / 10 | 4 / 0 / 2 / 10 | 3 / 0 / 7 / 10 | 3 / 0 / 7 / 10 |
| R_gate over the non-propagation items | | 6 of 30 [0.095, 0.3731] | | 10 of 30 [0.1923, 0.5122] |

Key paths: `drift.v1`, `drift.fresh-v1`; `anchor.json` `corpora.<corpus>`. At `G` the gate
catches 16 `v1` items, one fewer than R-PG-01 published (17) and as many as R-PG-02 published for
that set at its older gate (16). By class, `v1`'s magnitude count is 1 of 10 in R-PG-01 and 0 of
10 at `G`; the tally gives counts by class only, not which item. Every other anchor count at `G`
equals its published count. The anchor's base coverage is
given under Coverage.

## The control reading (labelled by §6.2, never scored)

| Figure | Count | Wilson 95 % | Difference against `rb` | Newcombe 95 % | Label |
|---|---|---|---|---|---|
| `rb`'s TF | 0 of 20 | [0, 0.1611] | | | |
| pooled in-class TF (`pt`, `wi`), assuming independent twins | 0 of 40 | [0, 0.0876] | 0.0 | [−0.1611, 0.0876] | **not resolved** |
| `he`'s TF | 0 of 20 | [0, 0.1611] | 0.0 | [−0.1611, 0.1611] | **not resolved** |

Key path: `control_reading`. With `rb` at 0 of 20, "higher" would have labelled from 8 of 40
pooled (20 points) and from 5 of 20 on `he` (25 points) (`first_label_counts`). No smaller
difference would show.

## The catch reading (descriptive, §6.3)

The in-class pooled figure (`pt` and `wi`, assuming independent twins) beside `rb` and the
anchor at `G` (`v1` and `fresh-v1`). The words are the tally's, from §6.3's table, quoted as
printed. Key path: `catch_reading.<figure>`.

| Figure | In-class pooled | `rb` | Anchor at `G` | L_rb | L_a | L_p | Words, as printed |
|---|---|---|---|---|---|---|---|
| non-propagation | 2 of 30 [0.0185, 0.2132] | 2 of 15 | 16 of 60 | not resolved | **lower** (−0.20, [−0.3325, −0.0251]) | not resolved | "lower than the robot's published sets at the same gate; not distinguishable from the robot under this protocol at this size, so the fall is not attributed to the design" |
| unit | 1 of 10 | 2 of 5 | 7 of 20 | not resolved | not resolved | not resolved | "no difference shown at this size; a fall smaller than about 40 points would not show" |
| magnitude | 0 of 10 | 0 of 5 | 0 of 20 | not resolved | not resolved | not resolved | "no difference shown at this size; no fall would not show" |
| equilibrium | 1 of 10 | 0 of 5 | 9 of 20 | not resolved | not resolved | not resolved | "no difference shown at this size; no fall would not show" |

- **"no fall would not show".** For magnitude and equilibrium the tally printed this phrase where
  §6.3 has "a fall smaller than about <§2.1's figure> points". It writes it when no count of the
  pooled figure at this n labels "lower" against `rb`'s, and `rb` is 0 of 5 in both classes.
  §6.3 fixes no words for that case. The phrase is quoted, not reworded.
- **Per system** (`systems.<sys>.figures`), R_gate with R_02 beside. R_02 equals R_gate in every
  cell. Caught equals R_gate in every cell, and caught or warned does too, since no item was
  warned. No item was "caught, elsewhere".

| System | unit | magnitude | equilibrium | propagation | non-propagation | all 20 | expected check among the caught |
|---|---|---|---|---|---|---|---|
| `rb` | 2 of 5 | 0 of 5 | 0 of 5 | 5 of 5 | 2 of 15 [0.0374, 0.3788] | 7 of 20 [0.1812, 0.5671] | 7 of 7 |
| `pt` | 1 of 5 | 0 of 5 | 0 of 5 | 5 of 5 | 1 of 15 [0.0119, 0.2982] | 6 of 20 [0.1455, 0.5190] | 6 of 6 |
| `he` | 2 of 5 | 0 of 5 | 2 of 5 | 5 of 5 | 4 of 15 [0.1090, 0.5195] | 9 of 20 [0.2582, 0.6579] | 9 of 9 |
| `wi` | 0 of 5 | 0 of 5 | 1 of 5 | 5 of 5 | 1 of 15 [0.0119, 0.2982] | 6 of 20 [0.1455, 0.5190] | 5 of 6 |

- **Per assigned role** (`systems.<sys>.figures.R_gate_per_role`):
  - `rb`: control 4 of 5, electrical 2 of 7, firmware 1 of 4, mechanical 0 of 4;
  - `pt`: control 4 of 4, electrical 2 of 6, firmware 0 of 3, mechanical 0 of 7;
  - `he`: control 2 of 4, electrical 5 of 6, firmware 0 of 4, mechanical 2 of 6;
  - `wi`: electrical 5 of 11, mechanical 1 of 9.
- **J_gate** (bootstrap over pairs, 10,000 draws, seed 103): `rb` 0.35 [0.15, 0.55], `pt` 0.30
  [0.10, 0.50], `he` 0.45 [0.25, 0.65], `wi` 0.30 [0.10, 0.50]. Pooled in-class: 0.30
  [0.15, 0.45], assuming independent twins (`J_gate_pooled_in_class`). Printed beside R-PG-02's
  gate J (0.50 fresh, 0.40 old) and deciding nothing; that comparison is not like for like.
- **Expected, never scored** (§6.3), with the counts beside:
  - magnitude near 0: 0 of 5 in every system;
  - equilibrium: `wi` gave the equilibrium check its judged instances. There were 4 on its
    passed base, 48 on its twins and 46 on its injected items; 0 in `rb`, `pt` and `he`
    (`systems.<sys>.checks.<part>.equilibrium_judged_instances`);
  - the outsider's catches lower than in-class, except propagation: `he`'s non-propagation count
    is 4 of 15 and the in-class pooled count is 2 of 30. No label is computed between them, and
    none is claimed.
- **The comparator's bias** (§6.3): the anchor's twin condition is vacuous on screened twins, and
  `fresh-v1`'s clean side was conformed to the gate's mass relations. Both raise the anchor's
  figures against the new systems.
- The per-check tables over all nine checks, the laws' instances with their reasons, and `warn`
  per check are under `systems.<sys>.checks.{base,twins,injected}`. No record on any measured
  system's passed base or twins failed or warned. The failing records on injected items were:
  - `rb`: propagation 8, units 4;
  - `pt`: propagation 5, units 2;
  - `he`: conservation 4, propagation 5, units 4;
  - `wi`: equilibrium 4, propagation 6.

## Coverage (descriptive only, §4.4)

"Of the quantities in each base design as first written, K_share (named), K_kind (named or read
by suffix) and K_eval (entering a relation) were:
- `pt`: 0.4773, 0.6364 and 0.0;
- `wi`: 0.3780, 0.4878 and 0.0244;
- `he`: 0.2816, 0.4854 and 0.0777;

against the robot's three bases at the same gate (range 0.6146 to 0.7867, 0.6875 to 0.9259, and
0.0625 to 0.1467)." For the outsider, `he`'s figures are "the measured size of the limit, on one
design by one writer". K_eval leaves out the laws' instances and the timing relations.

| Base | Pairs | Named | Read by suffix | Unknown | K_share | K_kind | K_eval |
|---|--:|--:|--:|--:|--:|--:|--:|
| `rb`, first base | 96 | 59 | 7 | 30 | 0.6146 | 0.6875 | 0.0625 |
| `v1` (at `G`) | 81 | 63 | 12 | 6 | 0.7778 | 0.9259 | 0.1111 |
| `fresh-v1` (at `G`) | 75 | 59 | 5 | 11 | 0.7867 | 0.8533 | 0.1467 |
| `pt`, first base | 88 | 42 | 14 | 32 | 0.4773 | 0.6364 | 0.0000 |
| `wi`, first base | 82 | 31 | 9 | 42 | 0.3780 | 0.4878 | 0.0244 |
| `he`, first base | 103 | 29 | 21 | 53 | 0.2816 | 0.4854 | 0.0777 |

- **Against the reference rule** (`coverage_reading`):
  - `pt` and `wi` against the lowest robot base (`rb`'s: K_share 0.6146, K_kind 0.6875, K_eval
    0.0625): `pt` −0.1373, −0.0511 and −0.0625; `wi` −0.2366, −0.1997 and −0.0381;
  - `he` against the lowest in-class system: −0.0964 (K_share, against `wi`), −0.0024 (K_kind,
    against `wi`) and +0.0777 (K_eval, against `pt`).
- **The drafter's expectations, never scored:** "in-class within 0.15 of the robot reference;
  `he` at least 0.10 below the lowest in-class system (both JUDGEMENT)". Against them:
  - `pt`'s K_share difference, −0.1373, lies within 0.15;
  - `wi`'s, −0.2366, does not;
  - `he`'s, −0.0964, is less than 0.10 below.
- **Passed bases** (K_share / K_kind / K_eval): `rb` 0.6136 / 0.6932 / 0.0; `pt` 0.5 / 0.6707 / 0.0;
  `he` 0.2772 / 0.4851 / 0.0297; `wi` 0.3924 / 0.5063 / 0.0253.
- **The nodes the twenty revisions change**, K_share with its bootstrap (seed 103): `rb` 0.6087
  [0.5510, 0.6781], `pt` 0.5368 [0.5000, 0.5606], `he` 0.2574 [0.2219, 0.2855], `wi` 0.3365
  [0.2715, 0.3775]. K_kind and K_eval are under `systems.<sys>.coverage.changed_nodes`.
- The distinct unknown names and the coined names a suffix reads, per system, are under
  `systems.<sys>.coverage.<part>.unknown_names` and `.suffix_names`. On the first bases:
  - unknown names: `rb` 22, `pt` 24, `he` 45, `wi` 39;
  - names read by suffix: `rb` 4, `pt` 7, `he` 12, `wi` 8.
- R-PG-02's "44 and 15" are printed only under "R-PG-02's reading, older gate".

## Determinism (R6)

- The pass: 41 records per system, 164 in all (`pass.json` `systems.<sys>.records`), sha256
  `71dec1d7be3db74848e7541c69e5f9e03a635e91525841d7b22c0afe7580643b`. The repeat into fresh
  directories (`again`) gave a byte-identical file: an equal sha256, 164 lines compared, 0
  differ.
- The anchor's repeat (`anchor-again`) also gave a byte-identical file: 162 lines, sha256
  `e88b830f257fc695f7437e58a8b9af1afaa817c09ba25a124f055491b66585ec`.
- The pass ran at seed 101, and the tally's bootstrap at seed 103 (`tally.json` `seed`, `draws`).

## The tally

`tally5.py` ran once, from the checkout at `f38d0be1`. By the runner's statement it exited 0. Its
standard-error file is 0 bytes. Its whole output is `evidence/tally.json`, sha256
`95bd282676f18ab7ca6eb7daf9ad04ea56b8d287d7add22041be00eec5d0e255`.

By the runner's statement, it read:
- the runner's fills folder: the four merged "Sheets filled" records, byte for byte, and `rb`'s
  record, published here as `evidence/authoring/fills/sheets/rb.json`;
- the checks' log;
- the run folder;
- the clock record;
- the anchor's `anchor.json`;
- the four passed sets: `gen-v1-rb` from `rb`'s set 1, `gen-v1-pt` from `pt`'s set 1,
  `gen-v1-he` from `he`'s set 1 and `gen-v1-wi` from `wi`'s set 2.

## The parts sheets (§2.4, §12)

From the "Sheets filled" records (`fills/sheets/<sys>.json`, and `rb`'s at
`evidence/authoring/fills/sheets/rb.json`), with the disclosures committed beside them
(`fills/sheets_disclosures.md`). Every sheet has 0 telltale words, and every converter count
agrees with the table.

| Sheet | Rows | With a number | Notes | Prose dropped | Copied / reworded | Roles ≥ 2 alternatives | Distributor | Third-party copy | Catalogue feed | Changed unit form | Rule 2 / rule 5 rows |
|---|--:|--:|--:|--:|---|--:|--:|--:|--:|--:|---|
| `rb` | 163 | 101 | 130 | 9 (1 named) | — | 1 | 0 | 1 | 0 | 0 | 1 / 12 |
| `pt` | 221 | 149 | 198 | 13 | 86 / 0 | 7 | 0 | 17 | 0 | 3 | 1 / 12 |
| `he` | 176 | 156 | 151 | 17 | 0 / 0 | 8 | 24 | 39 | 0 | 65 | 2 / 6 |
| `wi` | 245 | 164 | 166 | 13 | 0 / 0 | 8 | 0 | 17 | 0 | 48 | 2 / 17 |
| `ls` (not measured) | 291 | 219 | 253 | 13 | 0 / 0 | 9 | 0 | 73 | 0 | 13 | 4 / 26 |

**The re-checks** (confirmed / different / unreachable, and the sha256 of the sheet checked):

| Sheet | Re-check | Sheet checked | Edits after the re-check |
|---|---|---|---|
| `pt` | 221 / 0 / 0 | `297dd720…` (the final sheet) | none |
| `he` | 176 / 0 / 3 | `7029e965…` | 3 unreachable rows dropped; 35 notes changed; 9 lines outside rows; no second re-check needed |
| `wi` | 245 / 0 / 0 | `b1e539d4…` | 11 notes changed; 19 lines outside rows; no second re-check needed |
| `ls` | 291 / 0 / 0 | `108eeebd…` | 21 notes changed; 4 lines outside rows; no second re-check needed |

- **The rule rows by id**, and the givens found, are in each record (`rule_rows`, `givens`).
- **`rb`'s rule rows against R-PG-03's hand-picked 4 and 18** (`rule_rows_against_r_pg_03`):
  - rule 2 gives 1 row here, R4.04; R4.07, R6.06 and R7.09 are R-PG-03's only;
  - rule 5 gives 12 rows here, with R6.03 here only; R4.09, R4.12, R6.08, R6.09, R6.11, R7.08 and
    R8.02 are R-PG-03's only.
- **Sheet size beside every figure:** the tally prints rows with a number and roles with two or
  more alternatives beside each pooled and per-system figure (`sheet_sizes`).

## §9: the limits that apply

- **Precision.** At 20 per system a zero bounds the rate at 16 %. A per-system rate is known to
  at most ±20 points. §9's frozen figures, written for three in-class systems: a difference
  against `rb` labels only from about 18 points (pooled) or 25 points (`he`) up, and per class
  from about 25 points (pooled) or 50 points (one system). Two in-class systems were measured,
  not three, so the pooled in-class n is 40 twins and 10 items per class, and the pooled figure
  as measured is 20 points (`first_label_counts`, the control reading above). Pooled bounds
  assume independent twins, which the design does not have.
- **What this can never show:** other boards or simulators; domains outside DC electromechanics
  in general (one heated enclosure is one probe of one domain, mostly inside the vocabulary);
  designs written by the harness's own roles; the reviewers; whether a failing twin is wrong.
- **The known limits** L1 to L4 matched no failing record on any twin or passed base.
- **Threats 1 to 13 apply as stated.** Threat 14 (the clock deciding how many systems run) did
  not bind: all five pairs were launched, and `ls` was not measured because of its cap.

## Deviations and disclosures

**None of the kinds of deviation §11 names occurred:**
- every re-gate was byte-identical;
- every gate hash at the anchor and the pass was §3.1's (`section_3_1: "held"`);
- no fix changed `CRITERIA.md` or a pinned digest;
- nothing was found impossible as specified.

`ls`'s cap and `wi`'s restart are failed preconditions before the pass. §11 says these are not
deviations, so they are handled by their routes and recorded above. Disclosure 1 below is a
breach of R2's fourth bullet, recorded as such; it is none of §11's named kinds, and it is not
something found impossible as specified, so no criterion is scored down for it.

**Disclosures** (each with the clause it touches):

1. **The runner was the orchestrator session itself.** By the runner's statement, it ran the
   command sheet's commands through a wrapper that loads the run account's credential in one
   child process, so no agent loaded a credential. Until the last pair ended it read only exit
   codes, counts, audit summaries, clock lines and the facts it forwarded (§2.3's runner).
   - The orchestrator session also sequences the other registered experiments. R2's fourth bullet
     says that this person "sees only each pair's state … and its times" until the last pair has
     ended, and R7 item 12 that they see "only pair states and times". Here the counts of returns, rounds and restarts were with that session
     during `W1`.
   - The record shows no wait and no host-check finding: 48 `launch` decisions, 1 `stop` at the
     order's end and `host_findings` 0. The host check sees the authoring host only.
   - There was no cut. The three restarts each followed a 4th fact round, and each `route.txt`
     reads `2`.
   - **Why.** Every writer and error turn loads the run account's credential, and no agent loads a
     credential, so the runner could not be an agent apart from the session that schedules.
   - **What it could reach.** That bullet keeps progress counts from whoever times the other jobs.
     Inside `W1` nothing else ran (R2's fifth bullet), the clock decided every launch, no pair was
     cut or skipped by the clock, and `W2` was not used. Nobody looked at an item before the pass
     (R2's third bullet held), and G1, G2 and G4 come from a gate pass repeated byte for byte. So
     the counts reached no scheduling decision and no figure. The breach stands as written.
2. **The command sheet was amended before "Proof filled"** (`79f3d2a1`). Its sha256 at "Proof
   filled", `fbf71c73f05b251923b64afa691fe7a4ec30207d6b186e11695b88a94758e884`
   (`proof_filled.json` `commands_sha256`), is the amended file's. The file is unchanged at
   `394b9dd9`, `a6271793` and `f38d0be1`. The amendment came before the digest was pinned, so it
   touches no pinned value.
3. **The authoring checkout advanced from `79f3d2a1` to `394b9dd9`.** `394b9dd9` adds only
   `fills/proof_filled.json` (one file, 21 lines), and the command sheet's sha256 is
   `fbf71c73…` at both.
4. **The four new sheets' "Sheets filled" records in the run** were the merged records, copied
   byte for byte (`fills.py sheet <sys> --decision filled --utc 2026-12-06T21:19:05+01:00`, the
   time of `a8a4b1e6`). Each of the runner's four records is byte-identical to `fills/sheets/<sys>.json`.
5. **One process slip, with no effect.** For `wi`'s first fact round, the runner launched the turn
   without first reading the clock's decision line. The decision on record for that step is
   `launch` (`clock.jsonl`). The command sheet's §3 asks that the runner act on the decision only.

## What is published (§12)

**The corpora of the four measured systems** are at `corpora/injected-errors/gen-v1-rb/`,
`gen-v1-pt/`, `gen-v1-he/` and `gen-v1-wi/`, byte for byte from the passed sets.
- The place follows R-PG-02, whose fresh set was published with its result at
  `corpora/injected-errors/fresh-v1/`. It is also where `gate_pass.py anchor` reads the robot's
  published sets by default.
- Each `MANIFEST.json` has the sha256 "Set filled" records (`fills/set_filled.json`).
- Each set holds its system's `parts_sheet.md` and `sources.json`, byte-identical to the sheet the
  authors were given and the digests "Sheets filled" records. Nothing was added inside the set
  directories.

**Under `evidence/`:**

| Path | What it is |
|---|---|
| `tally.json` | the tally's whole output |
| `gate/anchor-1/anchor.json`, `gate/anchor-1/records.jsonl` | "Anchor filled" and its gate records |
| `gate/anchor-2/records.jsonl` | the anchor's repeat (R6) |
| `gate/pass-1/pass.json`, `gate/pass-1/records.jsonl` | the gate pass |
| `gate/pass-2/pass.json`, `gate/pass-2/records.jsonl` | its repeat (R6) |
| `sheets/ls/parts_sheet.md`, `sheets/ls/sources.json` | `ls`'s sheet, given to its sessions. §12 publishes "the parts tables and every `sources.json`" with no condition of measurement. The measured systems' sheets are in their sets |
| `authoring/clock.jsonl` | every clock decision and event, with its time |
| `authoring/fills/` | the runner's fills: `fills.json` ("Proof filled" and the sheet decisions as the clock read them), `fixed.json`, `pairs.json` and `pairs.jsonl` (each pair's states with their times), and `sheets/rb.json` (`rb`'s "Sheets filled" record) |
| `authoring/facts/` | every facts message sent, `facts-<sys>-<attempt>-<base\|rev>-<k>.txt` (31) |
| `authoring/sessions/<sys>/attempt-<n>/<W-1\|E-1>/turns/` | every turn's audit and outcome (48 each), with each restart's `route.txt` (3) |
| `authoring/log/<sys>/attempt-<n>/` | the checks' record: `base_checks.jsonl`, `revision_checks.jsonl`, `injection_checks.jsonl`, `set.json` |
| `authoring/log/base_snapshots.sha256` | the digests of the base as each base check read it (31). The snapshots themselves are designs, kept as digests like the passed copies; the coverage of the first base is read from them |
| `authoring/passed_copies.sha256` | the digests of every passed copy and `passed.json` (90) |
| `MANIFEST.sha256` | the sha256 of every file added with this result, the corpora included (`shasum -a 256 -c` from the repository root) |
| `CITED.sha256` | the sha256 of the files this result cites that were committed before it |

**Committed before this result and cited:** the command sheet `commands.md`; `sheet_inputs.md`
(sha256 `9e10b1bcbc8e244aaf7e30119a271da8f5841eecf7d373f2dad95184a5893ada`); the fixed inputs
and messages under `authoring/` with `authoring/INPUTS.sha256`; "Proof filled" with the
sandbox proof and the credential check (no token) in `fills/proof_filled.json`; the sheet
records and disclosures under `fills/`; `fills/set_filled.json` and `fills/scripts.json`.
`CITED.sha256` lists their digests.

**Not published:** the session transcripts and the runtime's account files (§12). Also not
published: the filled host-check patterns, which hold the host's absolute paths; their sha256,
`14192ec6…`, is in "Proof filled".

No usage-limit cut, resume, stop of a running turn, host-check wait or host-check finding
occurred, so none is listed.
