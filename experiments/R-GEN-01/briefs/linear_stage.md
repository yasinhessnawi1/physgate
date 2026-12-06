# Single-axis motorised camera slider on the Balboa 32U4 control board

## Context

The system is a motorised slider that carries a small camera along a straight, level rail, for
time-lapse pictures and slow moving shots on a desk or a shelf. It moves the camera at a steady,
slow speed between two points, or to a position it is given, and holds it there.

It is built from parts on hand: one Pololu Balboa 32U4 kit (its chassis, its control board with
the ATmega32U4 microcontroller, two motor drivers and two encoders, its battery compartment and
its plastic gear stages), one micro metal gearmotor, and a camera module. The kit is used as a
drive unit and not as a balancing robot. One of the board's motor channels drives the carriage;
the other is unused. The motor sits where the kit seats it, under the control board, because its
encoder is a magnetic disc on the motor's rear shaft read by Hall sensors on the board. How the
motor's turning becomes the carriage's travel is the design's.

The camera's own electronics and the computer that reads its pictures are outside this brief: the
camera's ribbon cable leaves the carriage to that computer. The carriage finds a home position at
start-up from a switch at one end of the rail, because the encoder counts only changes of
position.

## Acceptance criteria

1. The carriage shall be driven by one 50:1 Micro Metal Gearmotor HPCB 6V with extended motor shaft, gear ratio 51.45 ± 0.5 % (dimensionless), seated in the kit's chassis under the control board so that its encoder disc turns over the board's Hall sensors [Pololu item #3073, pololu.com/product/3073, gear ratio (32×33×35×38)/(15×14×13×10) ≈ 51.45:1; Pololu Balboa 32U4 User's Guide, pololu.com/docs/0J70, §3.4].
2. The slider shall run from six AA NiMH cells in the kit's battery compartment, a nominal pack voltage of 7.2 V ± 0 V (6 cells × 1.2 V) [Pololu Balboa 32U4 User's Guide, §3.6].
3. Every performance criterion of this brief shall be met at the nominal pack voltage of criterion 2, 7.2 V ± 0 V [criterion 2; judging at nominal is this brief's choice].
4. The motor command shall be limited in magnitude to 300 of the motor driver's 400 PWM counts, a duty of 0.75 (dimensionless), the motor library's default, chosen for motor life [Balboa32U4 Arduino library 1.1.2, Balboa32U4Motors.cpp, maxSpeed = 300 and ICR1 = 400; Balboa32U4Motors.h, allowTurbo].
5. The stall current of the motor at the largest average voltage commanded to it shall not exceed 1.8 A, the motor driver's peak current rating [Texas Instruments DRV8838 datasheet, SLVSBA4F, April 2021, §6.3, ti.com/product/DRV8838; Pololu item #3073, stall current 1.5 A at 6 V].
6. While the carriage moves at any steady speed of criterion 10, the motor shall draw no more than 25 % of its stall current at the largest average voltage commanded [Pololu item #3073, "a general recommendation for brushed DC motor operation is 25% or less of the stall current"].
7. The torque on the gearmotor's output shaft shall at every instant be less than 0.196 N*m, the maker's 2 kg·cm limit for instantaneous torque [Pololu item #3073, "The recommended upper limit for instantaneous torque is ... 2 kg⋅cm (25 oz⋅in) for all the other gear ratios"].
8. The carriage shall carry one Raspberry Pi Camera Module 3 with the standard lens, whose board is 25 × 24 mm and 11.5 mm tall, held by its four 2.2 mm mounting holes, 21.0 mm apart along the board's 25 mm side and 12.5 mm apart along its 24 mm side [Raspberry Pi Ltd, Raspberry Pi Camera Module 3 product brief, published June 2024, pp. 3 and 4, pip.raspberrypi.com/documents/RP-008151-DS-camera-module-3-product-brief.pdf; the two hole pitches derived from the drawing's 2.0 mm edge distances and 14.5 mm hole height].
9. The carriage shall travel at least 0.300 m along a level rail, with a payload of 0.050 kg on it, an allowance for the camera module, its screws and the part of its ribbon cable that moves with it [UNSOURCED: this brief's choice; the camera module's maker states no mass].
10. The carriage shall move at any steady speed it is given from 1.0 mm/s to 20.0 mm/s, each held within 5 % of the speed given over every 10.0 mm of travel [UNSOURCED: this brief's choice].
11. The firmware shall count both edges of both encoder channels, 12 counts per motor revolution, and the transmission shall give at least 10 counts per millimetre of carriage travel [Pololu Balboa 32U4 User's Guide, §3.4, for the 12 counts; the 10 counts per millimetre is this brief's choice, UNSOURCED].
12. Sent to a position, the carriage shall come to rest within 0.20 mm of it [UNSOURCED: this brief's choice].
13. The carriage's speed and position loop, sampled at the update rate with its computation and sensor delays, shall have a phase margin of at least 30° and an upward gain margin of at least 2 (6 dB) [Skogestad and Postlethwaite, Multivariable Feedback Control, 2nd ed., 2005, §2.4.3, "Typically, we require PM larger than 30° or more" and "Typically, we require GM > 2"].
14. The firmware shall run its update at 100 Hz ± 1 %, and no update shall start more than 1 ms later than its 10 ms schedule [Balboa32U4 Arduino library 1.1.2, examples/Balancer/Balance.h, UPDATE_TIME_MS = 10, and Balance.cpp, balanceUpdateDelayed; adopting them here is this brief's choice].
15. The firmware shall drive the motor driver with PWM at 20 kHz ± 1 % with a full scale of 400 ± 0 counts [Balboa32U4 Arduino library 1.1.2, Balboa32U4Motors.cpp, ICR1 = 400].
16. The firmware shall turn the motor off once it has been commanded at a duty of more than 0.25 (dimensionless) and the encoder has counted no edge for 0.25 s, at most 0.30 s after the last edge it counted [Pololu item #3073, "stalls could damage the motor or gearbox"; the duty and the times are this brief's choice, UNSOURCED].
17. The rail shall have one Pololu snap-action switch with a 16.7 mm lever (Pololu item #1402, SPDT) at each end, operated by the carriage with at least 0.9 N, the switch's largest operating force; the firmware shall home on one of them at start-up and stop the motor when either operates [Pololu item #1402, pololu.com/product/1402, "The maximum operating force is 0.9 N"].
18. Each switch shall be wired between ground and one of the board's free I/O pins, read with that pin's internal pull-up, drawn as one schematic on one sheet with every part named by its value and part number, which passes an electrical rules check with 0 errors [Pololu Balboa 32U4 User's Guide, §3.10, free I/O pins 0, 1, 5, 12, A0, A2, A3 and A4; the schematic and its check are this brief's choice].
19. Every plate part made for the slider shall be cut from aluminium alloy 6061-T6 sheet, whose mass is taken at a density of 2.70 g/cm³, and delivered as a STEP file (ISO 10303) in millimetres [Proto Labs, Aluminum 6061-T651/T6 material data sheet, 2026, "Nominal Density (68ºF/20ºC) 2.70 Mg/m3"; the STEP delivery is this brief's choice].
