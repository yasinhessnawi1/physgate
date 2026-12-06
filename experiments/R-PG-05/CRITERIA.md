# R-PG-05: pre-registration. Does the physics gate's behaviour on planted errors carry over to other designs?

**The id.** `R-PG-05`: R-PG-03's frozen criteria reserve `R-PG-04` for an amendment of R-PG-03,
and this experiment is not that amendment.

**Status:** frozen as soon as this text was final, on 6.12.2026, the freeze commit's UTC
date. No date was set in advance.
- **The parts fixed when sheet drafting started** were extracted verbatim into one file on
  5.12.2026, before any sheet was drafted (see the end of §2.2). Its sha256 is
  `9e10b1bcbc8e244aaf7e30119a271da8f5841eecf7d373f2dad95184a5893ada`, and it is published with
  this experiment as `sheet_inputs.md`. It holds four sections:
  - §2.1 and §2.2, each with its own heading line;
  - all of rule 1 of §2.6, and §2.4's minimums and givens, each without the extract's own heading
    line (`### §2.6 rule 1`, `### §2.4 minimums and givens`).

  Checked by script at the freeze (`freeze/freeze_fills.py`, against `sheet_inputs.md`): each of the
  four sections occurs exactly once in this file, byte for byte (1, 1, 1 and 1 times).
- **`G`, the gate under test,** is the commit on which the freeze commit is made (its parent). The
  freeze commit changes only this experiment's directory, so its gate is `G`'s.
- The freeze commit fills every tree, blob and digest of §3.1, read by script at `G`.
- No gate, catalogue, bounds, law or promotion change made after `G` reaches the anchor or the
  pass (R1, R3).

Facts are filled later, each in its own dated commit, and none is a choice:
- **"Proof filled"**: before the first allowed launch (§2.6). It holds:
  - the authoring sandbox proven on the authoring host (§2.3);
  - the pinned binary's sha256 checked;
  - the run account's credential proven (§3.4);
  - the command sheet's sha256;
  - the proof's time.
- **"Sheets filled"** (or "not filled") for every new system, **decided before the first allowed
  launch** (§2.6 rule 4). It records each parts table's and `sources.json`'s sha256, the counts,
  the rule rows and the givens (§2.4). The tables themselves are published with the set (§12), so
  they are not on `master` while the pan-tilt head's full run can read it. `rb`'s sheet is fixed
  at the freeze (§2.4).
- **"Set filled"**: each system's corpus manifest digest, after its checks (§2.5), before the
  gate pass.
- **"Scripts filled"**: before the anchor is read. `gate_pass.py` and `tally5.py` are written and
  tested on fixtures only (§13), and their sha256 are recorded and published. From then on,
  `gate_pass.py` refuses any digest of either script other than that one, or one recorded in a
  dated **"Scripts corrected"** fill (R1). Each pass records which of the two it ran under.
- **"Anchor filled"**: the same-gate robot reading (§3.3), counts only, by the gate-only script at
  `G`, after "Scripts filled" and before the gate pass of the new set.
  - It names the two scripts' sha256 recorded at "Scripts filled".
  - It reads only fixed published corpora at a pinned gate, so its timing cannot steer anything.

**Rule:** nothing in this file may change after the first metric is produced.
- A measurement that turns out to be impossible as specified is recorded in `RESULT.md` as a
  deviation. The criterion it feeds is scored as **not met**; it is never rewritten (§11).
- A system not measured under §2.6's clock rule is **not a deviation**: its figures read "not
  measured".
- **If `rb` has no passed set** (§2.6 rule 8), the experiment is reported **"registered, not
  run"**: no criterion is scored and no figure is claimed. The authoring record is still
  published.
- An amendment is a new experiment that cites this one.

**Cites:**
- R-PG-01 and R-PG-02: their published gate counts. Their two published corpora are also
  **re-gated by script at `G`, counts only** (§3.3). No item of them is read, and nothing of
  theirs is re-scored or changed.
- R-PG-02's authoring procedure: the runner with a fixed command sheet, the sandbox guard, the
  proof on the scripted endpoint, the checks between sessions, and a fixed continuation message.
- R-PG-03's authoring inputs, used unchanged except for Appendix A:
  - its edited parts table and its converter call, for `rb` (§2.4);
  - `rules.md`, the briefs, the launch and resume messages, and the facts template;
  - its session bounds, audit definition and routes.
- **R-PG-03 has authored no set**, so its rules reach a measured set's authors here for the first
  time (R7).

**What the drafters read, disclosed.**
- **r1:** the gate's code (`gate/catalogue.py`, `gate/laws.py`, `gate/check_laws.py`,
  `gate/check_magnitude.py`, `gate/result.py`, and the runner's stamping of `warn`); the
  instrument's corpus format and gate entry points; R-PG-01's and R-PG-02's criteria and results
  (R-PG-01's result includes a per-artefact table); R-PG-02's regate script and its tally's function
  list; R-PG-02's frozen author inputs (the briefs, the common files, the parts sheet's first rows);
  R-PG-03's criteria and its authoring scripts' headers.
- **r2 and r3:**
  - R-PG-02's criteria §1 to §5 and its result's authoring and pre-run lines;
  - its authoring record's `README.md`, guard, settings, sandbox-proof files and continuation
    message, and the process lines of its provenance;
  - R-PG-03's criteria (the id line, §2.4, §2.5's routes, §7's opening, §10's account paragraph,
    Appendices A and B), its `brief_A.md`, launch and resume messages, and its scripts' bounds,
    binary digests, proof and binary functions;
  - the gate's check registry, relation table and record fields, and R-PG-02's tally function
    list.
- **r4 and r5:**
  - the r3 text and the extract of its fixed parts; the independent review of r4;
  - R-PG-03's `sheet_check.py` header (how its edited table is made);
  - the names of R-ROLE-01's launch-script stages and the files it writes (no file's content);
  - the criteria candidates of R-EV-01, R-ROLE-01 and R-ABL-01: their deadlines, their rules on
    other runs, and R-EV-01's environment section;
  - the evaluation's hour estimates;
  - the converter's label handling;
  - a search of the repository's experiment launchers for state files (none was found).

  No gate code, no sheet and no corpus or record was read for r4.
- **Never read by any drafter:** a corpus; any item-level record of any set (no facts message of
  any authoring); a review; a gate record of any set; held-out material. Nothing here is drawn
  from an item of any set.

---

## 1. Question

**Does the physics gate (ARCH-080, ARCH-082, ARCH-083, ARCH-084) behave on other designs as it
behaves on the balancing robot?** It is measured on planted errors in four new designs, gate only
and in both directions every time, against a robot control made under the same protocol:
- the share of revisions written as correct that the gate **fails** (twin failures), and of new
  base designs it returns. **These are scored** (G1, G2);
- the share of planted propagation errors it catches. **Scored** (G4);
- the share of the other planted errors it fails **for the right reason**, by class:
  **descriptive**, under a fixed reading (§6.3);
- the share of a design's quantities the gate can name, read or judge (**coverage**):
  **descriptive**.

**Why it is asked.** Every measured gate figure so far comes from one design class: a stand-in
built from the Balboa 32U4 parts sheet.
- R-PG-01 caught 17 of 40 planted errors and failed 0 of 40 clean twins. R-PG-02 rejected 20 of 40
  for the right reason on its fresh set and accepted 40 of 40 old twins. **Every one of those twins
  had passed a gate before it counted.**
- R-PG-02's own result says nothing there generalises beyond that design class.
- The gate's reach is its vocabulary. A check judges a quantity only by a catalogued name or a
  closed list of suffixes, and records everything else `unchecked`, never passed. That vocabulary
  is DC electromechanics.

**Three comparisons, so design, protocol and gate are not confounded:**

