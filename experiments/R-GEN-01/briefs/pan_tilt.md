# Two-axis pan-tilt camera head on the Balboa 32U4 control board

## Context

The system is a small motorised camera head that points a camera: it turns the camera about a
vertical axis (pan) and tilts it about a horizontal axis (tilt), so that a person or a later
program can aim it at a scene on a desk or a shelf. It stands still on a level, hard surface and
is not carried while it moves.

It is built from parts on hand: one Pololu Balboa 32U4 kit (its chassis, its control board with
the ATmega32U4 microcontroller, two motor drivers and two encoders, its battery compartment and
its plastic gear stages), two micro metal gearmotors, and a camera module. The kit is used as a
drive unit and not as a balancing robot: nothing balances and nothing rolls on wheels. Each of
the board's two motor channels drives one axis. The motors sit where the kit seats them, under
the control board, because each motor's encoder is a magnetic disc on the motor's rear shaft read
by Hall sensors on the board. How each gear stage's output reaches its axis, and what turns with
what, is the design's. The kit's maker publishes the control board's outline and holes and only
approximate outer dimensions of the assembled chassis, with no model of the chassis itself: where
a part made for the head is fixed to the chassis, the chassis is drilled to match that part.

The camera's own electronics and the computer that reads its pictures are outside this brief: the
camera's ribbon cable leaves the head to that computer. A later version is to follow a target in
the picture; in this version the head moves to angles it is given and holds them. Each axis
finds a home position at start-up from a switch, because the encoders count only changes of
angle.

## Acceptance criteria

