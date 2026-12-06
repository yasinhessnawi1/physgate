# Small air supply that holds a sealed chamber at a set pressure, on the Balboa 32U4 control board

## Context

The system is a small, battery-powered air supply that inflates a sealed, rigid chamber and holds
the air in it at a set gauge pressure, as a bench supply for a soft pneumatic actuator or a leak
test would. A micro diaphragm pump blows air into the chamber through a tube; a pressure sensor
reads the chamber's pressure; a program switches the pump on when the pressure has fallen below
its band and off when it has reached it, so the pump makes up for the chamber's slow leak.

It is built around one Pololu Balboa 32U4 control board, taken from a kit on hand, with its
ATmega32U4 microcontroller, its two motor drivers, its regulated 5 V supply and its battery
compartment. The pump runs from one of the board's motor channels; the sensor is read on one of
the board's analog inputs. The chamber is let down by hand through a valve, which is not part of
this version. Nothing here moves but the pump's diaphragm.

## Acceptance criteria

1. Air shall be supplied by one KNF UNMP 09 KPDC-M micro diaphragm gas pump in its 6 V DC version, whose flow at atmospheric pressure is 0.8 l/min and whose highest operating pressure is 0.6 bar gauge [KNF, UNMP 09 Series micro diaphragm gas pumps data sheet, performance data and electrical data, knf.com/fileadmin/Local_files/USA/Downloads/OEM_Process_downloads/datasheets/Datasheet_UNMP_09_KNF_USA.pdf.pdf].
2. The pump shall be driven by one of the control board's two DRV8838 motor drivers, and its current, at most 0.16 A, shall not exceed the driver's 1.8 A peak rating [KNF UNMP 09 data sheet, electrical data, Imax 0.16 A for the KPDC-M at 6 V; Texas Instruments DRV8838 datasheet, SLVSBA4F, April 2021, §6.3, ti.com/product/DRV8838].
3. The supply shall run from six AA NiMH cells in the battery compartment, a nominal pack voltage of 7.2 V ± 0 V (6 cells × 1.2 V) [Pololu Balboa 32U4 User's Guide, pololu.com/docs/0J70, §3.6].
4. Every performance criterion of this brief shall be met at the nominal pack voltage of criterion 3, 7.2 V ± 0 V [criterion 3; judging at nominal is this brief's choice].
5. The average voltage across the pump shall not exceed its 6 V rating, so its PWM duty shall be at most 0.833 (dimensionless) at the pack voltage of criterion 3 [KNF UNMP 09 data sheet, electrical data, 6 V; criterion 3].
6. The chamber's gauge pressure shall be read by one NXP MPX5100GP integrated pressure sensor, gauge, from 0 kPa to 100 kPa, supplied from the board's regulated 5 V output within its 4.75 V to 5.25 V range and drawing at most 10 mA [NXP, MPX5100 data sheet, Rev. 14, 12/2018, nxp.com/docs/en/data-sheet/MPX5100.pdf, Table 4, operating characteristics; Pololu Balboa 32U4 User's Guide, §3.6].
7. The sensor shall have the maker's recommended decoupling: 1.0 µF and 0.01 µF between its supply and ground, and 470 pF between its output and ground [NXP MPX5100 data sheet, Rev. 14, Figure 7, recommended power supply decoupling and output filtering].
8. The sensor's output shall connect to the control board's analog input A0 (Arduino pin 18, PF7), and to no other output [Pololu Balboa 32U4 User's Guide, §3.10, "A0 (18/PF7)" among the pins that "can be used as analog inputs"].
9. The pump's highest pressure of 0.6 bar shall be below the sensor's maximum pressure rating of 400 kPa [KNF UNMP 09 data sheet; NXP MPX5100 data sheet, Rev. 14, Table 3, maximum ratings].
10. The chamber shall be rigid and sealed, with an inner volume of 0.50 L ± 5 % [UNSOURCED: this brief's choice].
11. The supply shall hold the chamber's gauge pressure within 40 kPa ± 5 kPa once it has reached that band [UNSOURCED: this brief's choice of set point and band; the band is wider than the sensor's ±2.5 % error over its 4.5 V span, NXP MPX5100 data sheet, Table 4].
12. From 0 kPa gauge, the supply shall bring the chamber into the band of criterion 11 in at most 60 s [UNSOURCED: this brief's choice].
13. With the pump off, the chamber, its tube and its fittings shall lose no more than 5 kPa a minute at the set pressure of criterion 11 [UNSOURCED: this brief's choice].
14. The chamber, its tube and its fittings shall hold the pump's highest pressure of 0.6 bar gauge without leaking more than criterion 13 allows [KNF UNMP 09 data sheet, ultimate pressure 0.6 bar g for the KPDC-M; criterion 13].
15. The firmware shall turn the pump off whenever the reading is above 50 kPa gauge [UNSOURCED: this brief's choice].
16. The firmware shall turn the pump off and keep it off whenever the sensor's output is below 0.088 V or above 4.813 V, the least offset and the greatest full-scale output the sensor gives in range, which a broken or unplugged sensor falls outside [NXP MPX5100 data sheet, Rev. 14, Table 4, minimum pressure offset and full-scale output at 5 V].
17. The firmware shall sample the sensor and decide the pump's state at 100 Hz ± 1 %, and no update shall start more than 1 ms later than its 10 ms schedule [Balboa32U4 Arduino library 1.1.2, examples/Balancer/Balance.h, UPDATE_TIME_MS = 10, and Balance.cpp, balanceUpdateDelayed; adopting them here is this brief's choice].
18. The circuit of criteria 2, 6, 7 and 8 shall be drawn as one schematic on one sheet, every part named by its value and, where this brief names one, its part number [this brief's choice].
19. The schematic shall pass an electrical rules check with 0 errors, each warning it reports stated with the reason it is left [this brief's choice].
20. A netlist and a parts list giving each part's reference, value and quantity shall be produced from the schematic of criterion 18, and each shall agree with it [this brief's choice].