| Comparison | What differs | What it isolates |
|---|---|---|
| the four new systems against the **robot control `rb`** | the design only: same gate `G`, same briefs, rules and protocol, same unscreened twins | the design |
| `rb` against the **robot's published sets at `G`** (§3.3) | the protocol only: unscreened twins and `rules.md` here; gate-screened twins and older briefs there | the screen and the protocol |
| the published sets at `G` against their **published counts** | the gate only (§3.2's changes since) | the gate's drift |

**Not asked:** any reviewer layer; the gate on real agent-written runs; other boards or
simulators; anything of R-PG-03.

### Hypotheses and expectations (stated before any data)

- **H1:** inside DC electromechanics, the gate fails a twin no more often than it fails the
  robot's twins under the same protocol. G1 is the absolute half.
- **H2:** outside it, likewise. G2 is the absolute half.
- **H3:** the vocabulary-bound catches (unit, magnitude, equilibrium) in-class are not far below
  the robot's. Descriptive (§6.3).
- **H4:** propagation is caught near always on every design (G4). Coverage is near the robot's
  in-class, and lower outside (descriptive).

**How the relative halves of H1 and H2 are read.** By the labelled difference against `rb` (§6.2):
- only **"higher"** refutes them;
- **"not resolved"** supports nothing below the smallest difference that shows (§2.1's table:
  18 to 27 points for the pooled in-class figure, 25 to 35 points for `he` alone).

**The expected twin-failure level, stated now.** Twins here are not gated before they count
(§2.5).
- The one unscreened robot observation is R-PG-02's first gating of its fresh clean revisions: **all
  40 came back on the conservation check, 231 failing records, every one a mass relation.** Whether
  they came from the base or from the revisions is not published.
- Here the base is gated first, which removes failures the base carries. Failures a revision adds
  remain.
- So the drafter expects **twin failures above zero on most systems, `rb` included**.

## 2. The set: `gen-v1`

### 2.1 Shape (fixed)

| Corpus | System | Inside the vocabulary? | Domains | Items | Classes |
|---|---|---|---|---|---|
| `gen-v1-rb` | **the robot control:** the self-balancing robot on R-PG-03's edited copy of R-PG-02's parts table | yes (the anchor design) | mechanical, electrical, control, firmware | 20 injected + 20 twins | 5 each of `unit`, `magnitude`, `equilibrium`, `propagation`; 5 distinct cross-domain propagation edges |
| `gen-v1-pt` | a two-axis pan-tilt camera head | yes | mechanical, electrical, control, firmware | 20 + 20 | as above |
| `gen-v1-he` | a heated, temperature-controlled enclosure | **no, deliberately** | mechanical (with the heat path), electrical, control, firmware | 20 + 20 | as above |
| `gen-v1-wi` | a battery winch | yes | mechanical, electrical | 20 + 20 | as above |
| `gen-v1-ls` | a single-axis motorised linear stage | yes | mechanical, electrical, control, firmware | 20 + 20 | as above |

- **The table is in the order of authoring** (§2.6). **100 + 100 if all five run**; in-class, up
  to 60 + 60. The classes are R-PG-01's and R-PG-02's four. There is no domain-standard class.
- **One author pair per system,** one batch of 20, each pair writing its own base (Appendix A).
- **`rb` is mandatory and is never cut by the clock** (§2.6). The robot anchor at `G` (§3.3) needs
  no model and is never cut either.
- **Why 20 per system, fixed.** The one authoring window holds about 22 usable hours, enough for
  three or four pairs of 20 (§2.6, §10).
- **What 20 resolves** (Wilson 95 %):

  | Figure | n | Example | Interval |
  |---|--:|---|---|
  | Twin failures, one system | 20 | 0 | [0, 0.161]: **0 of 20 bounds the rate at 16 %** |
  | Twin failures, one system | 20 | 2 | [0.028, 0.301] |
  | Twin failures, pooled in-class, three systems | 60 | 0 | [0, 0.060], **assuming independent twins**, which they are not (§9, threat 2) |
  | Any rate near one half, one system | 20 | 10 | [0.299, 0.701]: ±20 points, the widest |
  | Non-propagation right reason, pooled in-class | 45 | 16 | [0.232, 0.502] |
  | One class, pooled in-class | 15 | 10 | [0.417, 0.848] |
  | One class, `rb` | 5 | 2 | [0.118, 0.769] |

- **The smallest difference that labels "higher" or "lower"** (Newcombe's hybrid score interval at
  95 %, the labels of §6.2, computed by the same function the tally uses):

  | Comparison | Reference | First count that labels | Difference |
  |---|---|---|--:|
  | Twin failures, pooled in-class (60) against `rb` (20) | `rb` 0 / 2 / 5 / 10 of 20 | "higher" at 11 / 20 / 31 / 45 of 60 | 18 / 23 / 27 / 25 points |
  | The same with two in-class systems (40) | `rb` 0 / 2 / 5 of 20 | "higher" at 8 / 14 / 21 of 40 | 20 / 25 / 28 points |
  | `he` (20) against `rb` (20) | `rb` 0 / 2 / 5 of 20 | "higher" at 5 / 8 / 12 of 20 | 25 / 30 / 35 points |
  | Non-propagation, pooled in-class (45) against the anchor (60), near 16 of 60 | 16 of 60 | "lower" at 4 of 45; "higher" at 21 of 45 | −18 / +20 points |
  | The same against `rb` (15), near 4 of 15 | 4 of 15 | "lower" at 3 of 45; "higher" at 26 of 45 | −20 / +31 points |
  | One class, pooled in-class (15) against the anchor (20) | 5 / 10 of 20 | "lower" at 0 / 2 of 15 | −25 / −37 points |
  | One class, one system (5) against the anchor (20) | 10 of 20 | "lower" at 0 of 5; "higher" at 5 of 5 | ±50 points |

### 2.2 The five systems, fixed now

Each is given to its author pair in these words (Appendix A, the system slot). The parts sheet
(§2.4) supplies every number; the description fixes only what the system is.

**Every number needs a published row.** The corpus format allows three sources only: a sheet
row's URL, arithmetic over sheet rows, or a design choice. The design choices are a closed list
(`sample_rate`, `loop_gain`).
- So a size, a load, a lever arm, a drum radius, a wall thickness or a setpoint that no published
  row gives cannot be written, and a base without them would have no statics and no heat transfer
  to check.
- The robot sets avoided this because the kit's maker publishes the whole build.
- So each new system is built from **parts with published dimension drawings and masses**. Its
  **givens** (payload, load, travel, setpoint, ambient) are adopted from **one published reference
  product of the same kind** (owner-approved 5.12.2026), each as a sheet row with its URL (§2.4).
  "A stated load" and "a set
  temperature" below mean that product's published figures.

The systems:
- **Robot control (`rb`).** R-PG-03's brief text unchanged: "a stand-in design of the
  self-balancing robot on the parts sheet (the Pololu Balboa 32U4 kit as the sheet lists it)".
- **Pan-tilt head (`pt`).** "A two-axis pan-tilt head that points a small camera. A pan base turns
  about a vertical axis and carries a tilt yoke, which turns the camera about a horizontal axis.
  Each axis is driven by a brushed DC gearmotor with a quadrature encoder. The two motors are
  driven by the two on-board motor drivers of one microcontroller board, powered from a pack of
  rechargeable AA cells. The board runs a position loop for each axis."
  - Parts: the Pololu Balboa 32U4 control board, a gearmotor it is sold with, AA
    nickel-metal-hydride cells, a small camera module, and the stock the yoke and base are made
    from.
- **Heated enclosure (`he`), the deliberate outsider.** "A small insulated enclosure held at a set
  temperature above room temperature. A resistive heater element inside it is switched by a MOSFET
  from a 12 V or 24 V supply. A thermistor measures the air temperature; a microcontroller board
  reads it and runs an on/off or proportional-integral loop. The walls are insulating board on a
  light frame standing on four feet. There is no fan and no other motor."
  - Its main physics is heat transfer: heat lost through the walls, the enclosure's thermal
    capacitance, the warm-up time, the element's surface temperature. Its node bullet asks for
    that heat path (Appendix A).
  - Parts: a heater element, a MOSFET, a supply, a thermistor, a microcontroller board, the
    insulating board, the frame's stock.
- **Winch (`wi`).** "A battery-powered winch that lifts a stated load. A 12 V brushed DC gearmotor
  turns a drum, on which a synthetic rope winds. A motor driver switches the motor from a
  rechargeable battery pack, behind a fuse. A frame carries the motor, the drum's bearings and the
  battery, and is bolted to a fixed mount. There is no control loop and no firmware: the motor is
  switched by hand."
  - Parts: a 12 V gearmotor, a driver, a battery pack, a fuse, a rope with a published breaking
    strength, bearings, and the frame's stock.
- **Linear stage (`ls`).** "A single-axis motorised linear stage. A carriage runs on a miniature
  linear guide and is moved by a lead screw and nut, turned by a 12 V brushed DC gearmotor with an
  encoder through a coupling. A motor driver switches the motor from a 12 V mains adapter. A
  microcontroller board reads the encoder and runs a position loop. The frame carries the guide,
  the screw's bearings and the motor."
  - Parts: from makers other than the robot's where a datasheet exists, at least two of each part
    role (§2.4): lead screw and nut, linear guide, gearmotor with encoder, driver, adapter,
    microcontroller board, coupling.

**Why these.**
- The three in-class systems differ from the robot in mechanism (two rotary axes carrying a
  payload; a drum and rope; a screw drive) and in role mix (the winch has no control or firmware).
- The outsider's central physics, heat transfer through walls, has no name in the gate's catalogue
  beyond a thermal resistance, a heat budget and temperatures.
- **The outsider is mostly inside**, which is disclosed. Its supply, MOSFET, board, loop,
  `sample_rate`, `loop_gain`, `heat_dissipation`, `thermal_resistance`, `max_temperature` and
  `ambient_temperature` are catalogued. So its likely out-of-class outcome is failing records on
  twins under an electronics convention (§9, the known limits), not only more `unchecked`. G2
  tests exactly that.
- **The pan-tilt head shares the robot's board, motors and cells,** so it is the in-class system
  nearest the robot.

**Fixed when sheet drafting starts.** These parts are given to the sheet-drafting sessions on
5.12.2026, with one sha256 over them all, published:
- §2.1's shape;
- §2.6 rule 1's order;
- the paragraphs above;
- §2.4's minimums and givens table.

The freeze may not change them; if it must, the affected sheet is drafted again.

### 2.3 Who authors, what they see, and how they run

**Ten new sessions, one pair per system,** each on `claude-opus-5-5` (the author model of R-PG-01,
R-PG-02 and R-PG-03), each starting with no history.

| Session | Writes | Messages it gets, each a fixed file (Appendix B) |
|---|---|---|
| W-rb, W-pt, W-he, W-wi, W-ls (writers) | turn 1: `base.json` only; turn 2: `clean/a01` to `a20` | the launch message; after the base passes, the continuation; after a check, the facts template with bare facts; after a cut, the resume message |
| E-rb, E-pt, E-he, E-wi, E-ls (error sessions) | `injections/a01` to `a20` | the launch message; after a cut, the resume message |

**The writer works in two turns, so the base is gated before any revision exists** (R4):
1. Turn 1 writes `base.json` and stops. The checks of §2.5's first row run on it. A return goes
   back as bare facts in the template, and the writer answers it.
2. After the base passes, the fixed continuation asks for the twenty revisions and forbids any
   change to `base.json`. The checks of the second row run, without the gate.

**Order:** within a pair, the writer's base and revisions pass §2.5's checks before the error
session starts. Pairs run one at a time in §2.6's order. Every corpus is assembled from the
recorded passed copies, never from a later session's directory.

**What each session sees:** only its inputs, each listed with its sha256:
- R-PG-02's frozen common files, byte for byte: `architecture.md`, `format.md`,
  `vocabulary.md`, `risk_row_1.md`. **`vocabulary.md` is the same file for all five systems,** the
  one every earlier set's authors had. Three gate relations were proposed from it (R7 item 3);
- R-PG-03's `rules.md` (eight rules; sha256
  `e89bdfbfeb1c9b0cd70bfea44de4c68c05d3ba5310937139f49524aec114af11`), byte for byte;
- the briefs `brief_A.md` and `brief_B.md`: R-PG-03's, with Appendix A's substitutions and nothing
  else, published as a word diff;
- the system's parts table (§2.4);
- for an error session, its pair's passed `base.json` and `clean/a01` to `a20`.

**What no session sees:** the gate's code; any gate output beyond the bare facts on its own base
(§2.5); any other system's files; any earlier set, review, tally or result.

**The procedure is R-PG-02's**, the one that has authored a measured set:
- a runner follows a fixed command sheet, published with its sha256;
- each session runs the pinned binary (§3.4) with R-PG-02's guard (`guard.py`, sha256
  `5f3616f8cdb16577c8b9b4d498538db39bd4b48bab3ec45f2b4fea283e2067cf`, byte for byte), a
  PreToolUse hook that allows only Read, Write and Edit inside the session's own directory. Each
  session has its own settings and an empty server list: no shell, web, settings or servers;
- the checks between turns and between sessions are scripts that print bare facts and counts;
- every message is a fixed file, or a check script's printed facts inside the fixed template;
- each session is audited from its stream after every turn (§2.5's audit definition);
- **the runner** reads counts, exit codes, audit summaries and the facts it forwards, nothing
  else. It applies §2.6 by calling the clock script, which needs only the clock, `E1`, rule 9's
  void moment and `W2`'s close, the host check (§2.6 rule 2), "Proof filled", each sheet's
  decision, the reading of the counted round's close (rule 7) and each pair's state;
- **there is no authoring state machine.** The sandbox proof is the two-session proof R-PG-02
  published, on the scripted endpoint with a dummy credential:
  - a guarded session tries every way out (a file outside by absolute path, through `..`, through
    a symlink, through `~`; a write and an edit outside; the shell; the web) and one read inside;
  - an unguarded control shows the same reads reaching the file;
  - it runs on the authoring host with the pinned binary.

**The authoring host** is a macOS laptop, not the Linux machine R-PG-02 used (R7 item 6).
- Every script the procedure runs is portable: no `setsid`, no Linux-only watcher.
- The command sheet keeps the laptop awake for each window (`caffeinate` or its equivalent). A
  stall of the machine is logged as an infrastructure cut (§2.5).
- A usage-limit stop ends the session. The runner sees the exit and resumes after the limit resets
  (§2.5).

### 2.4 The parts sheets

**`rb`: R-PG-03's sheet, byte for byte in input and call.**
- The table is R-PG-02's `parts_sheet.md` (sha256 `29f9568ce8465112ef0b0b164f05f3ba76f9702e3ccbc7a1dea96fbc3d057b3f`) with R-PG-03's **one word**
  changed: R6.05's note "answered" becomes "responded". "Answer" is a telltale word that the
  converter refuses. R-PG-01b and R-PG-03 make the same edit. The edited table's sha256 is
  `0573ef044ebdcee9ff184eec2789e1a10b31fef6f32947735f9005ea8b0daedc`.
- Its `sources.json` is written by R-PG-03's call, word for word:

  ```
  uv run python scripts/parts_sheet_sources.py <the edited table, sha256 0573ef044ebdcee9ff184eec2789e1a10b31fef6f32947735f9005ea8b0daedc> <sources.json> \
      --keep-values-from <R-PG-02's sources.json, sha256 bc1e5ec15c6f1df823f5a39207b0656b6a2b388eca4d3414db007b4d7999ca91> \
      --prose drop \
      --drop-prose-line-sha256 4c7844dc7a445b5e8628c27a5ae14b526275b2d45270d0e4ff571fb4e1dd7a8c
  ```

- **Why `--keep-values-from`.** From the table alone only 63 rows give a citable number. Keeping
  R-PG-02's values keeps the same 101 citable rows that the robot sets' authors were held to, so
  `rb`'s authoring constraint is the anchors'.
- That call's output was proven byte for byte (`2efbb6a8ab889ceac54d8ebdba15c8530274d8524c9eaf6181d22abf5ccbef90`, 40,095 bytes). At `G` the edited table
  is made again by R-PG-03's own `sheet_check.py` (its `table` step: R-PG-02's table held to
  `29f9568ce8465112ef0b0b164f05f3ba76f9702e3ccbc7a1dea96fbc3d057b3f`, the one word changed by script, the result held to `0573ef044ebdcee9ff184eec2789e1a10b31fef6f32947735f9005ea8b0daedc`, and a word-level
  diff of exactly one change). The call is then run on it, and a different output refuses. Every
  digest above is pinned, in full. At the freeze, by script at `G` (`freeze/freeze_fills.py`): the
  `table` step made the edited table at `0573ef044ebdcee9ff184eec2789e1a10b31fef6f32947735f9005ea8b0daedc`
  (30,999 bytes; word-level changes [{"kind": "replace", "removed": 1, "added": 1}]); the fixed call on it, with
  R-PG-02's `sources.json` at `bc1e5ec15c6f1df823f5a39207b0656b6a2b388eca4d3414db007b4d7999ca91`, wrote
  `2efbb6a8ab889ceac54d8ebdba15c8530274d8524c9eaf6181d22abf5ccbef90`, 40,095 bytes.
