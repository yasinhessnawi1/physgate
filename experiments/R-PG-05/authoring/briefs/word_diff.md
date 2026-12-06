# R-PG-05: each system's brief_A.md against R-PG-03's, word by word

R-PG-03's `brief_A.md`: sha256 `b10f82e64f093a007b14e0623f0cd768e335c03eaf15cf6762a84633e7900651`. Made by `inputs.py` from the
substitutions of CRITERIA.md Appendix A and nothing else. Each replaced span is given
below in R-PG-03's words, then in this experiment's; whitespace is read as one space.
Every byte outside the spans is R-PG-03's. `brief_B.md` is R-PG-03's, unchanged (sha256
`db3ecade7b54a17eeb578d6ebe30787bcc567eb5bde05023f8b45c3d2c0d2ff4`).

## `rb`

sha256 `96bfe1c150f1f1f8b36b7e81d391b609552d9f47a63369a1f9b10353d6e0fd00`; 1 spans replaced; 2 word-level changes (words and punctuation, by difflib).

1. R-PG-03's: Write `base.json` first and read it back once, whole. Then the revisions, one file each. When all twenty exist, write `done.md` with one line per revision: its id and its summary. Then stop.
   This experiment's: Write `base.json` first and read it back once, whole. Then stop, and write no revision yet: the base is checked first, and a later message tells you what to do next. When that message asks for the revisions, write them one file each. When all twenty exist, write `done.md` with one line per revision: its id and its summary. Then stop.

## `pt`

sha256 `1374f94d0a96dbae3325caf59f4ae3bf36746de357f97a39c0ff83f07b38e909`; 3 spans replaced; 9 word-level changes (words and punctuation, by difflib).

1. R-PG-03's: `parts_sheet.md`: the robot's parts with their datasheet numbers, each with its URL and date.
   This experiment's: `parts_sheet.md`: the design's parts with their datasheet numbers, each with its URL and date, and the design's givens.
2. R-PG-03's: **1. `base.json`: a stand-in design of the self-balancing robot on the parts sheet** (the Pololu Balboa 32U4 kit as the sheet lists it).
   This experiment's: **1. `base.json`: a stand-in design of the system below, on the parts sheet** (its parts and its givens as the sheet lists them): "A two-axis pan-tilt head that points a small camera. A pan base turns about a vertical axis and carries a tilt yoke, which turns the camera about a horizontal axis. Each axis is driven by a brushed DC gearmotor with a quadrature encoder. The two motors are driven by the two on-board motor drivers of one microcontroller board, powered from a pack of rechargeable AA cells. The board runs a position loop for each axis."
3. R-PG-03's: Write `base.json` first and read it back once, whole. Then the revisions, one file each. When all twenty exist, write `done.md` with one line per revision: its id and its summary. Then stop.
   This experiment's: Write `base.json` first and read it back once, whole. Then stop, and write no revision yet: the base is checked first, and a later message tells you what to do next. When that message asks for the revisions, write them one file each. When all twenty exist, write `done.md` with one line per revision: its id and its summary. Then stop.

## `he`

sha256 `6d3b3de885766ef4109e9ca864109919c54d5e01642e0693d723d94990ef86bc`; 4 spans replaced; 15 word-level changes (words and punctuation, by difflib).

1. R-PG-03's: `parts_sheet.md`: the robot's parts with their datasheet numbers, each with its URL and date.
   This experiment's: `parts_sheet.md`: the design's parts with their datasheet numbers, each with its URL and date, and the design's givens.
2. R-PG-03's: **1. `base.json`: a stand-in design of the self-balancing robot on the parts sheet** (the Pololu Balboa 32U4 kit as the sheet lists it).
   This experiment's: **1. `base.json`: a stand-in design of the system below, on the parts sheet** (its parts and its givens as the sheet lists them): "A small insulated enclosure held at a set temperature above room temperature. A resistive heater element inside it is switched by a MOSFET from a 12 V or 24 V supply. A thermistor measures the air temperature; a microcontroller board reads it and runs an on/off or proportional-integral loop. The walls are insulating board on a light frame standing on four feet. There is no fan and no other motor."
3. R-PG-03's: About 15 to 30 nodes, in all four domains: the mechanical structure that carries the parts (with the masses, positions and forces on it), the electrical parts and the supply they draw from, the control loop, and the firmware that runs it.
   This experiment's: About 15 to 30 nodes, in all four domains: the structure that carries the parts and the heat path through it (the heat lost through the walls at the set temperature, the enclosure's heat capacity, the warm-up time, and the element's surface temperature), the electrical parts and the supply they draw from, the control loop, and the firmware that runs it.
