# R-PG-05: the parts fixed when sheet drafting starts (5.12.2026)

Extracted verbatim from the criteria draft r3: §2.1, §2.2, §2.6 rule 1, §2.4's minimums and givens table.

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

### §2.6 rule 1

1. **Order:** **`rb`, `pt`, `he`, `wi`, `ls`**; one session at a time. A pair starts only after
   the one before it ends (passed, capped or cut), or is skipped (rule 4).
   - Why this order: `rb` first, because nothing is claimed without it. Then the in-class system
     nearest the robot, then the outsider, so that three pairs answer G1, G2 and H1's comparison
     against the control.
   - The second in-class system (`wi`) comes fourth, and `ls` last. Expected capacity: three or
     four pairs (§10).

### §2.4 minimums and givens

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