1. Each axis shall be driven by one 50:1 Micro Metal Gearmotor HPCB 6V with extended motor shaft through one of the kit's 45:21 plastic gear stages, an overall motor-to-output gear ratio of 110.25 ± 0.5 % (dimensionless) [Pololu item #3073, pololu.com/product/3073, gear ratio (32×33×35×38)/(15×14×13×10) ≈ 51.45:1; Balboa32U4 Arduino library 1.1.2, examples/Balancer/Balancer.ino, "45:21 plastic gears"; Pololu Balboa 32U4 User's Guide, pololu.com/docs/0J70, §1.1, included components, plastic pinions with 21 teeth and output gears with 45 teeth].
2. Each gearmotor shall stay in the seat the kit's chassis gives it under the control board, so that its encoder disc turns over the board's Hall sensors [Pololu Balboa 32U4 User's Guide, §3.4, "a pair of Hall effect sensors mounted on the control board"].
3. The head shall run from six AA NiMH cells in the kit's battery compartment, a nominal pack voltage of 7.2 V ± 0 V (6 cells × 1.2 V) [Pololu Balboa 32U4 User's Guide, §3.6].
4. Every performance criterion of this brief shall be met at the nominal pack voltage of criterion 3, 7.2 V ± 0 V [Pololu Balboa 32U4 User's Guide, §3.6, for the nominal value; judging at nominal is this brief's choice].
5. The motor command shall be limited in magnitude to 300 of the motor driver's 400 PWM counts, a duty of 0.75 (dimensionless), the motor library's default, chosen for motor life [Balboa32U4 Arduino library 1.1.2, Balboa32U4Motors.cpp, maxSpeed = 300 and ICR1 = 400; Balboa32U4Motors.h, allowTurbo, "could decrease the lifetime of the motors"].
6. The stall current of each motor at the largest average voltage commanded to it shall not exceed 1.8 A, the motor driver's peak current rating; at the limit of criterion 5 it is 7.2 V × 0.75 (dimensionless) / 4.000 Ω = 1.35 A, where 4.000 Ω is the motor's 6 V over its 1.5 A stall current at 6 V [Texas Instruments DRV8838 datasheet, SLVSBA4F, April 2021, §6.3, and ti.com/product/DRV8838, "1.8-A Maximum Drive Current"; Pololu item #3073, stall current 1.5 A at 6 V; criteria 3 and 5].
7. While an axis holds the camera still at the worst pose of its travel, its motor shall draw no more than 25 % of the motor's stall current at the largest average voltage commanded, which is at most 0.3375 A [Pololu item #3073, "a general recommendation for brushed DC motor operation is 25% or less of the stall current"; criterion 6].
8. The torque on each gearmotor's output shaft, ahead of the 45:21 stage, shall at every instant be less than 0.196 N*m, the maker's 2 kg·cm recommended limit for instantaneous torque [Pololu item #3073, "The recommended upper limit for instantaneous torque is ... 2 kg⋅cm (25 oz⋅in) for all the other gear ratios"].
9. The tilt axis shall carry one Raspberry Pi Camera Module 3 with the standard lens, whose board is 25 × 24 mm and 11.5 mm tall, and whose field of view is 66° horizontally and 41° vertically [Raspberry Pi Ltd, Raspberry Pi Camera Module 3 product brief, published June 2024, pp. 3 and 5, pip.raspberrypi.com/documents/RP-008151-DS-camera-module-3-product-brief.pdf].
10. The head shall be sized for a payload of 0.050 kg on the tilt axis with its centre of mass at most 0.030 m from that axis, an allowance for the camera module, its screws and the part of its ribbon cable that moves with it [UNSOURCED: this brief's choice; the camera module's maker states no mass in its product brief].
11. The camera shall be fixed by its four 2.2 mm mounting holes, 21.0 mm apart along the board's 25 mm side and 12.5 mm apart along its 24 mm side, with M2 screws through clearance holes of the medium series [Raspberry Pi Camera Module 3 product brief, p. 4, physical specification, standard lens, holes of 2.2 mm at 2.0 mm from each side edge of the 25 mm side and 2.0 mm and 14.5 mm from one end, the two pitches derived from those figures; ISO 273:1979, clearance holes for bolts and screws, medium series].
12. The camera's 200 mm ribbon cable shall reach, without being stretched, folded or strained, from the camera to a fixed point on the head's base at every pose of criterion 13 [Raspberry Pi Camera Module 3 product brief, p. 3, ribbon cable length, and p. 5, "Take care not to fold or strain the ribbon cable"].
13. The pan axis shall turn at least 90° each side of its home position, and the tilt axis shall reach at least 30° below level and at least 60° above level [UNSOURCED: this brief's choice of travel].
14. The firmware shall count both edges of both encoder channels, 12 counts per motor revolution, which is 1323 ± 1 counts per output revolution of each axis (1322.9 from the ratio of criterion 1) [Pololu Balboa 32U4 User's Guide, §3.4; criterion 1].
15. After every move, each axis shall come to rest within 0.66° of the angle it was commanded, 1 % of the camera's horizontal field of view of criterion 9 [criterion 9 for the field of view; the 1 % is this brief's choice, UNSOURCED].
16. A commanded step of 90° on the pan axis shall settle within the band of criterion 15 in at most 1.0 s, with an overshoot of at most 2° [UNSOURCED: this brief's choice].
17. Each axis's position loop, sampled at the update rate with its computation and sensor delays, shall have a phase margin of at least 30° [Skogestad and Postlethwaite, Multivariable Feedback Control, 2nd ed., 2005, §2.4.3, "Typically, we require PM larger than 30° or more"].
18. Each axis's position loop shall have an upward gain margin of at least 2 (6 dB) [Skogestad and Postlethwaite, 2nd ed., §2.4.3, "Typically, we require GM > 2"].
19. The firmware shall run the update of both axes at 100 Hz ± 1 %, the rate of the board maker's own control example [Balboa32U4 Arduino library 1.1.2, examples/Balancer/Balance.h, UPDATE_TIME_MS = 10; adopting that rate for this head is this brief's choice].
20. No firmware update shall start more than 1 ms later than its 10 ms schedule, the lateness at which the board maker's control example flags an update as delayed [Balboa32U4 Arduino library 1.1.2, examples/Balancer/Balance.cpp, balanceUpdateDelayed, ms − lastMillis > UPDATE_TIME_MS + 1].
21. The firmware shall drive each motor driver with PWM at 20 kHz ± 1 % with a full scale of 400 ± 0 counts [Balboa32U4 Arduino library 1.1.2, Balboa32U4Motors.cpp, ICR1 = 400, "16MHz / 1 (prescaler) / 2 (phase-correct) / 400 (top) = 20kHz"].
22. The firmware shall turn a motor off once its axis has been commanded at a duty of more than 0.25 (dimensionless) and its encoder has counted no edge for 0.25 s, at most 0.30 s after the last edge it counted, so that a blocked axis is not held stalled [Pololu item #3073, "stalls could damage the motor or gearbox"; the duty and the times are this brief's choice, UNSOURCED].
23. At start-up the firmware shall move each axis towards its home switch, set that axis's zero where the switch operates, and obey no position command for an axis before that axis is homed; it shall stop an axis that is commanded beyond the travel of criterion 13 at the end of that travel [this brief's choice].
24. Each axis shall have one Pololu snap-action switch with a 16.7 mm lever (Pololu item #1402, SPDT) that the moving part of the axis operates at its home position by pressing the lever with at least 0.9 N, the switch's largest operating force [Pololu item #1402, pololu.com/product/1402, "The maximum operating force is 0.9 N"].
25. Each switch shall be wired between ground and one of the board's free I/O pins, read with that pin's internal pull-up, the two pins chosen from pins 0, 1, 5, 12, A0, A2, A3 and A4 [Pololu Balboa 32U4 User's Guide, §3.10, "there are 8 free I/O pins: 0, 1, 5, 12, A0, A2, A3, and A4"].
26. The connection of criteria 24 and 25 shall be drawn as one schematic on one sheet, every part named by its value and, where this brief names one, its part number [Pololu Balboa 32U4 User's Guide, §3.10; Pololu item #1402].
27. The schematic shall pass an electrical rules check with 0 errors, each warning it reports stated with the reason it is left [this brief's choice].
28. A netlist and a parts list giving each part's reference, value and quantity shall be produced from the schematic of criterion 26, and each shall agree with it [this brief's choice].
29. Every part made for the head shall be cut from aluminium alloy 6061-T6 sheet 1.5 mm thick, whose mass is taken at a density of 2.70 g/cm³ [Proto Labs, Aluminum 6061-T651/T6 material data sheet, 2026, "Nominal Density (68ºF/20ºC) 2.70 Mg/m3"; the sheet and its thickness are this brief's choice].
30. Each part made for the head shall be delivered as a STEP file (ISO 10303) in millimetres, the model from which the part is made [this brief's choice].
31. Every part made for the head that is fixed to the kit shall be fixed through holes of the control board as the maker's drill guide gives them, or through holes drilled in the chassis to match the part; no fit to the chassis's own shape is part of this design [Pololu Balboa 32U4 User's Guide, §3.14, control board drill guide bal01a-drill.dxf and the approximate dimensions of the assembled robot; drilling the chassis to match is this brief's choice].
