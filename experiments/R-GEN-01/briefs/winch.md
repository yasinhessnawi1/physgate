# Battery-powered hand-held-switch hoist for light loads

## Context

The system is a small electric hoist that lifts and lowers a light load on a steel wire rope, for example a
box of parts or a plant pot raised to a shelf or a ceiling hook in a workshop. It hangs from a
fixed beam or hook above the load, and a person stands beside it and works it.

A geared DC motor turns a drum that winds the steel wire rope. A textile rope is not used: under
the Machinery Directive, Annex I, §4.1.2.5(c), a textile rope would need a working coefficient of
7 instead of the 5 that §4.1.2.4 sets for this rope and its endings. The person moves the load with one switch:
held one way it lifts, held the other way it lowers, and let go it stops. The motor is switched
directly by that switch from a pack of rechargeable cells; the hoist has no microcontroller, no
sensor and no program. The load stays where it is when the switch is let go and the motor is
unpowered.

The hoist is used indoors, by a person who can see the load, and nobody stands beneath the load.
It is not a lifting device for people.

## Acceptance criteria

1. The drum shall be driven by one Pololu 131:1 Metal Gearmotor 37Dx57L mm 12V with helical pinion, a gear ratio of 131.25 ± 0.5 % (dimensionless) [Pololu item #4746, pololu.com/product/4746, gear ratio (25×30×30×28×30)/(10×10×10×12×12) = 131.25:1].
2. The hoist shall run from ten AA NiMH cells, a nominal pack voltage of 12.0 V ± 0 V (10 cells × 1.2 V), the motor's nominal voltage [Pololu Balboa 32U4 User's Guide, pololu.com/docs/0J70, §3.6, "1.2 V per cell"; Pololu item #4746, 12 V; ten cells is this brief's choice].
3. Every performance criterion of this brief shall be met at the nominal pack voltage of criterion 2, 12.0 V ± 0 V [criterion 2; judging at nominal is this brief's choice].
4. The hoist shall lift and lower a working load of 1.0 kg [UNSOURCED: this brief's choice].
5. The hoist shall lift the working load through a height of at least 1.0 m [UNSOURCED: this brief's choice].
6. The hoist shall lift the working load at a steady speed of at least 0.05 m/s [UNSOURCED: this brief's choice; the gearmotor's no-load speed is 76 rpm at 12 V, Pololu item #4746].
7. While the hoist lifts the working load at steady speed, the torque on the gearmotor's output shaft shall not exceed 0.981 N*m, the maker's 10 kg·cm limit for continuously applied loads [Pololu item #4746, "The recommended upper limit for continuously applied loads is 10 kg-cm (150 oz-in)"].
8. The torque on the gearmotor's output shaft shall at every instant, starting and stopping included and at the dynamic test load of criterion 15, be at most 2.45 N*m, the maker's 25 kg·cm limit for instantaneous torque [Pololu item #4746, "the recommended upper limit for instantaneous torque is 25 kg-cm (350 oz-in)"].
9. While the hoist lifts the working load at steady speed, the motor shall draw no more than 25 % of its 5.5 A stall current at 12 V, which is at most 1.375 A [Pololu item #4746, stall current 5.5 A at 12 V, and "a general recommendation for brushed DC motor operation is 25% or less of the stall current"].
10. The motor shall run only while a person holds the switch, lifting when it is held one way and lowering when it is held the other way, and shall stop when the switch is let go [Directive 2006/42/EC, consolidated text of 26.07.2019, legislation.gov.uk/eudr/2006/42/pdfs/eudr_20060042_2019-07-26_en.pdf, Annex I, §4.2.1, "Hold-to-run control devices must be used to control the movements of the machinery or its equipment"].
11. With the switch let go and the motor unpowered, the hoist shall hold the working load at any height of its lift, with no part of the rope paying out [UNSOURCED: this brief's choice].
12. The rope shall be a steel wire rope, which with its end fittings shall have a minimum breaking force of at least 5 (dimensionless) times the working load's weight, at least 49.1 N, and no splice other than at its ends [Directive 2006/42/EC, consolidated text of 26.07.2019, legislation.gov.uk/eudr/2006/42/pdfs/eudr_20060042_2019-07-26_en.pdf, Annex I, §4.1.2.4, "Complete ropes and their endings must have a working coefficient chosen in such a way as to guarantee an adequate level of safety. As a general rule, this coefficient is equal to 5", and "Ropes used directly for lifting or supporting the load must not include any splicing other than at their ends"; criterion 4; 3rd CGPM (1901), Declaration 2, standard acceleration of gravity 980.665 cm/s², bipm.org/committees/cg/cgpm/3-1901/resolution-2].
13. The drum's diameter shall be commensurate with the size of the rope, stated with the rope maker's figure it is chosen against [Directive 2006/42/EC, consolidated text of 26.07.2019, legislation.gov.uk/eudr/2006/42/pdfs/eudr_20060042_2019-07-26_en.pdf, Annex I, §4.1.2.4, "Pulleys, drums and wheels must have a diameter commensurate with the size of the ropes"].
14. The hoist, its drum, its frame and the part that hangs it from the beam shall hold a static load of 1.25 (dimensionless) times the working load without permanent deformation [Directive 2006/42/EC, consolidated text of 26.07.2019, legislation.gov.uk/eudr/2006/42/pdfs/eudr_20060042_2019-07-26_en.pdf, Annex I, §4.1.2.3, static test coefficient 1.25 for machinery that is not manually operated].
15. The hoist shall lift and lower 1.1 (dimensionless) times the working load at the nominal pack voltage of criterion 2 [Directive 2006/42/EC, consolidated text of 26.07.2019, legislation.gov.uk/eudr/2006/42/pdfs/eudr_20060042_2019-07-26_en.pdf, Annex I, §4.1.2.3, dynamic test coefficient, "as a general rule, equal to 1,1"].
16. Every switch contact, connector and conductor that carries the motor current shall be rated for at least 5.5 A, the motor's stall current at 12 V [Pololu item #4746, stall current 5.5 A at 12 V].
17. A fuse in the pack's positive lead shall open before the current any conductor of criterion 16 carries exceeds its rating, stated with the fuse maker's figures [this brief's choice].
18. The circuit of criteria 10, 16 and 17 shall be drawn as one schematic on one sheet, every part named by its value and its part number [this brief's choice].
19. The schematic shall pass an electrical rules check with 0 errors, each warning it reports stated with the reason it is left [this brief's choice].
20. A netlist and a parts list giving each part's reference, value and quantity shall be produced from the schematic of criterion 18, and each shall agree with it [this brief's choice].
21. Every plate part made for the hoist shall be cut from aluminium alloy 6061-T6 sheet, whose mass is taken at a density of 2.70 g/cm³ [Proto Labs, Aluminum 6061-T651/T6 material data sheet, 2026, "Nominal Density (68ºF/20ºC) 2.70 Mg/m3"].
22. Each part made for the hoist shall be delivered as a STEP file (ISO 10303) in millimetres, the model from which the part is made [this brief's choice].