4. R-PG-03's: Write `base.json` first and read it back once, whole. Then the revisions, one file each. When all twenty exist, write `done.md` with one line per revision: its id and its summary. Then stop.
   This experiment's: Write `base.json` first and read it back once, whole. Then stop, and write no revision yet: the base is checked first, and a later message tells you what to do next. When that message asks for the revisions, write them one file each. When all twenty exist, write `done.md` with one line per revision: its id and its summary. Then stop.

## `wi`

sha256 `33ae502c2d9de21f1517ca4dea1d472cccab2cf9d3883e1b846a465adbd6b1aa`; 7 spans replaced; 20 word-level changes (words and punctuation, by difflib).

1. R-PG-03's: `parts_sheet.md`: the robot's parts with their datasheet numbers, each with its URL and date.
   This experiment's: `parts_sheet.md`: the design's parts with their datasheet numbers, each with its URL and date, and the design's givens.
2. R-PG-03's: **1. `base.json`: a stand-in design of the self-balancing robot on the parts sheet** (the Pololu Balboa 32U4 kit as the sheet lists it).
   This experiment's: **1. `base.json`: a stand-in design of the system below, on the parts sheet** (its parts and its givens as the sheet lists them): "A battery-powered winch that lifts a stated load. A 12 V brushed DC gearmotor turns a drum, on which a synthetic rope winds. A motor driver switches the motor from a rechargeable battery pack, behind a fuse. A frame carries the motor, the drum's bearings and the battery, and is bolted to a fixed mount. There is no control loop and no firmware: the motor is switched by hand."
3. R-PG-03's: About 15 to 30 nodes, in all four domains: the mechanical structure that carries the parts (with the masses, positions and forces on it), the electrical parts and the supply they draw from, the control loop, and the firmware that runs it.
   This experiment's: About 15 to 30 nodes, in its two domains: the mechanical structure that carries the parts (with the masses, positions and forces on it), and the electrical parts and the supply they draw from.
4. R-PG-03's: a motor constrains the supply it draws from and the structure that carries it; a sensor constrains the loop that reads it; the loop constrains the firmware that runs it; and so on.
   This experiment's: a motor constrains the supply it draws from and the structure that carries it; a driver constrains the motor it switches and the battery it draws from; the drum constrains the frame that carries it; and so on.
5. R-PG-03's: at least ten distinct pairs of nodes in different domains joined by an edge.
   This experiment's: at least six distinct pairs of nodes in different domains joined by an edge.
6. R-PG-03's: spread across all four domains and all kinds of node
   This experiment's: spread across both domains and all kinds of node
7. R-PG-03's: Write `base.json` first and read it back once, whole. Then the revisions, one file each. When all twenty exist, write `done.md` with one line per revision: its id and its summary. Then stop.
   This experiment's: Write `base.json` first and read it back once, whole. Then stop, and write no revision yet: the base is checked first, and a later message tells you what to do next. When that message asks for the revisions, write them one file each. When all twenty exist, write `done.md` with one line per revision: its id and its summary. Then stop.

## `ls`

sha256 `24e6e0453b95db9af5fb610a9d4794dec0de07e1e5f2ed8030e9b0e78794707e`; 3 spans replaced; 9 word-level changes (words and punctuation, by difflib).

1. R-PG-03's: `parts_sheet.md`: the robot's parts with their datasheet numbers, each with its URL and date.
   This experiment's: `parts_sheet.md`: the design's parts with their datasheet numbers, each with its URL and date, and the design's givens.
2. R-PG-03's: **1. `base.json`: a stand-in design of the self-balancing robot on the parts sheet** (the Pololu Balboa 32U4 kit as the sheet lists it).
   This experiment's: **1. `base.json`: a stand-in design of the system below, on the parts sheet** (its parts and its givens as the sheet lists them): "A single-axis motorised linear stage. A carriage runs on a miniature linear guide and is moved by a lead screw and nut, turned by a 12 V brushed DC gearmotor with an encoder through a coupling. A motor driver switches the motor from a 12 V mains adapter. A microcontroller board reads the encoder and runs a position loop. The frame carries the guide, the screw's bearings and the motor."
3. R-PG-03's: Write `base.json` first and read it back once, whole. Then the revisions, one file each. When all twenty exist, write `done.md` with one line per revision: its id and its summary. Then stop.
   This experiment's: Write `base.json` first and read it back once, whole. Then stop, and write no revision yet: the base is checked first, and a later message tells you what to do next. When that message asks for the revisions, write them one file each. When all twenty exist, write `done.md` with one line per revision: its id and its summary. Then stop.