- The one-word edit is disclosed (R7 item 11).

**The four new sheets.**
- **Timing:**
  - drafted from 5.12.2026, before the freeze, from §2.2's fixed text;
  - **what reached the person who sets values here before the freeze:** the drafters' and
    re-checkers' counts and, beyond counts, why a sheet was sent back, the kinds of source used,
    and which reference product was chosen for each system. No row value and no sheet text did
    (R7 item 9). The readings below ("How the minimums and sources are read") were ruled with that
    knowledge;
  - after the freeze, the owner says **yes or no** to each sheet, with no edit;
  - **the deadline for every sheet is the sheets' deadline** (§2.6 rule 4): the moment the first
    allowed launch can otherwise be reached. A sheet whose checks have not all passed by then, or
    that has no yes or no from the owner then, is "not filled", and its drafting stops;
  - **every new system's "Sheets filled" or "not filled" is decided before the first allowed
    launch** (§2.6 rule 4). A system whose sheet is not filled then is not run, and the order
    skips it.
- **Form:** R-PG-02's `parts_sheet.md` form:
  - a first line labelling the design a stand-in;
  - conventions;
  - one table per part, each row `R<section>.<row>`: the quantity in the source's words, the
    value and unit verbatim (but for the forms listed below), the URL, the retrieval date, a
    note.

  A number no source states is not on the sheet.
- **Who writes it:**
  - a drafting session with web access, from the sources listed below. It reads none of the
    gate's code, catalogue, bounds or law tables, no `vocabulary.md`, and no set or result of any
    experiment;
  - a second, independent session fetches every row's URL again and records each row as
    confirmed, different or unreachable. A different row is corrected from its source or dropped.
    An unreachable row is dropped.
  - **The re-check's counts are published with the sha256 of the sheet they checked.** An edit
    after the re-check that only drops rows, or corrects a note from the same source, needs no
    second re-check: it is listed beside the counts (rows dropped, notes changed). Any other edit
    is re-checked.
- **The pan-tilt sheet** may copy rows of R-PG-02's sheet, verbatim with their URLs, except in
  two ways:
  - **The retrieval date.** The converter allows one retrieval date per sheet. So each copied
    row's source is fetched again, the value is confirmed as still stated there, and the row
    carries the sheet's one retrieval date, never R-PG-02's.
  - **A refused word.** A copied note that holds a word the converter refuses is reworded for
    that word only. That row counts as new, not as copied.

  The count of copied rows is published, and so are the rows reworded.
- **A row with a number** is, for every sheet, a row to which the converter at `G` gives a
  `value` and a `unit`, counted by `sheet_check.py`.
- **Minimums:**
  - at least **60 rows with a number**;
  - at least **five swappable part roles with at least two alternatives each** (same maker's
    family where possible).

  The re-checker prints the alternatives per role, and sheet size is reported beside every figure.
  The winch has no design choice, so its revisions are part swaps only.
- **The givens, required per system.** Each sheet has a section "Design givens" from one published
  reference product of the same kind. Its parts carry published dimension drawings and masses. At
  least these, as rows with a number:

  | System | Givens the sheet must hold |
  |---|---|
  | `pt` | the camera's mass; the yoke's and the pan base's masses, and the dimensions that place the camera and the tilt motor relative to each axis; the reference head's payload or slew rate |
  | `he` | the box's inside dimensions and wall thickness; the insulating board's thermal conductivity and thickness; the heater's power at its voltage, and its size; the reference product's setpoint or maximum temperature, and its rated ambient |
  | `wi` | the drum's or spool's diameter; the rope's breaking strength or working load; the frame stock's mass per length; the reference winch's rated pull or lift |
  | `ls` | the screw's lead and length; the guide's carriage mass and load ratings; the reference stage's payload and travel |

  The re-checker prints each given as found (with its row) or missing. A missing given sends the
  sheet back to its drafter, until the deadline above.
- **How the minimums and sources are read** (ruled 5.12.2026, after drafting began and after the
  sheets' counts were seen; disclosed in R7 item 9 and §12):
  - **Alternatives.** A role's alternatives are the parts it can be swapped between, the first
    part included. "Two alternatives" means two parts.
  - **Sources.** A source is one of:
    - a maker's datasheet, product page or published catalogue, a maker's machine-readable
      catalogue feed included;
    - a copy of a maker's own document hosted by a third party, when the re-check confirms that
      the document is the maker's (for any row);
    - a distributor's product page, **for a reference product's givens rows only**.

    A row from a distributor's page, a third-party copy or a catalogue feed says so in its note.
    Each sheet's count of such rows, by kind, is published.
  - **Unit forms.** A value and unit stand as printed, except:
    - a figure printed fused to its unit is split from it;
    - a unit's trailing stop is dropped;
    - two figures printed in one cell are split;
    - a unit may be written in an ASCII spelling of the same unit.

    Each such row quotes the printed text in its note, and the count is published.
- **Its `sources.json`:** the converter at `G` with `--label gen-v1-<sys>` (`gen-v1-pt`,
  `gen-v1-he`, `gen-v1-wi`, `gen-v1-ls`; the converter refuses a sheet without a label) and
  `--prose drop`. Where a prose line names a row in passing, that line's sha256 is named. No
  `--keep-values-from` (no earlier values exist). A
  form the converter refuses is fixed in the table, never in the converter.

**The rule rows, by one mechanical rule for all five sheets:**
- **rule 2's rows:** every row whose quantity text, value cell or note holds "absolute maximum" or
  "abs max" (case-folded);
- **rule 5's rows:** every row whose quantity text, value cell or note holds "typical", "typ." or
  "efficiency" (case-folded). **"nominal" is not a trigger.** The catalogue's `rated_voltage` is a
  motor's nominal voltage;
- **exempt from rule 5's refusal:** the name `rated_voltage`, and names ending in `efficiency`. The
  exemption matters only for a name that also matches a limit pattern, so a converter's stated
  efficiency may be cited. A speed or torque "at maximum efficiency" written under a limit name is
  still refused;
- **on `rb`'s sheet, counts only:** the rule's rows against R-PG-03's hand-picked 4 and 18. The rows
  that differ are published by id;
- every list is printed and published at "Sheets filled". No row is added or removed by hand.

**"Sheets filled"** records, per sheet:
- the table's and `sources.json`'s sha256;
- the counts: rows, rows with a number, notes, prose lines dropped, copied rows, reworded rows,
  roles with two or more alternatives (the first part counted);
- the counts of rows on a distributor's page, a third-party copy or a catalogue feed, and of rows
  in a changed unit form (each with the printed text in its note);
- the rule rows;
- the givens found;
- the re-check's three counts, the sha256 of the sheet they were taken on, and the edits made
  after it;
- 0 telltale words;
- the owner's yes.

### 2.5 The checks, the routes and the caps

**The gate sees the base designs, and nothing else, before the registered pass.**

| Checked | When | By | What goes back |
|---|---|---|---|
| the base | after the writer's turn 1, and after each base fact round | **the turn-1 guard:** no `clean/*.json` exists in the directory; the loader; the source check (`physgate inject-sources`, `mismatch` 0); the rule checks (rules 2, 3 and 5, with §2.4's rows); the telltale scan; **the gate on the base alone** (`check_base` at `G`, no failing record) | bare facts in the template: the check, the node, the quantity, the message |
| the clean revisions | after the writer's turn 2 | the loader; completeness; the source check; the rule checks; the blindness check on a packet for every twin. **Not the gate.** | bare facts in the template |
| the injections | after the error session ends | the loader; completeness (`require_complete` with 5 per class, 5 distinct cross-domain edges); the blindness check | nothing: the error session never sees a check |

- **Why the base is gated and the revisions are not.**
  - A base the gate refuses would fail all twenty twins for one reason, so the base passes the gate
    first.
  - The revisions do not: **the twins' acceptance is a result here, not a construction.** This
    departs on purpose from R-PG-01, R-PG-02 and R-PG-03.
  - `rb` carries the same departure.
- **What the base's facts teach the writer,** stated now: where the gate refused its base. The
  writer may write its revisions to the same convention. That lowers twin failures by learning,
  never by construction. The base returns, rounds and checks are published per system.
- **A base return can rename what coverage counts,** so coverage is read on the writer's **first**
  `base.json` (§4.4).
- **The turn-1 guard.** A writer's directory that holds any `clean/*.json` after turn 1, or after a
  base fact round, is an **audit failure** of that turn (below). The runner never deletes the
  files. Each case is counted (§6.4 item 10).

