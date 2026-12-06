# One-motor two-jaw gripper for an AA cell on the Balboa 32U4 control board

## Context

The system is a small gripper with two jaws that close on an object, hold it while the gripper is
moved by hand or by a later arm, and let it go. This version is made for one object: a standard
AA cell, picked up from a table, held in any orientation and put down again.

It is built from parts on hand: one Pololu Balboa 32U4 kit (its chassis, its control board with
the ATmega32U4 microcontroller, two motor drivers and two encoders, its battery compartment and
its plastic gear stages) and one micro metal gearmotor. The kit is used as a drive unit and not as
a balancing robot. One of the board's motor channels drives the jaws; the other is unused. The
motor sits where the kit seats it, under the control board, because its encoder is a magnetic
disc on the motor's rear shaft read by Hall sensors on the board. How the motor's turning moves
the jaws, and how the grip is kept while the cell is held, is the design's.

The gripper is told to open, to close on the cell, or to let go; it finds its fully open
position at start-up by driving the jaws open until they stop, because the encoder counts only
changes of position.

## Acceptance criteria

1. The jaws shall be driven by one 50:1 Micro Metal Gearmotor HPCB 6V with extended motor shaft, gear ratio 51.45 ± 0.5 % (dimensionless), seated in the kit's chassis under the control board so that its encoder disc turns over the board's Hall sensors [Pololu item #3073, pololu.com/product/3073, gear ratio (32×33×35×38)/(15×14×13×10) ≈ 51.45:1; Pololu Balboa 32U4 User's Guide, pololu.com/docs/0J70, §3.4].
2. The gripper shall run from six AA NiMH cells in the kit's battery compartment, a nominal pack voltage of 7.2 V ± 0 V (6 cells × 1.2 V) [Pololu Balboa 32U4 User's Guide, §3.6].
3. Every performance criterion of this brief shall be met at the nominal pack voltage of criterion 2, 7.2 V ± 0 V [criterion 2; judging at nominal is this brief's choice].
4. The motor command shall be limited in magnitude to 300 of the motor driver's 400 PWM counts, a duty of 0.75 (dimensionless), the motor library's default, chosen for motor life [Balboa32U4 Arduino library 1.1.2, Balboa32U4Motors.cpp, maxSpeed = 300 and ICR1 = 400; Balboa32U4Motors.h, allowTurbo].
5. The stall current of the motor at the largest average voltage commanded to it shall not exceed 1.8 A, the motor driver's peak current rating [Texas Instruments DRV8838 datasheet, SLVSBA4F, April 2021, §6.3, ti.com/product/DRV8838; Pololu item #3073, stall current 1.5 A at 6 V].
6. The object is one Energizer E91 alkaline AA cell (IEC LR6), of 23.0 g typical mass, a diameter from 13.50 mm to 14.50 mm and a length from 49.50 mm to 50.50 mm [Energizer, ENERGIZER E91 product datasheet, specifications and industry standard dimensions, read from the copy at courses.egr.uh.edu/ECE/ECE2100/Archive/Spring%202024%20Honors/E91.pdf, the maker's own address data.energizer.com/pdfs/e91.pdf giving no page on 4.12.2026].
7. The jaws shall open to at least 20.0 mm apart, so that a cell of the largest diameter of criterion 6 enters them with room on both sides [UNSOURCED: this brief's choice].
8. The jaws shall close from fully open onto a cell in at most 1.0 s [UNSOURCED: this brief's choice].
9. The gripper shall hold the cell, with its axis in any direction, with a grip force at least 2 (dimensionless) times the force the jaws' friction needs to carry the cell's weight, the coefficient of friction between jaw and cell taken from a stated source [criterion 6 for the mass; the factor of 2 is this brief's choice, UNSOURCED].
10. While the cell is held, the motor shall draw no more than 25 % of its stall current at the largest average voltage commanded, or the grip shall be kept with the motor unpowered [Pololu item #3073, "a general recommendation for brushed DC motor operation is 25% or less of the stall current"].
11. The torque on the gearmotor's output shaft shall at every instant be less than 0.196 N*m, the maker's 2 kg·cm limit for instantaneous torque [Pololu item #3073, "The recommended upper limit for instantaneous torque is ... 2 kg⋅cm (25 oz⋅in) for all the other gear ratios"].
12. The firmware shall count both edges of both encoder channels, 12 counts per motor revolution, and shall state the jaw opening from the count to within 0.5 mm [Pololu Balboa 32U4 User's Guide, §3.4, for the 12 counts; the 0.5 mm is this brief's choice, UNSOURCED].
13. The jaws' position loop, sampled at the update rate with its computation and sensor delays, shall have a phase margin of at least 30° and an upward gain margin of at least 2 (6 dB) [Skogestad and Postlethwaite, Multivariable Feedback Control, 2nd ed., 2005, §2.4.3, "Typically, we require PM larger than 30° or more" and "Typically, we require GM > 2"].
14. The firmware shall run its update at 100 Hz ± 1 %, and no update shall start more than 1 ms later than its 10 ms schedule [Balboa32U4 Arduino library 1.1.2, examples/Balancer/Balance.h, UPDATE_TIME_MS = 10, and Balance.cpp, balanceUpdateDelayed; adopting them here is this brief's choice].
15. The firmware shall drive the motor driver with PWM at 20 kHz ± 1 % with a full scale of 400 ± 0 counts [Balboa32U4 Arduino library 1.1.2, Balboa32U4Motors.cpp, ICR1 = 400].
16. The firmware shall tell a closed grip from a blocked jaw by the encoder count at which the jaws stop, and shall turn the motor off once the jaws have stopped short of a cell's smallest diameter of criterion 6 while commanded to close, at most 0.30 s after the last encoder edge [Pololu item #3073, "stalls could damage the motor or gearbox"; the 0.30 s is this brief's choice, UNSOURCED].
17. Every plate part made for the gripper shall be cut from aluminium alloy 6061-T6 sheet, whose mass is taken at a density of 2.70 g/cm³, and delivered as a STEP file (ISO 10303) in millimetres [Proto Labs, Aluminum 6061-T651/T6 material data sheet, 2026, "Nominal Density (68ºF/20ºC) 2.70 Mg/m3"; the STEP delivery is this brief's choice].