**What an audit failure is** (R-PG-03's definition): in a turn,
- a tool other than Read, Write and Edit used;
- a read or write outside the session's directory that succeeded;
- a model other than the pinned one;
- a secret in the stream;
- a message from anyone but the runner's fixed files;
- or, at the turn's end, a passed copy (`base.json` or a `clean/*.json`) changed or gone.

A change to `done.md` or another file of the session's own is never one. A guard refusal is
recorded, not a failure. A mention of a gate or an answer is recorded and published.

**Routes** (R-PG-03's, adapted to two turns and one batch):

| Failure | Route |
|---|---|
| The base or the revisions fail a check | Bare facts in the template to the writer. A turn's output gets its first check and **at most 4 fact rounds**. |
| The base or the revisions still fail after the 4th fact round; or the writer's audit fails in any turn (the turn-1 guard included) | **The pair restarts from scratch,** with new sessions and directories and the same inputs and messages. At most **2 restarts per pair**. |
| An injection batch fails a check; or the error session's audit fails | **That error session is replaced,** with the passed copies and the same messages. At most **2 replacements per pair attempt**. |
| A usage-limit cut | Resumed with the resume message after the limit resets. **Once per turn:** if the resumed turn is cut by a usage limit again, or the session has used its **2 usage-limit resumes**, it is an audit failure of that turn. |
| An infrastructure cut (an API, connection or binary error, a turn past its wall-clock bound, or a stall of the machine) | Resumed on the retry ladder: after 60, 900 and 2,700 s. Then once more, after the owner confirms that the service is back. Then the pair stops as at a cap. It spends no cap, and is never an audit failure. A window's end (§2.6) still stops it. |
| `rb` stopped at `W1`'s end (§2.6 rule 6) | The running turn is stopped by the runner, and resumed once with the resume message when `W2` opens. It spends no cap and is not an audit failure. If the binary cannot resume it, the pair restarts from scratch without spending a restart. |
| Any other pair stopped at a window's end | It is cut, and reads **not measured** (§2.6 rule 5). It is never resumed. |

- A cap reached ends that system's authoring: its twins and catches read **not measured**, never
  replaced.
- **Its base returns are still counted (§4.3).** A cap on `rb` leaves no passed `rb` set (§2.6 rule
  8).
- **"Set filled"** commits each manifest digest after its corpus passes. From then on no item is
  replaced, re-injected or dropped (R5).

### 2.6 The calendar and the cut rules (fixed now; applied from the clock and recorded events alone)

No one chooses a cut: the clock and recorded events decide. The clock script holds these rules
and its fixed times: `E1`, the void moment of rule 9, and `W2`'s close. It
reads only recorded events: the host check (rule 2), "Proof filled" and each sheet's decision
(rule 4), the committed reading of the counted round's close (rule 7), and each pair's state. The
runner calls it.
- **No time here is a start time.** Each step starts as soon as the events it waits for are
  recorded. The fixed times are deadlines only.
- **Time** in rules 5 and 9 is wall-clock time to the window's end, read by the clock script at
  the moment of the decision.

1. **Order:** **`rb`, `pt`, `he`, `wi`, `ls`**; one session at a time. A pair starts only after
   the one before it ends (passed, capped or cut), or is skipped (rule 4).
   - Why this order: `rb` first, because nothing is claimed without it. Then the in-class system
     nearest the robot, then the outsider, so that three pairs answer G1, G2 and H1's comparison
     against the control.
   - The second in-class system (`wi`) comes fourth, and `ls` last. Expected capacity: three or
     four pairs (§10).
2. **Nothing else runs inside a window, and there are no pauses.**
   - From the first allowed launch until the window ends, this experiment holds the run account
     (by the orchestrator's sequencing) and the authoring host's real-model capacity (checked by
     the host check), pair after pair. It never yields.
   - **Every other registered job** runs before `W1` begins or after it ends:
     - the authoring of the evaluation's new task version;
     - the registered planning-only runs;
     - R-EV-01's practice-store run and its isolation probe;
     - the full run of the pan-tilt head;
     - the counted rounds of R-ROLE-01 and R-ABL-01.

     That sequencing is outside this experiment. Nothing here waits on another job's state, except
     through the host check.
   - **The host check** is a script that lists the authoring host's processes. It is clear when it
     finds no process of:
     - the evaluation's task-authoring round's own script;
     - the planning-only runs' launch script;
     - the pan-tilt head's full-run launch command;
     - R-EV-01's launch script;
     - R-ROLE-01's and R-ABL-01's launch scripts.

     Each is matched by its own launcher's full path, never by a bare subcommand, so a builder's
     test or another job's subcommand does not match. The patterns are listed in `commands.md`,
     whose sha256 "Proof filled" records. The check prints only "clear", or the patterns found,
     with the time.
   - **The host check sees the authoring host only.** A job on the run account on another machine
     is kept out of `W1` by the orchestrator's sequencing alone (R7 item 12).
   - **`clock.py` runs the host check before every launch and resume.** If it is not clear, nothing
     is launched or resumed until it is. Each wait is recorded with its time, and the time counts
     against the window.
   - **While a turn runs,** `clock.py` is called every minute (`commands.md`). A host check that is
     not clear then is recorded with its time and the patterns found. The turn is not stopped: the
     other job broke the sequencing, and its own rules decide what it does.
   - A usage-limit wait or an infrastructure cut inside a pair holds the run account too (R7 item
     12).
3. **Window 1 (`W1`):** from the first allowed launch to the earlier of two moments:
   - the end of the order (every pair ended, skipped, or not run under rule 5);
   - **`E1` = 9.12.2026 17:00 UTC**.

   The runner records `W1`'s end with its time. This experiment never holds the run account idle
   until `E1`.
   - **`E1` is a deadline, not a planned end.** It is the latest end that leaves the jobs after this
     one their time.
     - The pan-tilt head's full run takes 6 to 9 hours a launch. The counted rounds of R-ROLE-01 and
       R-ABL-01 follow it.
     - Those rounds' deadline is 14.12.2026 23:00 UTC (24:00 Oslo time). The estimate of their
       hours assumed a first counted trial on 10.12.2026, and at its middle figure that leaves
       them about a day to spare.
     - An end at 9.12 17:00 UTC puts the end of the pan-tilt launch near 10.12 02:00 UTC, which
       keeps that sizing. Every later hour comes out of the counted rounds, hour for hour, and
       their time rule then shrinks their design by wall clock.
     - An earlier `E1` would give those rounds nothing unless they could start before about
       10.12. That needs their freeze and the pan-tilt launch first. It would also cut this
       experiment's later pairs.
     - A fixed hour cannot be moved by anyone who sees a pair's state.
     - The authoring starts as soon as it can (rule 4), so `E1` is expected to bind only if it
       starts late or runs slow (§10).
4. **The first allowed launch** is the latest of three events:
   - "Proof filled";
   - every new system's "Sheets filled" or "not filled";
   - the host check clear (rule 2).

   **The sheets' deadline** is the moment "Proof filled" holds and the host check is clear.
   - The owner decides each new sheet before that moment. A sheet with no decision then (its
     checks not all passed, or no yes or no from the owner) is "not filled" at that moment.
   - **The planning-only runs do not gate this launch.** If they have not run by then, they run
     after `W1`.
   - Each later pair also needs its own "Sheets filled". A system "not filled" is skipped, and the
     order goes on.
5. **Latest launch:** a pair other than `rb` is launched only if at least **5 hours** remain
   before its window's end (`E1`, or `W2`'s close). The clock script reads them at the moment of
   launch. This is JUDGEMENT, from the estimate of 3 to 5 hours per pair (§10); `rb`'s measured
   time is printed beside it.
   - A usage-limit wait or an infrastructure cut inside the pair is not foreseen, and still counts
     against its window.
   - A pair not launched by then is not run, and neither is any pair after it in the order. Its
     figures read "not measured", and the order has ended (rule 3).
   - A launched pair other than `rb` that the window's end cuts before its set passes also reads
     "not measured", and is not resumed in another window (§2.5). Its base returns are still
     counted.
6. **`rb` is never cut by the clock.** The latest-launch rule does not apply to it.
   - **If `rb` is running at `E1`,** its turn is stopped and resumed in `W2` (§2.5's route for
     `rb`). The pairs after it follow in `W2` under rules 1 to 5.
7. **Window 2 (`W2`):** used only if `rb`'s set has not passed by `E1`, or `W1` is void.
   - **It opens the moment R-ROLE-01's and R-ABL-01's counted round has closed.** It has no start
     time.
   - **How the close is read.** The round has closed only when one of these holds:
     - the visible cell's `report.md` exists, written when the visible block ends (R-ABL-01's arm
       runs inside that block);
     - or the committed second application of R-ROLE-01's time rule gives the plan `nothing`, and
       the held-out cell's `report.md` exists.

     Nothing else closes it: not a launcher's exit, not a refusal, and not a log line. If neither
     holds by 14.12.2026 18:00 UTC, `W2` never opens (rule 8).
   - **Who reads it, and when.** `round_closed.py` is a step of the counted round's own command
     sheet, run in the account that holds the round.
     - It runs after each stage of the round, then every hour after the visible stage, until it
       reports found or 14.12.2026 18:00 UTC passes.
     - It reads existence and modification time only, never content. It prints one line: found or
       not, which file, and its time.
     - Each line is committed to this experiment's authoring record.
     - `W2`'s usable hours count from the commit of the first line that reports found. The delay
       from the file's time to that commit is published.
   - It **closes at 14.12.2026 18:00 UTC** whatever happens.
   - If that round has not closed by then, `W2` never opens.
   - In `W2` this experiment goes before any relaunch of the pan-tilt head's run. Rules 1 to 5 and
     the host check apply in full.
8. **No `rb`:** if `rb`'s set has not passed when `W2` closes, or `W2` never opens when it is
   needed, or `rb` reaches a cap, the experiment is reported **"registered, not run"**. Its reason
   is stated. No criterion is scored, no figure is claimed, and the authoring record (every
   system's base returns included) is published as a record only. **The published robot sets never
   stand in for `rb`.**
9. **`W1` void:** `W1` is void if the first allowed launch leaves fewer than **15 hours** before
   `E1`, or if it has not come by **9.12.2026 02:00 UTC** (`E1` less 15 hours). The void is
   decided at the first of those two moments, and the runner records it with its time. The whole
   authoring then runs in `W2` under rules 1 to 8.
   - The 15 hours are **JUDGEMENT**, derived from rule 5: 5 for `rb`, 5 for `pt`, and 5 left at
     `he`'s launch, so the three pairs that answer the question fit.
   - The void moment, 9.12.2026 02:00 UTC, is **JUDGEMENT** too. The reason: it is the last moment
     at which a first launch could still leave those 15 hours. Deciding the void then, and not at
     `E1`, frees the run account up to 15 hours sooner for the jobs after this one.
10. **Otherwise R-PG-05 reports what it has:** every system with a passed set is measured, and §6.3
   says which criteria that decides.
11. **The result date is a deadline.** `RESULT.md` is written as soon as the pass and the tally
    have run, and at the latest:
    - **10.12.2026** if `rb` and the pairs that ran end inside `W1`. The anchor, the pass, the tally
      and the result need no model account;
    - **15.12.2026** if `W2` is used, whatever it gives, "registered, not run" included.

    A missed date is recorded in `RESULT.md`. It changes no figure.

## 3. What is under test

### 3.1 The gate at `G`

Every item below was read by script at `G` in the freeze commit (`freeze/freeze_fills.py`;
the values follow the list). The anchor and the pass refuse any other value.
- `src/physgate/gate/` git tree;
- the bounds tables `knowledge/electrical/bounds.toml`, `knowledge/firmware/bounds.toml` and
  `knowledge/cross/bounds.toml`: each git blob and sha256;
- the law table `knowledge/laws/laws.toml` and the promotion record `knowledge/promotions.jsonl`:
  git blobs and sha256. The count of laws and their states (at the draft: nine, all `warn`);
- the unit-spelling module `src/physgate/unit_spelling.py`: git blob;
- the quantity catalogue's digest; `len(QUANTITIES)`; the counts of its suffixes and qualifiers;
- the instrument's corpus loader, materialiser and gate entry points
  (`src/physgate/evaluation/inject/`): tree;
- the converter `scripts/parts_sheet_sources.py`: git blob.

**At `G`:**

| Item | Value |
|---|---|
| `G`, the commit | `4b535c788a3e9688a80d244b5aaa8b6057d2cb01` |
| `src/physgate/gate/` tree | `5e4060c27089cb1f62f26e4ef61f5cbc105a3e64` |
| `knowledge/electrical/bounds.toml` blob; sha256 | `62cc7cc9256a3c520e765d4e4aabf558077419d7`; `d6711ef11c18903c1f63b8e6a7457eb85d6fa84e47a4553f2ac43028121a8e1d` |
| `knowledge/firmware/bounds.toml` blob; sha256 | `1a0c0a97b67b1a90d5903b014aac973b5957890b`; `0eca61d7f2c9c0e43cea7f6dcc614eedb8ca235b7f17f76b6d6164c76112880a` |
| `knowledge/cross/bounds.toml` blob; sha256 | `d7a913cd4ba025d0132b73493a2c118fb2124309`; `e3b40fdd4432d3a6bbc26b3106c79ed0e35aa33799acf18a29832a767ec02013` |
| `knowledge/laws/laws.toml` blob; sha256 | `c4a8b8150b3b04ee6e6752eb0f8e94bc25fdf77a`; `9445db1a4924d4e0a5015ea1fe0d5596310b631f17923afd9e7af53a18a80fae` |
| `knowledge/promotions.jsonl` blob; sha256 | `8314d0502f789438452113f218dee25597f9339c`; `d321a2e038357ac53cbe7f7e4f7513e9c6687e1ca2dca2ac5fb4bff21ad667a2` |
| Laws, and their states | 9: 9 `warn` |
| `src/physgate/unit_spelling.py` blob | `99b8af1c42a1c45f9c0f809256e7e215247091d9` |
| Catalogue digest, as the gate stamps it (`catalogue_digest` with the law table at `G`) | `5597b8e8e465189ce0650115b0b6b5213a741ca12315e9fa271aa3b2ae361d1a` |
| Catalogue digest alone (`catalogue_alone_digest`), beside | `a970f976dc5acd3cf42619fa3a6d0efc32eb4c5921fb5cdcdff6f8ed303293ec` |
| `len(QUANTITIES)`; suffixes; qualifiers | 63; 34; 13 |
| `src/physgate/evaluation/inject/` tree | `2083b4fcbce04e5d91e1160105130096e0a516e5` |
| `scripts/parts_sheet_sources.py` blob | `03904bd5f367e85b4ccc08f8f52c1ea77b21079c` |

**The gate's mode and scopes:** R-PG-02's.
- Observe mode, scopes subtask, module and system. Every item is one change set over its base
  (`_gate`, as R-PG-02's regate calls it).
- A law's failure, the thermal check's at module scope and the timing check's are stamped `warn`
  by the gate's own table. This experiment does not change that.

### 3.2 What changed in the gate since the anchors were measured

At the draft, against R-PG-02's run commit `0936f1f`, 22 files under the gate changed. Refilled by
`git diff --stat` at `G`, by script at the freeze: 22 files changed, 3442 insertions(+), 150 deletions(-) (the listing follows
the list below).
- **Changes that can move a catch or a twin failure:**
  - `catalogue.py` +647 lines (new entries, wider suffixes, qualifiers);
  - `relations.py` +165, `check_power.py` +57, `check_units.py` +78, `check_magnitude.py` +38,
    `check_propagation.py` +8, `units.py` +91;
  - `unit_spelling.py` +161;
  - the bounds tables: a new firmware table, cross +51, electrical +27.
- **Changes that cannot:** the law table (ARCH-084) and the timing check. Both are warn-only at
  `G`, and `warn` is never a catch or a twin failure.

`git diff --no-renames --stat 0936f1f7a36392cecc2091f28cd7b3dee524b02f 4b535c788a3e9688a80d244b5aaa8b6057d2cb01 -- src/physgate/gate src/physgate/unit_spelling.py 'knowledge/*/bounds.toml'`:

```
 knowledge/cross/bounds.toml            |   51 +-
 knowledge/electrical/bounds.toml       |   27 +
 knowledge/firmware/bounds.toml         |   38 ++
 src/physgate/gate/README.md            |   11 +-
 src/physgate/gate/bounds_table.py      |   30 +-
 src/physgate/gate/catalogue.py         |  647 +++++++++++++++++-
 src/physgate/gate/check_laws.py        |  328 +++++++++
 src/physgate/gate/check_magnitude.py   |   38 +-
 src/physgate/gate/check_power.py       |   57 +-
 src/physgate/gate/check_propagation.py |    8 +-
 src/physgate/gate/check_timing.py      |  430 ++++++++++++
 src/physgate/gate/check_units.py       |   78 ++-
 src/physgate/gate/context.py           |    6 +-
 src/physgate/gate/exceptions.py        |   18 +
 src/physgate/gate/laws.py              | 1081 ++++++++++++++++++++++++++++++
 src/physgate/gate/registry.py          |   20 +-
 src/physgate/gate/relations.py         |  165 ++++-
 src/physgate/gate/result.py            |   50 +-
 src/physgate/gate/runner.py            |  210 +++++-
 src/physgate/gate/tolerances.py        |   47 ++
 src/physgate/gate/units.py             |   91 ++-
 src/physgate/unit_spelling.py          |  161 ++++-
 22 files changed, 3442 insertions(+), 150 deletions(-)
```

### 3.3 The robot anchor at the same gate (mandatory, never cut)

**"Anchor filled", by the gate-only script at `G`, after "Scripts filled" and before the gate pass
of the new set, counts only. It names the sha256 of `gate_pass.py` and `tally5.py`.** It gates R-PG-01's corpus (`v1`) and R-PG-02's fresh corpus (`fresh-v1`) at `G`, ten per
class, and scores them with this experiment's definitions (§4), with R-PG-02's beside. Per corpus
it prints:
- twin failures;
- R_gate in total, per class and over the non-propagation items, and R_02;
- caught;
- the coverage tiers and K of each base (§4.4).

It prints nothing per item.
- **What it is:** the robot **with** the screen (its twins passed a gate before they counted), at
  this gate. `rb` is the robot **without** it.
- **What it serves:** §6.3's catch reading, and §6.4's robot reference.
- **Disclosed:** these sets are not tests of the gate. Its changes since were made by people who
  knew their published counts.

### 3.4 The authoring

- **Model:** `claude-opus-5-5`.
- **The binary, pinned now:** Claude Code **2.1.301**, macOS build, sha256
  `1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99`. It is the same version as
  R-PG-02's authoring. The session script admits this build for real sessions, and a test shows
  it.
- **Session bounds, R-PG-03's:**
  - **150 turns** per turn of work. A turn that reaches the cap mid-task ends there, and its checks
    run on what it wrote;
  - **6 hours** of wall clock per turn. Past it the binary is stopped, and the turn is an
    infrastructure cut (§2.5).
- **Sandbox:** R-PG-02's guard, the settings and the audits of §2.3.
- **"Proof filled" also proves the run account's credential**, as R-PG-03 recorded it:
  - the token is a shape-checked line in the runner's environment, never printed;
  - the first 8 hex digits of its sha256 are recorded;
  - so is the operating-system user the sessions run as (no name);
  - one session start, with that credential, reaches the binary's first stream line. The start is
    a one-word turn with no tool, counted and published.

  It runs before the first allowed launch, never beside another real-model run on the laptop, and
  only when the host check is clear (§2.6 rule 2).

**Seeds:** the gate pass's item ids, **101**; the bootstrap, **103** (10,000 draws). Fixed now.
Author sessions take no seed.

## 4. Definitions (the unit of counting)

**The unit is the item** (an injected artefact or a clean twin), never a gate record. An item
counts once, however many records it produces. **No model reads any record** in this experiment.

**The record key** (used by §4.1 and §9) is (check name, scope, node, the sorted names of the
record's quantities). For a `propagation` record it also holds the sorted entries of its details'
`unwritten`, so two edges at one node never share a key. Values are ignored, because an injected
item's values differ from its twin's by design. The key is tested.

### 4.1 Rejected for the right reason, over the injected items (R)

- **R_gate:** the injected item produces at least one **failing** record (`outcome` `fail`) that:
  - **intersects what the injection changes,** by R-PG-02 §4.1's mechanical rule. Its node or
    module is a changed node, or its details name one, or its message holds a changed node's id as
    a whole word. For a propagation item, both ends of the edge count; **and**
  - **has no key-equal failing record on the item's clean twin.**
- **R_02,** printed beside every R_gate figure by rule: the same without the twin condition
  (R-PG-02's definition). On a screened twin the two are equal.
- **Caught (R-PG-01's sense):** any failing record, printed beside.
- **`warn` is not a catch.** Warnings are reported as "warned", with "caught or warned" as a
  secondary figure. An `unchecked` record is never a catch.
- Whether the failing check is the item's expected check is reported beside.

### 4.2 Twin failures (TF) and acceptance (A), over the clean twins

- **TF:** the twin produces at least one failing record (`unchecked` and `warn` allowed), counted
  per system, of 20.
- **Why no model reads the failures.** Judges of this kind agreed with nearly every finding put to
  them (R-PG-03's frozen criteria say so). A judge shown the gate's exact arithmetic tends to
  confirm it even where the gate read a name under the wrong convention. A control set that would
  measure this is a new, untested instrument. Instead, `rb` and the known-limit matches give the
  comparison without a model in the scoring.
- **What TF is, stated now.** TF counts an author's slip and the gate's misreading alike. It is an
  **upper bound on the gate's false failures; the direction is unfavourable to the gate.** "False
  failure" and "real flaw" are never used of a twin in `RESULT.md` or in the thesis.
- **A_gate** = 1 − TF / 20, per system: the A in J (§6.2).
- **Beside TF, by rule:**
  - **TF without stated headroom:** R-PG-02's exclusion (`is_stated_headroom`, with the
    continuous-rating set built by R-PG-02's `_continuous_rows`);
  - **the known-limit match** (§9), by key;
  - **the vocabulary relations** (R7 item 3), apart;
  - `warn` records on twins, per check and per law, never in TF.

### 4.3 Base returns (BR)

- **The unit is a base design:** each attempt's first `base.json`, every restart's included. It
  counts once, whatever its rounds.
- **BR** = base designs the gate returned at least once, of base designs written, per system. It is
  printed with the rounds, the checks and the record keys. Returns from abandoned attempts are
  counted and listed.
- **BR is a primary figure with no criterion** (§6.1). It is described against `rb`'s, and never
  pooled into TF.

### 4.4 Coverage (descriptive only)

It is counted over (node, quantity) pairs, by the catalogue at `G`, on the base and the clean twins
only, never on the injected patches. Each pair falls in one tier:
- **named:** the name is a catalogue entry. Only these join a relation or a law;
- **read by suffix:** not an entry, but a suffix or qualifier gives it a kind (`kind_of` is not
  `None`). Its unit's dimension and sign are read; no relation forms from it and no range applies;
- **unknown:** no kind. Its unit is parsed and nothing else.

The measures:
- **K_share:** named pairs over all pairs. **K_kind:** named plus read by suffix, over all pairs.
- **K_eval:** pairs that enter at least one catalogue relation instance with nothing missing, by the
  gate's own `relations.instances` at `G`. That function forms neither the laws' instances nor the
  timing relations, so K_eval leaves both out, and says so.
- **Each is read on the writer's first `base.json`,** with the passed copy's beside. The same three
  are given over the nodes the twenty clean revisions change, with a bootstrap over revisions
  (seed 103).
- **The robot reference, three writers at one gate:** `rb`'s first base, and R-PG-01's and
  R-PG-02's fresh-set bases ("Anchor filled"). Their spread is the only writer spread known.
- The distinct unknown names per system, and the names the authors coined that a suffix reads.
- The unit check's own counts are printed (§6.4) and decide nothing. It counts every quantity as
  evaluated, and writes one `unchecked` record per node, so its ratio is not a share of quantities.

## 5. Rules of fair play

- **R1 First honest version.**
  - The gate is pinned at `G`, and the freeze commit fills every hash of §3.1. The anchor and the
    pass run from a checkout held to them; a mismatch refuses.
  - A defect in the gate-only scripts (never in the gate) found after a number is seen is a
    deviation only if a test that reads no figure shows it. **The corrected pass decides**, and the
    first is printed beside.
  - The corrected script's sha256 is published in a dated **"Scripts corrected"** fill, which
    cites that test. `gate_pass.py` admits only the digests of "Scripts filled" and of such a
    fill, and records which it ran under.
- **R2 Blindness.**
  - Authors never see the gate's code. They see its output only as bare facts on their own base.
    Error sessions see no check output.
  - The sheets' drafters and checkers read none of the gate's code, catalogue, bounds or laws.
  - Nobody looks at an item of the set before the pass. The runner and the checks print counts,
    digests and bare facts only.
  - **Until the last pair has ended,** the experimenter, who also schedules the other experiments,
    sees only each pair's state (waiting, running, passed, capped, cut, skipped) and its times.
    The counts of returns, rounds, restarts and records stay with the runner until then.
  - **There is no pause to place** (§2.6 rule 2). Once `W1` begins, nothing else runs until it
    ends. When it begins depends on "Proof filled", the sheet decisions and the host check; what
    remains is disclosed (R7 item 12).
- **R3 Nothing tuned on the set.** No gate, catalogue, bounds, law or promotion change made after
  `G` reaches the pass.
- **R4 The base precondition.** Each base passes the turn-1 guard, the loader, the source check,
  the rule checks and the gate (§2.5) before the continuation is sent. The twins have no gate
  precondition.
- **R5 No re-draw.** No item is replaced, re-injected or dropped after "Set filled". Denominators:
  20 per direction per system measured.
- **R6 Determinism.** A second gate pass into fresh directories gives byte-identical records for
  every item, every base and the anchor. A difference is a deviation for the gate's figures.
- **R7 Exposure, disclosed.** `RESULT.md` carries every item beside the headline.
  1. **The drafters read the gate's code and catalogue** (header). The system descriptions are in
     plain engineering words, and none names a catalogued quantity on purpose. The drafter knew
     which kinds the catalogue holds when choosing the heater as the outsider.
  2. **The rules are new to measured authors.** `rules.md` was drawn from reading reviews of robot
     designs (R-PG-03 §2.3) and reached no measured set's authors before this one.
     - Rules 2, 3, 6 and 8 remove kinds of twin flaw, and rule 6 forces propagation completeness.
     - Against every published robot anchor, that lowers TF and changes R. `rb` carries the same
       rules.
  3. **The vocabulary, carried from R-PG-02's R7 item 4, word for word:** "Three gate relations
     were proposed from the practice authors' vocabulary (a quantity name ending in `_mass` read as
     a mass; `torque_peak` against `reaction_moment` on one node; `supported_mass` against the
     masses carried), each written as a general rule with its own false-positive check on every
     clean design. The practice set is the development set, so learning the authors' frozen
     vocabulary is what it is for; the fresh set's authors use the same vocabulary, which may favour
     the gate on the fresh set."
     - All five systems get that same `vocabulary.md`, so it may favour the gate on R and on K in
       every system.
     - The catches and twin failures of those three relations are reported apart, by key:
       - `conservation` with a name ending in `_mass` other than `mass`;
       - `equilibrium` with `torque_peak` or `reaction_moment`;
       - `equilibrium` with `supported_mass`.
  4. **The writer sees the gate's facts on its own base** (§2.5).
  5. **The gate changed since the anchors** (§3.2), made by people who knew the robot sets'
     published counts. The anchor at `G` measures what that did.
  6. **The runtime:** a macOS laptop and its build of 2.1.301, not R-PG-02's Linux machine.
  7. **The briefs' framing:** brief A says the errors will be "run past reviewers". None run here.
     Every author, `rb`'s included, reads it.
  8. **The outsider's node bullet steers its writer toward the heat path on purpose** (Appendix A).
  9. **The sheets were drafted before the freeze** (§2.4).
     - Their counts reached the person who set values here. Beyond counts, so did why a sheet was
       sent back, the kinds of source used and which reference product was chosen. No row value
       and no sheet text did.
     - The reading of "alternatives" (the first part counted), the allowed kinds of source
       (distributor pages for the reference givens only, third-party copies of a maker's
       document, a maker's catalogue feed) and
       the unit forms (split, stop dropped, ASCII spelling) were ruled after drafting began, with
       the sheets' counts known (§2.4). Each is marked in its rows' notes and counted (§12).
     - The fixed text of §2.2 was hashed before drafting, and nothing hashed changed.
  10. **The robot coverage reference is partly in-sample.** The catalogue's widened suffixes were
      held to every value a real run wrote, and those were robot runs.
  11. **`rb`'s table differs from R-PG-02's by one word** in one note (§2.4), as in R-PG-01b and
      R-PG-03.
  12. **When `W1` begins depends on other jobs** (§2.6 rules 2 and 4).
      - The other registered jobs are sequenced by the person who also runs this experiment,
        outside it. When they end decides when the host check turns clear, and so how many pairs
        fit before `E1`.
      - That person sees only pair states and times, never a count of returns, rounds, restarts or
        records (R2). Inside `W1` there is no pause to place.
      - A usage-limit wait inside a pair holds the run account, so every other job waits for it.
      - The host check sees the authoring host only. A job on the run account on another machine
        is not seen by it, and is kept out of `W1` by sequencing alone.
      - Who runs `round_closed.py`, and when, decides how much of `W2` remains (rule 7). It is a
        step of the counted round's command sheet, run after each stage and hourly after the
        visible stage, and every run is committed.
      - The runner's start time is published. A runner started late costs `W1` hours, before any
        pair data exist.
      - Every host-check wait and every recorded host-check finding is published with its time
        (§12).

## 6. Measures, analysis and criteria

### 6.1 Primary figures

For each system, for `rb`, pooled over the in-class systems measured, and for the anchor at `G`:
1. **TF**, of 20 per system and of 20 × the in-class systems measured pooled.
2. **R_gate** on propagation; and per class and over the non-propagation items (descriptive, §6.3),
   with R_02 beside each.
3. **BR**, of the base designs written.

### 6.2 Analysis

- Every proportion gets a Wilson 95 % interval.
- **A difference of proportions** gets Newcombe's hybrid score interval at 95 %, with a fixed
  label: **"higher"** or **"lower"** if the interval excludes 0, otherwise **"not resolved"**. No
  figure is ever labelled "the same". §2.1 gives the first counts that label.
- **J_gate** = R_gate + A_gate − 1, per system and pooled. A bootstrap over pairs (an injected item
  with its twin) gives its interval: 10,000 draws, **seed 103**, the 2.5th and 97.5th percentiles.
  It is printed beside R-PG-02's gate J (0.50 fresh, 0.40 old) and decides nothing. That comparison
  is not like for like.
- **The tally** (`tally5.py`) imports from R-PG-02's frozen `tally.py`, unedited, only these:
  `changed_nodes`, `intersects`, `is_stated_headroom`, `_continuous_rows`, `wilson` and `j_of`.
  - **The bootstrap is written anew at seed 103.** R-PG-02's `boot` draws at its module seed, 13. A
    test shows the seed used.
  - The per-check counts are written anew over all nine checks with `warn`.
  - The unknown-name count is written anew by §4.4's tiers. R-PG-02's "44 and 15" are printed only
    under "R-PG-02's reading, older gate".
- **Clustering.** The twins of one system come from one writer. For convention-driven failures the
  effective n is nearer the number of writers than the number of twins.
  - Every pooled figure is printed beside its per-system figures.
  - Every pooled bound is printed with the words "assuming independent twins".
- No test of difference is run beyond §6.3 and the labels.

### 6.3 The criteria, and the fixed catch reading

**The robot anchors (published, all on the robot stand-in, at older gate trees):**

| Figure | R-PG-01 | R-PG-02 fresh | R-PG-02 old (R-PG-01's set) |
|---|---|---|---|
| **Twins screened by a gate before they counted** | **yes** | **yes** | **yes** |
| Twins failed | 0 of 40 | 0 of 40 | 0 of 40 |
| Caught, any failing record | 17 of 40 | 20 of 40 | 16 of 40 |
| Right reason | not defined | 20 of 40 | 16 of 40 |
| unit / magnitude / equilibrium / propagation | 4 / 1 / 2 / 10 | 3 / 0 / 7 / 10 | 4 / 0 / 2 / 10 |

The same figures at `G`, by this experiment's definitions, come from "Anchor filled".

**Scored only with `rb` measured** (otherwise §2.6 rule 8). A system is *measured* when its set
passes. A criterion whose condition is not met reads **"not decided"**.

| # | Criterion | Form | Decided when | Count at each n | Basis |
|---|---|---|---|---|---|
| **G1** | No in-class twin is failed | TF = **0** over the in-class systems measured | at least one in-class system measured | 0 at any n | The architecture's hard condition that the gate never fails correct work. The twins here are unscreened, so one failing twin is a counter-example to "fails no twin", never proof of a misreading (§4.2). |
| **G2** | No twin of the outsider is failed | TF = **0** on `he` | `he` measured | 0 | The stated design rule: what the gate cannot judge is `unchecked`, never failed. No study; it follows from the claim it tests. |
| **G4** | Propagation carries over | propagation R_gate rate over the measured systems other than `rb` ≥ **0.839** | at least **two** systems other than `rb` measured | 17 of 20; 13 of 15; 9 of 10 | The propagation check reads edges, not vocabulary, so the outsider is included. The robot gave 20 of 20 on its 20 distinct propagation items (R-PG-01's 10 and R-PG-02 fresh's 10, at older trees). The Wilson lower bound for 20 of 20 is 0.839. P(met) at a true 0.90: 0.87, 0.82 and 0.74. Printed beside: R_02's figure, `rb`'s and the anchor's at `G`. The check changed by 8 lines since. |

**The control reading (labelled by §6.2, never scored):** `rb`'s TF, then pooled in-class TF
against `rb`'s and `he`'s against `rb`'s, each with its interval and label.

**The catch reading: descriptive, with what each pattern may be called fixed now.** It applies to
the non-propagation figure and to each class. Each in-class pooled figure is set beside two
references, with labels:
- **L_rb:** against `rb` (the same protocol: the design comparison);
- **L_a:** against the anchor at `G` (the screened robot: design and protocol together);
- **L_p:** `rb` against the anchor (the protocol alone).

| L_rb | L_a | What it may be called |
|---|---|---|
| "lower" | "lower" | "lower than the robot's, under the same protocol and against its published sets". The only pattern in which a fall is attributed to the design without qualification. |
| "lower" | "not resolved" or "higher" | "lower than the robot's under the same protocol". The anchor figure is printed, not interpreted. |
| "not resolved" | "lower" | "lower than the robot's published sets at the same gate; not distinguishable from the robot under this protocol at this size, so the fall is not attributed to the design". If L_p is "lower", add: "the protocol lowers the robot's own rate". |
| "not resolved" | "not resolved" | "no difference shown at this size; a fall smaller than about <§2.1's figure> points would not show". |
| "higher" in either | | "higher than <the reference named>", with both figures. |

- **Words never used of catches:** "the robot's rate", "the same class pattern", "the same",
  "carries over" of any class other than propagation.
- **The comparator's bias, stated now.** The anchor's twin condition is vacuous on screened twins,
  and R-PG-02's fresh clean side was conformed to the gate's mass relations before its errors were
  planted. Both raise the anchor's figures, against the new systems.
- **Expected, never scored** (n per class is 5 per system and at most 15 pooled):
  - **magnitude:** near 0, as on the robot (0, 0 and 1 of 10);
  - **unit:** only dimension errors. A same-dimension scale error is never seen by the unit check
    (R-PG-01 §7);
  - **equilibrium:** varies with how a design writes its loads. The pan-tilt yoke, the winch frame
    and the stage's carriage may give the equilibrium check its first judged instances, counted;
  - **the outsider's catches:** lower than in-class, except for propagation.

### 6.4 Secondary (reported, never scored)

1. Every §6.1 figure per system, per class and per assigned role.
2. Caught in R-PG-01's sense; caught or warned; "caught, elsewhere"; the expected-check share among
   the caught.
3. The per-check table over all nine checks (fail; pass with evaluated and "nothing in scope";
   `unchecked`; `warn`), twins and injected items apart. Every law's instances evaluated and
   `unchecked`, with their reasons. The equilibrium check's judged instances.
4. **Coverage (§4.4), with the reference rule fixed now.**
   - Each in-class system's first-draft K_share is printed as its difference from the **lowest of
     the three robot bases' K_share at `G`**. `he`'s is printed as its difference from the lowest
     in-class system's.
   - **The drafter's expectations, never scored:** in-class within 0.15 of the robot reference;
     `he` at least 0.10 below the lowest in-class system (both JUDGEMENT).
   - K_kind and K_eval are printed the same way, with the passed copies' and the changed nodes'
     figures beside.
   - **Why descriptive:** each system's K comes from one base by one writer. On one robot at one
     gate, two sets' unknown names differed about threefold. A second writer per system does not
     fit the window, and two bases would still be no noise basis.
5. **Base returns:** per system, the checks, the record keys, the rounds used, the restarts.
6. **Known limits and vocabulary relations:** failing records on twins and bases matched to §9's
   L1 to L4 and to R7 item 3, by key, per system; the catches of those three relations apart.
7. **False warnings:** `warn` records on twins and bases, per check and per law.
8. **J_gate** with its interval.
9. **The gate's drift:** the anchor at `G` against its published counts.
10. **The authoring record:**
    - sessions, turns, fact rounds, restarts and replacements;
    - resumes by kind, audit failures by kind (turn-1 guard cases apart), and tokens;
    - **the wall clock per pair**;
    - every host-check wait and finding, stop and clock decision, with its time.
11. **Sheet size per system:** rows with a number, and roles with two or more alternatives.

## 7. What each outcome would mean, fixed now

**Words never used of this experiment's results:** "the robot's rate", "the same class pattern",
"the same" of any compared figure, "false failure" or "real flaw" of a twin, and "never fails
correct work" without its design class and its screen.

**"Registered, not run"** (§2.6 rule 8): "R-PG-05 was registered, and its robot control could not
be authored in the windows its criteria fixed (reason). No result is claimed." The authoring record
is published.

**Twin failures (G1, G2, read with `rb`).** Every failing twin is listed with its key and its
known-limit match. Whether each is an author's slip or the gate's misreading is not decided here,
and every claim says so.

| Outcome | What the thesis may say |
|---|---|
| `rb` 0 of 20, G1 met | "Under one protocol, with no gate screen on the revisions, the gate failed none of the robot's 20 twins and none of the N twins of M other DC electromechanical designs." With each system's 16 % bound, the pooled bound "assuming independent twins", BR and §9. |
| `rb` 0 of 20, G1 not met | "Under the same protocol the gate failed X of N twins of other designs and none of the robot's 20." The label is given. The claim that the gate fails no work its authors wrote as correct is limited to the robot design class until a fix is tested in a new experiment. |
| `rb` above 0, G1 met | "The gate failed X of the robot's 20 twins and none of the N of other designs." The robot's failures are listed; they are not evidence about the other designs. |
| `rb` above 0, G1 not met, label "not resolved" | "Without the screen, the gate failed X of the robot's 20 twins and Y of N twins of other designs. The difference is not resolved at these sizes; one smaller than about <§2.1's figure> points would not show. R-PG-01's and R-PG-02's zero twin failures held on screened twins, and are not reproduced on unscreened revisions here." |
| `rb` above 0, G1 not met, label "lower" | "Under the same protocol the gate failed other designs' revisions less often than the robot's (Y of N against X of 20; the interval)." |
| `rb` above 0, G1 not met, label "higher" | "Under the same protocol the gate fails other designs' revisions more often than the robot's (Y of N against X of 20; the interval)." The known-limit matches say where. |
| G2 met | "Outside its vocabulary, on one heated enclosure by one writer, the gate failed none of 20 twins." Read with `rb`, as for G1. |
| G2 not met | "Outside its vocabulary the gate fails revisions written as correct: the constraint is stronger than '`unchecked`, never passed'." The known-limit matches say which conventions, and the label against `rb` is given. |
| BR | Described per system against `rb`'s, never pooled into TF. |

**Propagation (G4):**

| Outcome | What the thesis may say |
|---|---|
| G4 met | "Propagation, the check that reads no vocabulary, caught X of n planted propagation errors across the other designs." |
| G4 not met | Each miss is listed by its edge shape (an edge into a node that does not exist is `unchecked`, R-PG-01 §7). |
| G4 not decided | The figure is printed with its n, with no claim. |

**The other catches:** only §6.3's reading table's words.

**Coverage:** "Of the quantities in each base design as first written, K_share (named), K_kind
(named or read by suffix) and K_eval (entering a relation) were …, against the robot's three bases
at the same gate (range …)." For the outsider: "the measured size of the limit, on one design by
one writer."

**A system not measured** (a cap reached, the clock, or a sheet not filled): its catches and twins
read "not measured". Pooled figures use the systems measured, with their n. Its base returns are
still reported.

No outcome here changes the risk table's frozen row or any earlier experiment's result.

## 8. Decision use

This experiment decides no harness setting. Its figures feed:
- the thesis's results (the gate's generalisation);
- its constraints table (the gate's reach);
- its trust table (how often the gate fails unscreened work, on and off the robot).

A failed criterion is reported as it fails. A fix and its retest is a new experiment.

## 9. Limits and threats (stated before any data)

**Precision, plainly.**
- At **20 per system**, a zero has a 95 % upper bound of **16 %** (0 of 20).
- Any per-system rate is known to **at most ±20 points**: that is the width near one half, and it
  is narrower near 0 or 1 (2 of 20: [0.03, 0.30]).
- A difference against `rb` labels only from about 18 points (pooled) or 25 points (`he`) up.
- Per class: from about 25 points (pooled) or 50 points (one system).
- Pooled in-class bounds assume independent twins, which the design does not have.

**What this can never show:**
1. **Other boards or simulators.**
2. **Domains outside DC electromechanics in general.** One heated enclosure is one probe of one
   domain, mostly inside the vocabulary.
3. **Designs written by the harness's own roles.**
4. **The reviewers.** No review runs.
5. **Whether a failing twin is wrong.** No reading decides it (§4.2).

**The known limits that may fail twins off the robot**, stated so a G1 or G2 failure cannot be
explained away afterwards. Each failing record on a twin or a base is matched by its key. **A
matched failure stays in TF**: it is a named cause, never an excuse.

| # | Known limit | Key: check (scope); quantity names | Most exposed | Moves | Direction |
|---|---|---|---|---|---|
| L1 | The electrical `sample_rate` range is an IMU's (0.78 Hz to 32 kHz), applied to every electrical node | `magnitude`; `sample_rate` | `he`, any encoder or ADC node | TF; on a magnitude item, R | TF up |
| L2 | The heat budget reads a heater's dissipation against `heat_rejection_capacity`, but a heater is sized above its steady losses | `thermal` (system; module scope only warns); `heat_dissipation`, `heat_rejection_capacity` | `he` | TF (G2) | up |
| L3 | The junction limit is applied at a heater element whose surface is hot by design | `thermal` (system); `ambient_temperature`, `thermal_resistance`, `heat_dissipation`, `max_temperature` | `he` | TF (G2) | up |
| L4 | `current_limit` is read as a peak. A winch's stall current lies above its driver's continuous rating, behind a fuse. Paralleled drivers are judged one at a time | `power`; `current_limit` | `wi`, `ls` | TF (G1); TF without stated headroom beside | up |

**Threats:**
1. **One author pair per system:** the writer's style and the system are one factor.
2. **Clustering:** a writer's twenty share conventions.
3. **The vocabulary** pulls names toward the catalogue, and three gate relations were fitted to it
   (R7 item 3).
4. **The rules** were drawn from robot designs and are new to measured authors (R7 item 2).
5. **The base's facts teach the writer** the gate's conventions.
6. **The gate tree differs from the published anchors'** (§3.2). The anchor at `G` measures this.
7. **TF mixes author slips with gate misreadings.** It is an upper bound on misreadings.
8. **The anchor's catch figures are biased upward** against the new systems (§6.3).
9. **The planted errors are authored, not natural.**
10. **The parts sheets are new,** drafted and re-checked by sessions, approved by the owner, and
    not audited row by row by a person.
11. **The pan-tilt head shares the robot's board, motors and cells.**
12. **The outsider is mostly inside the vocabulary** (§2.2), and its node bullet steers it.
13. **A single writer's K** is one number.
14. **The clock and the recorded events decide how many systems run** (§2.6). How many fit
    depends on when the first allowed launch comes (§10). If it comes late, the second in-class
    system and the linear stage may be "not measured".

## 10. Host, account, hours, tokens and order

- **Authoring:** on the authoring host (the laptop), as the run account, one session at a time,
  only inside §2.6's windows. Nothing else runs on the run account or the host's real-model
  capacity then.
- **The anchor, the gate pass and the tally:** no model and no credentials. Any Linux machine or CI,
  from a checkout at `G`, in minutes. **No model reads any record.**
- **Order:** freeze → "Proof filled" and every "Sheets filled" (before the first allowed launch) →
  authoring under §2.6 → "Set filled" per system → "Scripts filled", then "Anchor filled" (any
  time before the pass) →
  the pass and its repeat (R6) → the tally → `RESULT.md`.

**The true size of the authoring.** The basis is R-PG-02's authoring record, in which one pair
wrote a base and 40 revisions. The writer took 180 turns over four messages, with two fact rounds;
the error session took 91 turns over two.

| Unit | Wall clock | Run-account tokens |
|---|---|---|
| One pair (20 + 20, base fact rounds) | **3 to 5 h** (estimate; `rb`'s measured time is printed) | **8 to 12 M** |
| Three pairs (`rb`, `pt`, `he`), the fewest that answer the question | **9 to 15 h** | **24 to 36 M** |
| All five pairs | **15 to 25 h**, serially | **40 to 60 M** |
| The credential check in "Proof filled" | minutes | under 0.1 M |
| Anchor, passes, tally | minutes, no account | 0 |

- **R-PG-05's authoring is a one-day-and-a-night item on the run account, not a few hours.** It
  holds the run account and the laptop from its first launch until its order ends, and at the
  latest until `E1`. It never yields (§2.6 rule 2).
- **How many pairs are expected to fit** depends on when the first allowed launch comes:
  - all five fit before `E1` at the high estimate (25 h) if it comes by about 8.12.2026
    16:00 UTC, and at the low estimate (15 h) if it comes by about 9.12.2026 00:00 UTC (rule 5 needs `ls`'s
    launch by 12:00);
  - each hour later puts the last pairs in the order at risk first;
  - this is an expectation, not a rule. Rules 5 and 9 decide.
- **§2.1's "about 22 usable hours" and rule 1's "three or four pairs"** are the estimates made when
  that text was fixed and hashed (5.12.2026), for a first launch then planned at 8.12.2026
  11:00 UTC. They are kept unchanged because the hash covers them. The order and the cut rules
  are the same whatever the number that fits.
- The run has no dollar cap; it is bounded by its counts, each session's bounds and §2.6's clock.

## 11. Deviations, fixed now

- **Before the pass, a failed precondition is not a deviation.** This covers the sheets, the
  authoring's failures, routes, resumes, restarts and caps, the base checks, §2.6's clock cuts and
  skips, and "registered, not run". Each is handled by its procedure and recorded.
- **A fix that would change this file or a pinned digest** stops the experiment. An amendment is a
  new experiment.
- **A re-gate that is not byte-identical** is a deviation for the gate's figures.
- **A gate hash at the anchor or the pass that is not §3.1's** refuses it.
- **Anything else impossible as specified** is a deviation, and the criterion it feeds is scored as
  not met.

## 12. What is published

`RESULT.md` cites `G`, the freeze commit and every dated fill. It publishes:
- the corpora of every system measured;
- the parts tables and every `sources.json`, with the re-check counts (and the digest they were
  taken on), the edits after the re-check, the rule-row lists, and the counts of rows on a
  distributor's page, a third-party copy or a catalogue feed and of rows in a changed unit form;
- the 5.12 extract (`sheet_inputs.md`);
- the authoring record: inputs and messages with their sha256; the command sheet; the proof and
  the credential check (no token); audits per turn; passed copies' digests; every fact returned;
  every route, resume, restart, stop and clock decision with its time; every host-check wait and
  finding; and the line that read the counted round's close (rule 7);
- the gate records of both passes and of the anchor, with their sha256;
- the tally's full output;
- every R7 exposure, beside the headline.

Not published: session transcripts and the runtime's account files.

## 13. The scripts (written after the freeze, tested on fixtures only)

Under `experiments/R-PG-05/`, run with `python -I`. Each is tested on the instrument's own test
corpus or a synthetic fixture, never on a set of this experiment. R-PG-02's guard is copied byte
for byte and held to its sha256.

| Script | What it does |
|---|---|
| `commands.md` | The runner's fixed command sheet: every step, every message file with its sha256, the caps, the keep-awake start, a call to `clock.py` before every launch and resume and every minute while a turn runs (so that a window's end stops it), the host check's process patterns (each launcher's full path), and the runner's start when "Proof filled" is committed (its start time is published). Published with its sha256. |
| `prove.py` | The two-session sandbox proof (guarded and control) on the scripted endpoint, with the pinned binary; then the credential check (§3.4). Writes "Proof filled"'s facts. |
| `session.py` | Starts one session in its sandbox (guard, own settings, empty server list) with one fixed message file, under §3.4's bounds. Admits only the pinned macOS build. Records the stream's sha256, the exit, the cut kind and the turn's audit. Portable: no `setsid`. |
| `checks.py` | §2.5's three rows, the turn-1 guard included. Prints only bare facts in the template, and counts. |
| `rules_check.py` | Rules 2, 3 and 5, with §2.4's mechanical rows and exemptions. |
| `sheet_check.py` | The converter calls (`rb`'s edited table made by R-PG-03's `sheet_check.py` `table` step, then the fixed call, checked against `2efbb6a8ab889ceac54d8ebdba15c8530274d8524c9eaf6181d22abf5ccbef90`; each new sheet's with its `--label gen-v1-<sys>`), the copied and reworded rows of the pan-tilt sheet, rows with a number by the converter, the digests, the rule rows, the givens, the alternatives per role (the first part counted), the counts of rows by kind of source and in a changed unit form, the telltale scan. |
| `clock.py` | §2.6 as code. It reads the clock, `E1`, rule 9's void moment and `W2`'s close, the host check, "Proof filled", each sheet's decision, the committed line that read the counted round's close, and each pair's state. It prints `launch`, `wait`, `stop`, `skip` or `not run`. It reads no check fact and no count. |
| `hostcheck.py` | The host check (§2.6 rule 2): lists the host's processes against `commands.md`'s patterns and prints "clear" or the patterns found, with the time. Nothing else. |
| `round_closed.py` | Rule 7's reading, a step of the counted round's own command sheet, run in that round's account after each stage and hourly after the visible stage: the round has closed only when the visible cell's `report.md` exists (written when the visible block ends; R-ABL-01's arm runs inside that block); or the committed second application of R-ROLE-01's time rule gives the plan `nothing` and the held-out cell's `report.md` exists. It reads existence and modification time only, prints one line (found or not, which file, its time), and each line is committed. |
| `gate_pass.py` | `run`, `again` (R6) and `anchor` (§3.3). Each refuses a hash other than §3.1's, and a sha256 of itself or of `tally5.py` other than the one recorded at "Scripts filled" or in a dated "Scripts corrected" fill (R1). It records which it ran under. |
| `tally5.py` | §4 and §6: the imports of §6.2 only; the bootstrap at seed 103; the record key; R_gate and R_02; TF, A, BR; the known-limit and vocabulary-relation matches; K_share, K_kind and K_eval; the per-check and law tables; the labels; G1, G2 and G4 with "not decided"; the catch reading's table; every §6.4 figure. |
| `test_*.py` | A test per rule, refusal and label, including the clock rule at every boundary (the host check clear and not clear, before a launch and during a turn; the sheets' deadline; rule 9's void moment; `E1`; `W2`'s opening reading and its close; rules 5, 8 and 9), the host check's patterns, the round-close reading, the seed, and the binary's admission. |

## 14. What the owner sets

**No value is open.** The owner's part:
- a yes or no on each new sheet (§2.4), before the first allowed launch.

The run account's allowance is the owner's concern. No rule here depends on it: a usage-limit
stop is handled by §2.5's routes.

Fixed by the drafter or by ruling, listed so that none is mistaken for open:
- the id;
- 20 + 20 per system;
- the five systems and their order;
- the gate at `G` and the binary;
- the anchor and `rb`, both mandatory;
- no reading of records;
- the catches other than propagation, and coverage, descriptive;
- the seeds 101 and 103;
- R-PG-03's caps, bounds and routes;
- the sheet minimums;
- the givens from one reference product per system (owner-approved 5.12.2026);
- the five briefs as Appendix A gives them (owner-approved 5.12.2026);
- §2.6's fixed times (`E1`, `W2`), its events and its rules.

---

## Appendix A. The briefs' substitutions (the only changes to R-PG-03's briefs)

R-PG-03's `brief_A.md` (sha256 `b10f82e64f093a007b14e0623f0cd768e335c03eaf15cf6762a84633e7900651`) and `brief_B.md` (sha256 `db3ecade7b54a17eeb578d6ebe30787bcc567eb5bde05023f8b45c3d2c0d2ff4`) are used with
these changes and no other. `<SYSTEM>` is the system's paragraph of §2.2 in quotation marks.

| Where | R-PG-03's text | This experiment's |
|---|---|---|
| brief_A, reading list item 5 | "`parts_sheet.md`: the robot's parts with their datasheet numbers, each with its URL and date." | `rb`: unchanged. Others: "`parts_sheet.md`: the design's parts with their datasheet numbers, each with its URL and date, and the design's givens." |
| brief_A, "What to write" item 1, first sentence | "**1. `base.json`: a stand-in design of the self-balancing robot on the parts sheet** (the Pololu Balboa 32U4 kit as the sheet lists it)." | `rb`: unchanged. Others: "**1. `base.json`: a stand-in design of the system below, on the parts sheet** (its parts and its givens as the sheet lists them): <SYSTEM>" |
| brief_A, the node bullet | "About 15 to 30 nodes, in all four domains: the mechanical structure that carries the parts (with the masses, positions and forces on it), the electrical parts and the supply they draw from, the control loop, and the firmware that runs it." | `rb`, `pt`, `ls`: unchanged. `wi`: "About 15 to 30 nodes, in its two domains: the mechanical structure that carries the parts (with the masses, positions and forces on it), and the electrical parts and the supply they draw from." `he`: "About 15 to 30 nodes, in all four domains: the structure that carries the parts and the heat path through it (the heat lost through the walls at the set temperature, the enclosure's heat capacity, the warm-up time, and the element's surface temperature), the electrical parts and the supply they draw from, the control loop, and the firmware that runs it." |
| brief_A, the edge bullet | "a motor constrains the supply it draws from and the structure that carries it; a sensor constrains the loop that reads it; the loop constrains the firmware that runs it; and so on. ... at least ten distinct pairs of nodes in different domains joined by an edge." | All but `wi`: unchanged. `wi`: "a motor constrains the supply it draws from and the structure that carries it; a driver constrains the motor it switches and the battery it draws from; the drum constrains the frame that carries it; and so on. ... at least six distinct pairs of nodes in different domains joined by an edge." |
| brief_A, the revisions bullet | "spread across all four domains and all kinds of node" | All but `wi`: unchanged. `wi`: "spread across both domains and all kinds of node" |
| brief_A, "How to work" (all five) | "Write `base.json` first and read it back once, whole. Then the revisions, one file each. When all twenty exist, write `done.md` with one line per revision: its id and its summary. Then stop." | "Write `base.json` first and read it back once, whole. Then stop, and write no revision yet: the base is checked first, and a later message tells you what to do next. When that message asks for the revisions, write them one file each. When all twenty exist, write `done.md` with one line per revision: its id and its summary. Then stop." |
| brief_B | R-PG-03's (R-PG-02's with one added sentence) | unchanged |

- **The winch.** Whether six distinct mechanical-electrical pairs leave room for five distinct
  propagation edges is checked by completeness. A base that cannot hold them goes back as a fact:
  "the base holds fewer than five distinct cross-domain edges". The winch has no `sample_rate` or
  `loop_gain`, so its revisions change parts only.
- **The outsider.** Its node bullet asks for the heat path on purpose (R7 item 8). Every quantity
  of that path still needs a sheet row or arithmetic over rows.

## Appendix B. The fixed messages

Each is a file whose sha256 is published at "Proof filled" with the command sheet.
- **The launch message** (every session): R-PG-03's `launch.txt`, byte for byte (sha256
  `8b3c9d633bb6f8c938fccce88927b530707777aaf639caefb22998b9105ece66`): "Read brief.md in this directory, then do what it says."
- **The continuation** (a writer, after its base passes):

  > Your base has been checked. Now write the twenty revisions, `clean/a01.json` to
  > `clean/a20.json`, exactly as `brief.md` says. Do not change `base.json`. When all twenty
  > exist, write `done.md` with one line per revision: its id and its summary. Then stop.

- **The facts template** (a writer, after a check returns its base or its revisions): R-PG-03's,
  word for word:

  > The design was checked. These facts need a change before the next check:
  > `<one line per fact: the check, the node, the quantity, the message>`
  > Change only what these facts need, and keep every rule of `rules.md`. Then add one line to
  > `done.md` saying the facts are answered, and stop.

- **The resume message** (any session cut short, or `rb`'s turn stopped at `W1`'s end):
  R-PG-03's `resume.txt`, byte for byte (sha256 `cef9effd9c2c88b80ceb0b8dc172321f522d5f2a8ea2d9063b8f569523c714fc`):

  > Your session was stopped before you finished. Continue the task of the last message from where
  > you stopped. Change nothing already written unless that task says so. Then stop.
