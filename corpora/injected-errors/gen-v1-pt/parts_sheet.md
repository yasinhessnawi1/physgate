**Stand-in design, not the reference solution. Head: a two-axis pan-tilt camera head built from the Pololu Balboa 32U4 Control Board (item #3576), two 50:1 Micro Metal Gearmotors HPCB 6V with Extended Motor Shaft (#3073), AA NiMH cells (#1003), a Raspberry Pi Camera Module 3, a goBILDA 1120 Series U-Channel as the tilt yoke and a goBILDA 1123 Series Pattern Plate as the pan base.**

# Parts sheet, pan-tilt head stand-in (first pass, 05.12.2026)

Parts choice: the board, its two on-board motor drivers, the gearmotors and the cells are the Balboa kit's, so their rows are copied unchanged from the Balboa sheet, with that sheet's sources; each of those sources was fetched again on 06.12.2026 and still states the copied value, so those rows carry that date. The camera is a Raspberry Pi Camera Module because Raspberry Pi publishes its mass and a dimensioned drawing. The yoke and the pan base are goBILDA aluminium channel and plate, because goBILDA publishes the weight of every piece and drawings of its hole pattern, so the yoke's and the base's masses are published figures and need no arithmetic. The motors fasten with Pololu's own micro gearmotor brackets and drive the yoke and base through Pololu's 3 mm shaft hubs. The reference head for the design givens is the ServoCity SPT200, a small pan and tilt kit for cameras whose maker states its payload. The givens the brief asks for all sit in the Design givens table (section 12): the reference head's payload from the reference head, and the camera's mass, the yoke's and the base's masses and the dimensions that place the camera and the tilt motor relative to the axes from the makers' own documents for those parts.

Conventions: a count a source states is a row of its own, in the unit "count". Every row has an id made of R, the section number and a two-digit row number. Values are copied verbatim with the source's own unit. Values from drawings, charts and pictures were read from the rendered page or picture, which is cited. A number no source states is not on this sheet. All sources were retrieved on 06.12.2026; rows copied from the Balboa sheet were checked against their sources again that day.

Source keys (full URLs are in every row):
- Balboa kit spec tab: https://www.pololu.com/product/3575/specs
- Balboa user's guide: https://www.pololu.com/docs/0J70/all
- Micro metal gearmotor datasheet: https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf
- Camera Module 3 product brief: https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf
- Raspberry Pi camera hardware specifications (documentation source): https://raw.githubusercontent.com/raspberrypi/documentation/master/documentation/asciidoc/accessories/camera/hardware-specification.adoc
- goBILDA product pages: https://www.gobilda.com/
- Reference head: https://www.servocity.com/spt200/

## 1. Motor with gearbox: 50:1 Micro Metal Gearmotor HPCB 6V with Extended Motor Shaft (Pololu #3073), qty 2 (one per axis)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R1.01 | rated voltage | 6 | V | https://www.pololu.com/product/3073 | 06.12.2026 | "Rated Voltage" column, HPCB 6V comparison table on product description |
| R1.02 | rated voltage | 6 | V | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | Pololu Micro Metal Gearmotors datasheet Rev 6.2 (February 2026), p. 4, "Rated Voltage", HPCB 6V |
| R1.03 | stall current @ 6V | 1.5 | A | https://www.pololu.com/product/3073/specs | 06.12.2026 | spec tab |
| R1.04 | stall current | 1.5 | A | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 4, "Stall Extrapolation", HPCB 6V, a table cell shared by all HPCB 6V ratios in the text extraction |
| R1.05 | no-load current @ 6V | 0.15 | A | https://www.pololu.com/product/3073/specs | 06.12.2026 | footnote: "Typical, ±50%; no-load current depends on internal friction, which is affected by many factors, including ambient temperature and duration of motor operation." |
| R1.06 | no-load current | 150 | mA | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 4, column header "mA (±50%)"; the text extraction shows one cell shared by the 10:1 to 1000:1 HPCB 6V rows |
| R1.07 | stall torque @ 6V | 0.74 | kg·cm | https://www.pololu.com/product/3073/specs | 06.12.2026 | spec tab |
| R1.08 | extrapolated stall torque | 0.74 | kg⋅cm | https://www.pololu.com/product/3073 | 06.12.2026 | comparison table; the same row gives 10 oz⋅in |
| R1.09 | stall torque (extrapolation) | 7.4 | kg⋅mm | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 4, row for items 3063, 3073, 5186, 5187 |
| R1.10 | no-load speed @ 6V | 650 | rpm | https://www.pololu.com/product/3073/specs | 06.12.2026 | footnote: "Typical; ±20%." |
| R1.11 | no-load speed | 650 | RPM | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 4, column header "RPM (±20%)" |
| R1.12 | gear ratio | 51.45:1 | ratio | https://www.pololu.com/product/3073/specs | 06.12.2026 | spec tab |
| R1.13 | gear ratio (exact) | 32 × 33 × 35 × 38 / 15 × 14 × 13 × 10 ≈ 51.4462: 1 | ratio | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 3, "Gearbox options" |
| R1.14 | gear ratio | 51.45:1 | ratio | https://www.pololu.com/docs/0J70/all | 06.12.2026 | user's guide: "50:1 motors (which have gear ratios more accurately specified as 51.45:1)" |
| R1.15 | max output power @ 6V | 1.2 | W | https://www.pololu.com/product/3073/specs | 06.12.2026 | the datasheet (p. 4) also gives 1.2 W |
| R1.16 | max efficiency @ 6V | 32 | % | https://www.pololu.com/product/3073/specs | 06.12.2026 | the datasheet (p. 4) also gives 32 % |
| R1.17 | speed at max efficiency | 490 | rpm | https://www.pololu.com/product/3073/specs | 06.12.2026 | the datasheet (p. 4) also gives 490 RPM |
| R1.18 | torque at max efficiency | 0.16 | kg·cm | https://www.pololu.com/product/3073/specs | 06.12.2026 | the datasheet (p. 4) gives 1.6 kg⋅mm |
| R1.19 | current at max efficiency | 0.42 | A | https://www.pololu.com/product/3073/specs | 06.12.2026 | the datasheet (p. 4) also gives 0.42 A |
| R1.20 | output power at max efficiency | 0.80 | W | https://www.pololu.com/product/3073/specs | 06.12.2026 | the datasheet (p. 4) also gives 0.80 W |
| R1.21 | mass (weight) | 9.5 | g | https://www.pololu.com/product/3073/specs | 06.12.2026 | per motor |
| R1.22 | dimensions (size) | 10 × 12 × 25 | mm | https://www.pololu.com/product/3073/specs | 06.12.2026 | footnote: "Output shafts add 15 mm to the 26 mm length. See dimension diagram for details." |
| R1.23 | shaft diameter | 3 | mm | https://www.pololu.com/product/3073/specs | 06.12.2026 | "D shaft" |
| R1.24 | motor type | 1.5A stall @ 6V (HPCB 6V - carbon brush) | text | https://www.pololu.com/product/3073/specs | 06.12.2026 | encoder: "encoder-compatible (extended motor shaft)" |
| R1.25 | gearbox face width (end view) | 12.0 | mm | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 7 drawing "Micro Metal Gearmotors with carbon brushes (HPCB) and no encoder" (drawing date 02 April 2024), read from the rendered page; [0.47] in |
| R1.26 | gearbox face height (end view) | 10.0 | mm | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 7 drawing, end view; [0.39] in |
| R1.27 | gearbox length L, all gear ratios other than 1000:1 | 9 | mm | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 7 drawing table: "All others 9 mm [0.35 in]" |
| R1.28 | overall length maximum OL, all gear ratios other than 1000:1 | 25.6 | mm | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 7 drawing table: "All others ... 25.6 mm [1.01 in]" |
| R1.29 | motor can length | 15.4 | mm | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 7 drawing, side view; [0.61] in |
| R1.30 | output shaft length beyond the gearbox face | 10 | mm | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 7 drawing, side view; [0.4] in |
| R1.31 | output shaft diameter | 3.0 | mm | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 7 drawing, side view, ø3.0 [0.12]; D shaft |
| R1.32 | rear (extended) motor shaft length | 5 | mm | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 7 drawing, side view; note 2: "The dashed line indicates the location of the Rear motor Shaft which is present on "Extended Motor Shaft" versions." |
| R1.33 | tilt and pan motor placement: horizontal distance from the output shaft axis (the axis of rotation) to each of the two M1.6 mounting holes on the gearbox face | 4.5 | mm | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | p. 7 drawing, end view, "2×M1.6", 4.5 [0.18] each side |

## 1a. Alternative gearmotors the Balboa kit page recommends (Pololu #3072, #3074)

The p. 7 dimension drawing above applies to these two as well ("All others" in its gear-ratio table).

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R1a.01 | 30:1 HPCB 6V gear ratio | 29.86:1 | ratio | https://www.pololu.com/product/3072/specs | 06.12.2026 | |
| R1a.02 | 30:1 no-load speed @ 6V | 1100 | rpm | https://www.pololu.com/product/3072/specs | 06.12.2026 | "Typical; ±20%." |
| R1a.03 | 30:1 no-load current @ 6V | 0.15 | A | https://www.pololu.com/product/3072/specs | 06.12.2026 | "Typical, ±50%" |
| R1a.04 | 30:1 stall current @ 6V | 1.5 | A | https://www.pololu.com/product/3072/specs | 06.12.2026 | |
| R1a.05 | 30:1 stall torque @ 6V | 0.45 | kg·cm | https://www.pololu.com/product/3072/specs | 06.12.2026 | |
| R1a.06 | 30:1 max output power @ 6V | 1.2 | W | https://www.pololu.com/product/3072/specs | 06.12.2026 | |
| R1a.07 | 30:1 weight | 9.5 | g | https://www.pololu.com/product/3072/specs | 06.12.2026 | |
| R1a.08 | 30:1 size | 10 × 12 × 25 | mm | https://www.pololu.com/product/3072/specs | 06.12.2026 | same shaft note as #3073 |
| R1a.09 | 75:1 HPCB 6V gear ratio | 75.81:1 | ratio | https://www.pololu.com/product/3074/specs | 06.12.2026 | |
| R1a.10 | 75:1 no-load speed @ 6V | 430 | rpm | https://www.pololu.com/product/3074/specs | 06.12.2026 | "Typical; ±20%." |
| R1a.11 | 75:1 no-load current @ 6V | 0.15 | A | https://www.pololu.com/product/3074/specs | 06.12.2026 | "Typical, ±50%" |
| R1a.12 | 75:1 stall current @ 6V | 1.5 | A | https://www.pololu.com/product/3074/specs | 06.12.2026 | |
| R1a.13 | 75:1 stall torque @ 6V | 1.1 | kg·cm | https://www.pololu.com/product/3074/specs | 06.12.2026 | |
| R1a.14 | 75:1 max output power @ 6V | 1.3 | W | https://www.pololu.com/product/3074/specs | 06.12.2026 | |
| R1a.15 | 75:1 weight | 9.5 | g | https://www.pololu.com/product/3074/specs | 06.12.2026 | |
| R1a.16 | 75:1 size | 10 × 12 × 25 | mm | https://www.pololu.com/product/3074/specs | 06.12.2026 | same shaft note as #3073 |

## 2. Encoder (magnetic disc on motor extended shaft + Hall sensors on the control board), qty 2

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R2.01 | counts per revolution | 12 | counts per revolution of the motor shaft | https://www.pololu.com/docs/0J70/all | 06.12.2026 | "when counting both edges of both channels" |
| R2.02 | encoder disc resolution | 12 | CPR | https://www.pololu.com/docs/0J70/all | 06.12.2026 | kit contents: "two magnetic encoder discs (12 CPR)" |
| R2.03 | sensor type | Hall effect sensor ICs in SOT-23 packages, e.g. AH1751 | text | https://www.pololu.com/file/0J1267/balboa-32u4-control-board-schematic.pdf | 06.12.2026 | schematic note |
| R2.04 | number of encoder discs | 2 | count | https://www.pololu.com/docs/0J70/all | 06.12.2026 | kit contents: "two magnetic encoder discs (12 CPR)" |

## 3. Motor driver: Texas Instruments DRV8838 (on Balboa 32U4 control board), qty 2 (one per axis)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R3.01 | part identity | Two on-board Texas Instruments DRV8838 motor drivers | text | https://www.pololu.com/docs/0J70/all | 06.12.2026 | also shown twice on the schematic |
| R3.02 | board maximum input voltage | 10.8 | V | https://www.pololu.com/docs/0J70/all | 06.12.2026 | "the maximum voltage for the board is still limited to 10.8 V by the DRV8838 motor driver" |
| R3.03 | motor supply voltage VM (recommended) | 0 to 11 | V | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | TI SLVSBA4F (rev. April 2021), 6.3 Recommended Operating Conditions |
| R3.04 | motor supply voltage VM (absolute max) | –0.3 to 12 | V | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | 6.1 Absolute Maximum Ratings |
| R3.05 | logic supply voltage VCC | 1.8 to 7 | V | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | 6.3 |
| R3.06 | peak output current (IOUT motor peak current) | 0 to 1.8 | A | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | 6.3; Features: "1.8-A Maximum Drive Current" |
| R3.07 | peak drive current (absolute max) | Internally limited | A | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | 6.1 |
| R3.08 | overcurrent protection trip level IOCP | 1.9 (min), 3.5 (max) | A | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | 6.5 |
| R3.09 | HS + LS FET on-resistance rDS(on) | 280 (typ), 330 (max) | mΩ | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | VM = 5 V; VCC = 3 V; IO = 800 mA; TJ = 25°C |
| R3.10 | operating virtual junction temperature TJ | –40 to 150 | °C | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | 6.1 |
| R3.11 | operating ambient temperature TA | –40 to 85 | °C | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | 6.3 |
| R3.12 | thermal shutdown temperature TTSD | 150 (min), 160 (typ), 180 (max) | °C | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | die temperature TJ |
| R3.13 | RθJA junction-to-ambient | 60.9 | °C/W | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | DSG (WSON) 8 pins |
| R3.14 | RθJC(top) | 71.4 | °C/W | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | |
| R3.15 | RθJC(bot) | 9.8 | °C/W | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | |
| R3.16 | RθJB junction-to-board | 32.2 | °C/W | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | |
| R3.17 | ψJT / ψJB | 1.6 / 32.8 | °C/W | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | |
| R3.18 | externally applied PWM frequency | 0 to 250 | kHz | https://www.ti.com/lit/ds/symlink/drv8838.pdf | 06.12.2026 | 6.3 |
| R3.19 | number of motor drivers | 2 | count | https://www.pololu.com/docs/0J70/all | 06.12.2026 | "Two on-board Texas Instruments DRV8838 motor drivers power the Balboa's two micro metal gearmotors" |

## 4. Cells: the Balboa kit's six-AA pack (Pololu #1003 cells)

The Balboa rows on the pack (its six-AA compartment) are kept because the control board is built for that pack.

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R4.01 | cell count | six AA batteries | cells | https://www.pololu.com/docs/0J70/all | 06.12.2026 | "Balboa chassis's six-AA battery compartment"; the kit page says "Balboa runs on six AA batteries (not included)" |
| R4.02 | battery holder configurations | four or six AA | cells | https://www.pololu.com/product/3573 | 06.12.2026 | chassis page: "can be configured for four or six AA batteries" |
| R4.03 | pack nominal voltage (NiMH) | 7.2 | V | https://www.pololu.com/docs/0J70/all | 06.12.2026 | "nominal voltage of 7.2 V (1.2 V per cell)" |
| R4.04 | pack nominal voltage (alkaline) | 9 | V | https://www.pololu.com/docs/0J70/all | 06.12.2026 | "alkaline cells, which would nominally give you 9 V" |
| R4.10 | number of cells in the pack | 6 | count | https://www.pololu.com/product/3575 | 06.12.2026 | "Balboa runs on six AA batteries (not included)"; the user's guide also says "six AA batteries" |

## 4a. Alternative cells: Panasonic eneloop AA NiMH (BK-3MCC)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R4a.01 | BK-3MCC minimum capacity | 1900 | mAh | https://farnell.com/datasheets/3684493.pdf | 06.12.2026 | Panasonic "Cell Type BK-3MCC" specification sheet; SOURCE CAVEAT: third-party copy hosted by Farnell; panasonic.com returned Access Denied to a scripted fetch on 05.12.2026; footnote 1: "Single cell capacity under the following condition. Charge: 190 mA x 16h, Discharge: 380 mA (E.V = 1.0V at 25deg. C)" |
| R4a.02 | BK-3MCC nominal voltage | 1.2 | V | https://farnell.com/datasheets/3684493.pdf | 06.12.2026 | Panasonic "Cell Type BK-3MCC" specification sheet; SOURCE CAVEAT: third-party copy hosted by Farnell; panasonic.com returned Access Denied to a scripted fetch on 05.12.2026 |
| R4a.03 | BK-3MCC fast charge current, maximum | 1900 | mA | https://farnell.com/datasheets/3684493.pdf | 06.12.2026 | Panasonic "Cell Type BK-3MCC" specification sheet; SOURCE CAVEAT: third-party copy hosted by Farnell; panasonic.com returned Access Denied to a scripted fetch on 05.12.2026; "Charging Current x Time, Fast Charge: Max.1900mA" |
| R4a.04 | BK-3MCC internal impedance | 25 | mΩ | https://farnell.com/datasheets/3684493.pdf | 06.12.2026 | Panasonic "Cell Type BK-3MCC" specification sheet; SOURCE CAVEAT: third-party copy hosted by Farnell; panasonic.com returned Access Denied to a scripted fetch on 05.12.2026; "Approx. 25m Ω (at 1000Hz)", after discharge to E.V.=1.0V |
| R4a.05 | BK-3MCC weight | 27 | g | https://farnell.com/datasheets/3684493.pdf | 06.12.2026 | Panasonic "Cell Type BK-3MCC" specification sheet; SOURCE CAVEAT: third-party copy hosted by Farnell; panasonic.com returned Access Denied to a scripted fetch on 05.12.2026; "Approx.27g", with label |
| R4a.06 | BK-3MCC diameter | 14.35 | mm | https://farnell.com/datasheets/3684493.pdf | 06.12.2026 | Panasonic "Cell Type BK-3MCC" specification sheet; SOURCE CAVEAT: third-party copy hosted by Farnell; panasonic.com returned Access Denied to a scripted fetch on 05.12.2026; "14.35(D) x 50.4(H) mm", with label |
| R4a.07 | BK-3MCC height | 50.4 | mm | https://farnell.com/datasheets/3684493.pdf | 06.12.2026 | Panasonic "Cell Type BK-3MCC" specification sheet; SOURCE CAVEAT: third-party copy hosted by Farnell; panasonic.com returned Access Denied to a scripted fetch on 05.12.2026; "14.35(D) x 50.4(H) mm", with label |
| R4a.08 | BK-3MCC discharge ambient temperature | -5°C - 50°C | °C | https://farnell.com/datasheets/3684493.pdf | 06.12.2026 | Panasonic "Cell Type BK-3MCC" specification sheet; SOURCE CAVEAT: third-party copy hosted by Farnell; panasonic.com returned Access Denied to a scripted fetch on 05.12.2026 |

## 5. Voltage regulator, 5 V: MPS MP4423H switching buck converter (on control board), qty 1

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R5.01 | part identity | MP4423H switching buck converter | text | https://www.pololu.com/docs/0J70/all | 06.12.2026 | also on the schematic |
| R5.02 | output voltage | 5 | V | https://www.pololu.com/docs/0J70/all | 06.12.2026 | "The battery voltage is regulated to 5 V" |
| R5.03 | max output current (kit) | up to 2 A continuously | A | https://www.pololu.com/product/3575 | 06.12.2026 | the guide says: "Under typical conditions, up to 2 A of current is available from the VREG output" |
| R5.04 | input range (kit statement) | up to 36 | V | https://www.pololu.com/docs/0J70/all | 06.12.2026 | "the regulator itself works with input voltages up to 36 V, the motor drivers limit the control board's maximum input voltage to 10.8 V" |
| R5.05 | continuous operating input range | 4V to 36V | V | https://xonstorage.z8.web.core.windows.net/pdf/monolithicpowersystems_mp4423hgqz_apr22_xonlink.pdf | 06.12.2026 | MPS MP4423H datasheet Rev. 1.0, 8/18/2014. SOURCE CAVEAT: third-party copy (XON mirror) of MPS's datasheet Rev. 1.0, 8/18/2014; the file (sha256 f6f5f75efcc69ee585cdf04c176b3f1abf68c335a55db19accc961bbbe480053, 19 pages) holds MPS's 18 pages and one appended XON page; monolithicpower.com returned a client challenge from two networks on 27.09.2026; the mirror file's sha256 was checked again on 05.12.2026 and matches |
| R5.06 | VIN absolute max | -0.3V to 40V | V | same mirror URL as above | 06.12.2026 | third-party copy, mirror caveat as above |
| R5.07 | continuous output current (datasheet) | 3A | A | same mirror URL as above | 06.12.2026 | "3A continuous output current"; third-party copy, mirror caveat as above |
| R5.08 | current limit ILIMIT | 3.2 (min), 4.4 (typ), 5.5 (max) | A | same mirror URL as above | 06.12.2026 | "Under 40% Duty Cycle"; third-party copy, mirror caveat as above |
| R5.09 | quiescent current IQ | 0.5 (typ), 0.7 (max) | mA | same mirror URL as above | 06.12.2026 | VEN = 2V, VFB = 1V, VIN = 12V; third-party copy, mirror caveat as above |
| R5.10 | shutdown supply current ISHDN | 8 | μA | same mirror URL as above | 06.12.2026 | VEN = 0V; third-party copy, mirror caveat as above |
| R5.11 | switching frequency | 320 (min), 410 (typ), 500 (max) | kHz | same mirror URL as above | 06.12.2026 | third-party copy, mirror caveat as above |
| R5.12 | operating junction temp | -40°C to +125°C | °C | same mirror URL as above | 06.12.2026 | junction temperature (abs. max) 150°C; third-party copy, mirror caveat as above |
| R5.13 | thermal resistance θJA / θJC | 55 / 13 | °C/W | same mirror URL as above | 06.12.2026 | QFN-8 (3mmx3mm), "Measured on JESD51-7, 4-layer PCB"; third-party copy, mirror caveat as above |

## 6. Microcontroller board: Balboa 32U4 Control Board (Pololu #3576) with Microchip ATmega32U4, qty 1

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R6.01 | microcontroller | ATmega32U4 AVR microcontroller | text | https://www.pololu.com/docs/0J70/all | 06.12.2026 | |
| R6.02 | clock | 16 | MHz | https://www.pololu.com/docs/0J70/all | 06.12.2026 | "clocked by a precision 16 MHz crystal oscillator" |
| R6.03 | MCU logic supply on board | 5 | V | https://www.pololu.com/docs/0J70/all | 06.12.2026 | "the ATmega32U4, operating at 5 V" |
| R6.04 | board max input voltage | 10.8 | V | https://www.pololu.com/docs/0J70/all | 06.12.2026 | limited by the DRV8838 |
| R6.05 | MCU operating voltage | 2.7 - 5.5V | V | https://ww1.microchip.com/downloads/en/DeviceDoc/Atmel-7766-8-bit-AVR-ATmega16U4-32U4_Datasheet.pdf | 06.12.2026 | Atmel-7766J-USB-ATmega16U4/32U4-Datasheet_04/2016 |
| R6.06 | MCU maximum frequency | 8MHz at 2.7V; 16MHz at 4.5V | MHz | same Microchip URL | 06.12.2026 | industrial range |
| R6.07 | MCU power supply current ICC, active 16MHz, VCC = 5V | 27 (max) | mA | same Microchip URL | 06.12.2026 | Table 29-1, datasheet p. 384, read from the rendered page: 27 is in the Max column; no Typ is given |
| R6.08 | MCU power supply current ICC, active 8MHz, VCC = 5V | 10 (typ), 15 (max) | mA | same Microchip URL | 06.12.2026 | Table 29-1 |
| R6.09 | MCU maximum operating voltage (abs. max) | 6.0 | V | same Microchip URL | 06.12.2026 | 29.1 |
| R6.10 | MCU operating temperature | -40°C to +85°C | °C | same Microchip URL | 06.12.2026 | |
| R6.11 | board overall length | 109.2 | mm | https://www.pololu.com/file/0J1264/balboa-32u4-control-board-dimensions.pdf | 06.12.2026 | p. 1 "Long profile" and p. 2 "Board dimensions (top view)", read from the rendered pages; drawing dated 14 March 2017, PCB bal01a; board edge tolerance ±0.3 mm |
| R6.12 | board overall width | 69.1 | mm | https://www.pololu.com/file/0J1264/balboa-32u4-control-board-dimensions.pdf | 06.12.2026 | p. 1 "Short profile" and p. 2 top view |
| R6.13 | board thickness | 1.57 | mm | https://www.pololu.com/file/0J1264/balboa-32u4-control-board-dimensions.pdf | 06.12.2026 | p. 1 "Short profile" |
| R6.14 | tallest part above the board | 8.0 | mm | https://www.pololu.com/file/0J1264/balboa-32u4-control-board-dimensions.pdf | 06.12.2026 | p. 1 "Long profile" |

## 7. Camera: Raspberry Pi Camera Module 3 (standard lens), qty 1

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R7.01 | camera mass (weight), Camera Module 3 | 4 | g | https://raw.githubusercontent.com/raspberrypi/documentation/master/documentation/asciidoc/accessories/camera/hardware-specification.adoc | 06.12.2026 | Raspberry Pi documentation, "Hardware specifications" table, read from the documentation's public source file (the rendered page at raspberrypi.com/documentation/accessories/camera.html returned 403 to a scripted fetch on 05.12.2026); "Weight" row |
| R7.02 | camera size, Camera Module 3 | Around 25 × 24 × 11.5 mm | mm | https://raw.githubusercontent.com/raspberrypi/documentation/master/documentation/asciidoc/accessories/camera/hardware-specification.adoc | 06.12.2026 | Raspberry Pi documentation, "Hardware specifications" table, read from the documentation's public source file (the rendered page at raspberrypi.com/documentation/accessories/camera.html returned 403 to a scripted fetch on 05.12.2026); "Size" row |
| R7.03 | camera dimensions | 25 × 24 × 11.5mm | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | product brief, "Specification": "25 × 24 × 11.5mm (12.4mm height for Wide variants)" |
| R7.04 | camera board width (front view) | 25 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | product brief p. 4 "Physical specification", "Standard lens" drawing, read from the rendered page; "all dimensions in mm, tolerances are accurate to 0.2mm" |
| R7.05 | camera board height (front view) | 23.862 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, standard lens, front and side views |
| R7.06 | camera board (PCB) thickness | 1.12 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, standard lens, side view |
| R7.07 | camera overall depth, front of lens to back of connector (side view) | 11.3 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, standard lens, side view |
| R7.08 | camera lens housing width | 10.8 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, standard lens, front view |
| R7.09 | camera mounting hole diameter | 2.2 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, standard lens, front view, ø2.2; four holes are drawn |
| R7.10 | camera: height of the lens centre above the board's lower edge | 14.4 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, standard lens, front view: the 14.4 dimension runs from the lens centre line to the lower edge |
| R7.11 | camera: horizontal distance from the lens centre to the board's right edge | 12.5 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, standard lens, front view, read from the rendered page |
| R7.12 | camera: height of the upper mounting-hole centres above the board's lower edge | 14.5 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, standard lens, front view |
| R7.13 | camera: height of the lower mounting-hole centres above the board's lower edge | 2.0 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, standard lens, front view |
| R7.14 | camera: horizontal distance from the right mounting-hole centres to the board's right edge | 2.0 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, standard lens, front view |
| R7.15 | camera vertical field of view, standard lens | 41 | ° | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, standard lens, side view |
| R7.16 | camera horizontal field of view, standard lens | 66 | ° | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, standard lens, view drawn below the front view |
| R7.17 | camera ribbon cable length | 200 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | "Ribbon cable length: 200mm" |
| R7.18 | camera operating temperature | 0°C to 50°C | °C | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | "Operating temperature" |

## 7a. Alternative cameras: Raspberry Pi Camera Module 3 Wide and Camera Module 2

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R7a.01 | camera mass (weight), Camera Module 3 Wide | 4 | g | https://raw.githubusercontent.com/raspberrypi/documentation/master/documentation/asciidoc/accessories/camera/hardware-specification.adoc | 06.12.2026 | Raspberry Pi documentation, "Hardware specifications" table, read from the documentation's public source file (the rendered page at raspberrypi.com/documentation/accessories/camera.html returned 403 to a scripted fetch on 05.12.2026); "Weight" row |
| R7a.02 | camera size, Camera Module 3 Wide | Around 25 × 24 × 12.4 mm | mm | https://raw.githubusercontent.com/raspberrypi/documentation/master/documentation/asciidoc/accessories/camera/hardware-specification.adoc | 06.12.2026 | Raspberry Pi documentation, "Hardware specifications" table, read from the documentation's public source file (the rendered page at raspberrypi.com/documentation/accessories/camera.html returned 403 to a scripted fetch on 05.12.2026); "Size" row |
| R7a.03 | Camera Module 3 Wide overall depth, front of lens to back of connector (side view) | 12 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, "Wide lens" drawing, side view, read from the rendered page |
| R7a.04 | Camera Module 3 Wide board width (front view) | 25 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, wide lens, front view |
| R7a.05 | Camera Module 3 Wide board height | 23.862 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, wide lens, front and side views |
| R7a.06 | Camera Module 3 Wide: height of the lens centre above the board's lower edge | 14.4 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, wide lens, front view |
| R7a.07 | Camera Module 3 Wide horizontal field of view | 102 | ° | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | p. 4, wide lens, view drawn below the front view |
| R7a.08 | camera mass (weight), Camera Module 2 | 3 | g | https://raw.githubusercontent.com/raspberrypi/documentation/master/documentation/asciidoc/accessories/camera/hardware-specification.adoc | 06.12.2026 | Raspberry Pi documentation, "Hardware specifications" table, read from the documentation's public source file (the rendered page at raspberrypi.com/documentation/accessories/camera.html returned 403 to a scripted fetch on 05.12.2026); "Weight" row |
| R7a.09 | camera size, Camera Module 2 | Around 25 × 24 × 9 mm | mm | https://raw.githubusercontent.com/raspberrypi/documentation/master/documentation/asciidoc/accessories/camera/hardware-specification.adoc | 06.12.2026 | Raspberry Pi documentation, "Hardware specifications" table, read from the documentation's public source file (the rendered page at raspberrypi.com/documentation/accessories/camera.html returned 403 to a scripted fetch on 05.12.2026); "Size" row |
| R7a.12 | Camera Module 2 mounting hole diameter | 2.2 | mm | https://datasheets.raspberrypi.com/camera/camera-module-2-mechanical-drawing.pdf | 06.12.2026 | "4x 2.2mm diameter holes" |
| R7a.13 | Camera Module 2 corner radius | 2.0 | mm | https://datasheets.raspberrypi.com/camera/camera-module-2-mechanical-drawing.pdf | 06.12.2026 | "4x 2.0mm radius corners" |

## 8. Tilt yoke stock: goBILDA 1120 Series U-Channel (2 Hole, 72mm Length), SKU 1120-0002-0072, aluminium, qty 1

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R8.01 | tilt yoke mass: weight of one 1120-0002-0072 U-Channel | 51 | g | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | "Specs" table: "Weight 51g" |
| R8.02 | material | Aluminum | text | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | "Specs" table; finish "Clear Anodized" |
| R8.03 | channel length | 72 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | product name "(2 Hole, 72mm Length)" |
| R8.04 | hole count in the product name | 2 | count | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | product name "(2 Hole, 72mm Length)" |
| R8.05 | channel outside width | 48 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | "1120 Series Product Insight #2" picture on the product page, read from the rendered picture |
| R8.06 | channel inside width between the walls | 43 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | Product Insight #2 picture |
| R8.07 | channel base thickness | 2.5 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | Product Insight #2 picture |
| R8.08 | tilt yoke: distance from the outside of a channel wall to the centre of an inside-channel part (the camera's placement inside the yoke) | 24 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | Product Insight #2: "The center of an inside channel part is 24mm from the outside of the channel walls." |
| R8.09 | distance from the inside face of the channel base to the centre of an inside-channel part | 21.5 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | Product Insight #2: "21.5mm (Half of 43mm)" |
| R8.10 | deck height of an outside-channel part above the channel face | 24 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | Product Insight #2: "The 24mm deck height keeps it aligned with the pattern" |
| R8.11 | centre-to-centre distance of an inside-channel part and an outside-channel part | 48 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | Product Insight #2: "An inside channel part and an outside channel part have a center-to-center distance of 48mm." |
| R8.12 | bearing hole diameter (the tilt axis passes through one) | 14 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | read from the dimension drawing on the product page |
| R8.13 | pitch of the 14 mm bearing holes | 24 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | read from the dimension drawing on the product page |
| R8.14 | pattern grid pitch | 8 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | read from the dimension drawing on the product page |
| R8.15 | pattern hole diameter | 4 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | read from the dimension drawing on the product page |
| R8.16 | square hole pattern, small | 16 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | read from the dimension drawing on the product page |
| R8.17 | square hole pattern, large | 32 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | read from the dimension drawing on the product page |

## 8a. Alternative yoke stock: other lengths of the 1120 Series U-Channel and the 1121 Series Low-Side U-Channel

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R8a.01 | weight of one 1120-0001-0048 U-Channel (1 Hole, 48mm Length) | 35 | g | https://www.gobilda.com/1120-series-u-channel-1-hole-48mm-length/ | 06.12.2026 | "Specs" table: "Weight 35g"; aluminum, clear anodized |
| R8a.02 | 1120-0001-0048 channel length | 48 | mm | https://www.gobilda.com/1120-series-u-channel-1-hole-48mm-length/ | 06.12.2026 | product name |
| R8a.03 | weight of one 1120-0003-0096 U-Channel (3 Hole, 96mm Length) | 66 | g | https://www.gobilda.com/1120-series-u-channel-3-hole-96mm-length/ | 06.12.2026 | "Specs" table: "Weight 66g"; aluminum, clear anodized |
| R8a.04 | 1120-0003-0096 channel length | 96 | mm | https://www.gobilda.com/1120-series-u-channel-3-hole-96mm-length/ | 06.12.2026 | product name |
| R8a.05 | weight of one 1121-0001-0048 Low-Side U-Channel (1 Hole, 48mm Length) | 18 | g | https://www.gobilda.com/1121-series-low-side-u-channel-1-hole-48mm-length/ | 06.12.2026 | "Specs" table: "Weight 18g"; aluminum, clear anodized |
| R8a.06 | 1121-0001-0048 channel length | 48 | mm | https://www.gobilda.com/1121-series-low-side-u-channel-1-hole-48mm-length/ | 06.12.2026 | product name |
| R8a.07 | weight of one 1121-0002-0072 Low-Side U-Channel (2 Hole, 72mm Length) | 26 | g | https://www.gobilda.com/1121-series-low-side-u-channel-2-hole-72mm-length/ | 06.12.2026 | "Specs" table: "Weight 26g"; aluminum, clear anodized |
| R8a.08 | 1121-0002-0072 channel length | 72 | mm | https://www.gobilda.com/1121-series-low-side-u-channel-2-hole-72mm-length/ | 06.12.2026 | product name |
| R8a.09 | weight of one 1121-0003-0096 Low-Side U-Channel (3 Hole, 96mm Length) | 34 | g | https://www.gobilda.com/1121-series-low-side-u-channel-3-hole-96mm-length/ | 06.12.2026 | "Specs" table: "Weight 34g"; aluminum, clear anodized |
| R8a.10 | 1121-0003-0096 channel length | 96 | mm | https://www.gobilda.com/1121-series-low-side-u-channel-3-hole-96mm-length/ | 06.12.2026 | product name |

## 9. Pan base stock: goBILDA 1123 Series Pattern Plate (1 x 2 Hole, 43 x 72mm), SKU 1123-0043-0072, aluminium, qty 1

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R9.01 | pan base mass: weight of one 1123-0043-0072 Pattern Plate | 16 | g | https://www.gobilda.com/1123-series-pattern-plate-1-x-2-hole-43-x-72mm/ | 06.12.2026 | "Specs" table: "Weight 16g" |
| R9.02 | material | Aluminum | text | https://www.gobilda.com/1123-series-pattern-plate-1-x-2-hole-43-x-72mm/ | 06.12.2026 | "Specs" table |
| R9.03 | plate width | 43 | mm | https://www.gobilda.com/1123-series-pattern-plate-1-x-2-hole-43-x-72mm/ | 06.12.2026 | product name "(1 x 2 Hole, 43 x 72mm)"; Product Insight #1: "The 43mm width allows it to nestle in and be flush with the top of the side-walls of the channel." |
| R9.04 | plate length | 72 | mm | https://www.gobilda.com/1123-series-pattern-plate-1-x-2-hole-43-x-72mm/ | 06.12.2026 | product name |
| R9.05 | hole count in the product name | 2 | count | https://www.gobilda.com/1123-series-pattern-plate-1-x-2-hole-43-x-72mm/ | 06.12.2026 | product name "(1 x 2 Hole, 43 x 72mm)" |

## 9a. Alternative pan base stock: other lengths of the 1123 Series Pattern Plate

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R9a.01 | weight of one 1123-0043-0048 Pattern Plate (1 x 1 Hole, 43 x 48mm) | 11 | g | https://www.gobilda.com/1123-series-pattern-plate-1-x-1-hole-43-x-48mm/ | 06.12.2026 | "Specs" table: "Weight 11g"; aluminum |
| R9a.02 | 1123-0043-0048 plate length | 48 | mm | https://www.gobilda.com/1123-series-pattern-plate-1-x-1-hole-43-x-48mm/ | 06.12.2026 | product name |
| R9a.03 | 1123-0043-0048 plate width | 43 | mm | https://www.gobilda.com/1123-series-pattern-plate-1-x-1-hole-43-x-48mm/ | 06.12.2026 | product name |
| R9a.04 | weight of one 1123-0043-0096 Pattern Plate (1 x 3 Hole, 43 x 96mm) | 20 | g | https://www.gobilda.com/1123-series-pattern-plate-1-x-3-hole-43-x-96mm/ | 06.12.2026 | "Specs" table: "Weight 20g"; aluminum |
| R9a.05 | 1123-0043-0096 plate length | 96 | mm | https://www.gobilda.com/1123-series-pattern-plate-1-x-3-hole-43-x-96mm/ | 06.12.2026 | product name |
| R9a.06 | 1123-0043-0096 plate width | 43 | mm | https://www.gobilda.com/1123-series-pattern-plate-1-x-3-hole-43-x-96mm/ | 06.12.2026 | product name |

## 10. Motor bracket: Pololu Micro Metal Gearmotor Bracket Pair - Black (Pololu #989), qty 2 (one per motor)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R10.01 | bracket weight | 0.7 | g | https://www.pololu.com/product/989/specs | 06.12.2026 | footnote: "For a single bracket only (no screws or nuts)." |
| R10.02 | bracket colour | black | text | https://www.pololu.com/product/989/specs | 06.12.2026 |  |
| R10.03 | bracket mounting-hole spacing (top view) | 18.0 | mm | https://a.pololu-files.com/picture/0J771.1200.jpg | 06.12.2026 | dimension picture on https://www.pololu.com/product/989, captioned "Dimensions of the metal gear motor mounting bracket.", read from the rendered picture |
| R10.04 | bracket height: mounting face to top of the bracket (side view) | 11.5 | mm | https://a.pololu-files.com/picture/0J771.1200.jpg | 06.12.2026 | dimension picture on https://www.pololu.com/product/989, captioned "Dimensions of the metal gear motor mounting bracket.", read from the rendered picture |
| R10.05 | bracket arch width between the two mounting tabs (side view) | 15.0 | mm | https://a.pololu-files.com/picture/0J771.1200.jpg | 06.12.2026 | dimension picture on https://www.pololu.com/product/989, captioned "Dimensions of the metal gear motor mounting bracket.", read from the rendered picture |
| R10.06 | bracket mounting tab length, each side | 5.8 | mm | https://a.pololu-files.com/picture/0J771.1200.jpg | 06.12.2026 | dimension picture on https://www.pololu.com/product/989, captioned "Dimensions of the metal gear motor mounting bracket.", read from the rendered picture |
| R10.07 | bracket mounting tab width (top view) | 8.5 | mm | https://a.pololu-files.com/picture/0J771.1200.jpg | 06.12.2026 | dimension picture on https://www.pololu.com/product/989, captioned "Dimensions of the metal gear motor mounting bracket.", read from the rendered picture |
| R10.08 | bracket width along the motor (top view) | 11.5 | mm | https://a.pololu-files.com/picture/0J771.1200.jpg | 06.12.2026 | dimension picture on https://www.pololu.com/product/989, captioned "Dimensions of the metal gear motor mounting bracket.", read from the rendered picture |

## 10a. Alternative bracket: Pololu Micro Metal Gearmotor Bracket Extended Pair (Pololu #1089)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R10a.01 | extended bracket weight | 1 | g | https://www.pololu.com/product/1089/specs | 06.12.2026 | footnote: "For a single bracket only (no screws or nuts)." |
| R10a.02 | extended bracket colour | white | text | https://www.pololu.com/product/1089/specs | 06.12.2026 |  |

## 11. Shaft hub: Pololu Universal Aluminum Mounting Hub for 3mm Shaft, #2-56 Holes (Pololu #1079), qty 2 (one per axis)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R11.01 | hub diameter | 17.5 | mm | https://www.pololu.com/product/1079/specs | 06.12.2026 | "Size: 17.5 mm diameter × 5 mm thick" |
| R11.02 | hub thickness | 5 | mm | https://www.pololu.com/product/1079/specs | 06.12.2026 | "Size: 17.5 mm diameter × 5 mm thick" |
| R11.03 | hub weight | 2.8 | g | https://www.pololu.com/product/1079/specs | 06.12.2026 | footnote: "For a single hub only (without set screw)." |
| R11.04 | hub shaft diameter | 3 | mm | https://www.pololu.com/product/1079/specs | 06.12.2026 |  |
| R11.05 | hub mounting hole size | #2-56 | text | https://www.pololu.com/product/1079/specs | 06.12.2026 | footnote: "The set screw is #4-40." |

## 11a. Alternative hubs: the same hub with #4-40 holes (Pololu #1078) or M3 holes (Pololu #1996)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R11a.01 | #1078 hub diameter | 17.5 | mm | https://www.pololu.com/product/1078/specs | 06.12.2026 | "Size: 17.5 mm diameter × 5 mm thick" |
| R11a.02 | #1078 hub thickness | 5 | mm | https://www.pololu.com/product/1078/specs | 06.12.2026 |  |
| R11a.03 | #1078 hub weight | 2.8 | g | https://www.pololu.com/product/1078/specs | 06.12.2026 | footnote: "For a single hub only (without set screw)." |
| R11a.04 | #1078 hub mounting hole size | #4-40 | text | https://www.pololu.com/product/1078/specs | 06.12.2026 |  |
| R11a.05 | #1996 hub diameter | 17.5 | mm | https://www.pololu.com/product/1996/specs | 06.12.2026 | "Size: 17.5 mm diameter × 5 mm thick" |
| R11a.06 | #1996 hub thickness | 5 | mm | https://www.pololu.com/product/1996/specs | 06.12.2026 |  |
| R11a.07 | #1996 hub weight | 2.8 | g | https://www.pololu.com/product/1996/specs | 06.12.2026 | footnote: "For a single hub only (without set screw)." |
| R11a.08 | #1996 hub mounting hole size | M3 | text | https://www.pololu.com/product/1996/specs | 06.12.2026 |  |

## 12. Design givens: the reference head, ServoCity SPT200 Pan & Tilt Kit (SKU SPT200F)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R12.01 | reference head maximum payload | 2 | lbs | https://www.servocity.com/spt200/ | 06.12.2026 | "Specs" table: "Maximum Payload 2 lbs"; the description says "perfect for cameras or sensor up to 2lbs"; reference product's own document |
| R12.02 | reference head weight | 5.5 | oz | https://www.servocity.com/spt200/ | 06.12.2026 | "Specs" table: "Weight 5.5 oz"; servos and camera not included; reference product's own document |
| R12.03 | reference head: number of ABS plates | 7 | count | https://www.servocity.com/content/downloads/spt200.pdf | 06.12.2026 | assembly instructions, kit contents: "(7) ABS Plates"; reference product's own document |
| R12.04 | reference head: length of the pan servo's aluminium standoffs | .625 | in | https://www.servocity.com/content/downloads/spt200.pdf | 06.12.2026 | kit contents: "(4) .625” Length Aluminum Standoffs"; step 5 mounts the pan servo on them; printed ".625”", the unit an inch mark, written "in"; reference product's own document |
| R12.05 | reference head: number of .625 in standoffs | 4 | count | https://www.servocity.com/content/downloads/spt200.pdf | 06.12.2026 | kit contents; reference product's own document |
| R12.06 | reference head: length of the long aluminium standoff | 1.25 | in | https://www.servocity.com/content/downloads/spt200.pdf | 06.12.2026 | kit contents: "(1) 1.25” Length Aluminum Standoff"; printed "1.25”", the unit an inch mark, written "in"; reference product's own document |
| R12.07 | reference head: length of the short aluminium standoff (the tilt axis's bearing side) | .5 | in | https://www.servocity.com/content/downloads/spt200.pdf | 06.12.2026 | kit contents: "(1) .5” Length Aluminum Standoff"; steps 15 and 17 put it into the 1/4” flanged bearing; printed ".5”", the unit an inch mark, written "in"; reference product's own document |
| R12.08 | reference head: number of 6-32 x 3/8 in pan head screws | 23 | count | https://www.servocity.com/content/downloads/spt200.pdf | 06.12.2026 | kit contents; reference product's own document |
| R12.09 | part-level given, camera mass: Raspberry Pi Camera Module 3 weight | 4 | g | https://raw.githubusercontent.com/raspberrypi/documentation/master/documentation/asciidoc/accessories/camera/hardware-specification.adoc | 06.12.2026 | maker's own document: Raspberry Pi's documentation source in its own repository, "Hardware specifications" table, "Weight" row, Camera Module 3 column: "4 g"; part maker's own document |
| R12.10 | part-level given, tilt yoke mass: weight of one goBILDA 1120-0002-0072 U-Channel | 51 | g | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | maker's own product page, "Specs" table: "Weight 51g"; part maker's own document |
| R12.11 | part-level given, pan base mass: weight of one goBILDA 1123-0043-0072 Pattern Plate | 16 | g | https://www.gobilda.com/1123-series-pattern-plate-1-x-2-hole-43-x-72mm/ | 06.12.2026 | maker's own product page, "Specs" table: "Weight 16g"; part maker's own document |
| R12.12 | part-level given, camera position: height of the lens centre (the optical axis) above the board's lower edge, Camera Module 3 standard lens | 14.4 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | maker's own document: product brief p. 4 "Physical specification", "Standard lens" front view, the 14.4 dimension from the lens centre line to the lower edge, read from the rendered page; the page's note: "all dimensions in mm"; camera-side link of the position chain: it runs from the optical axis to the board's edges, which carry the mounting holes; R12.16 to R12.19 place the camera mount relative to the tilt axis; part maker's own document; arrangement: bearing block on the channel's outside face |
| R12.13 | part-level given, camera position: horizontal distance from the lens centre (the optical axis) to the board's right edge, Camera Module 3 standard lens | 12.5 | mm | https://datasheets.raspberrypi.com/camera/camera-module-3-product-brief.pdf | 06.12.2026 | maker's own document: product brief p. 4, "Standard lens" front view, the 12.5 dimension from the lens centre line to the right edge, read from the rendered page; the page's note: "all dimensions in mm"; camera-side link of the position chain: it runs from the optical axis to the board's edges, which carry the mounting holes; R12.16 to R12.19 place the camera mount relative to the tilt axis; part maker's own document; arrangement: bearing block on the channel's outside face |
| R12.14 | part-level given, tilt motor position: distance from the gearmotor output shaft axis to each of the two M1.6 mounting holes on the gearbox face | 4.5 | mm | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | maker's own document: datasheet p. 7 drawing "Micro Metal Gearmotors with carbon brushes (HPCB) and no encoder", end view, "2×M1.6" with 4.5 [0.18] each side of the shaft centre line, read from the rendered page; title block "Units: mm [in]"; part maker's own document; arrangement: bearing block on the channel's outside face |
| R12.15 | part-level given, tilt motor position along its axis: output shaft length beyond the gearbox face | 10 | mm | https://www.pololu.com/file/0J1487/pololu-micro-metal-gearmotors-rev-6-2.pdf | 06.12.2026 | maker's own document: datasheet p. 7 drawing, side view, the 10 [0.4] dimension from the gearbox face to the shaft end, read from the rendered page; title block "Units: mm [in]"; part maker's own document; arrangement: bearing block on the channel's outside face |
| R12.16 | part-level given, camera position, lateral: distance from the centre of an inside-channel part (the camera mount) to the outside of each channel side wall, which centres the mount between the side walls | 24 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | maker's own product page, picture "1120 Series Product Insight #2", read from the rendered picture: "The center of an inside channel part is 24mm from the outside of the channel walls."; the same picture's 48mm overall width between the side walls' outside faces; part maker's own document; arrangement: bearing block on the channel's outside face |
| R12.17 | part-level given, camera position relative to the tilt axis, camera-side half of the lever arm: distance from the outside face of the channel base to the centre line of an inside-channel part (the camera mount) | 24 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | maker's own product page, picture "1120 Series Product Insight #2", read from the rendered picture: the lower right-hand 24mm dimension, from the channel base's outside face to the inside part's centre line, beside the 48mm overall dimension; part maker's own document; arrangement: bearing block on the channel's outside face |
| R12.18 | part-level given, camera position relative to the tilt axis, perpendicular offset (the camera mount's lever arm): distance from the bearing axis of an outside-channel part on the channel base (the tilt bearing, a pillow block in the picture) to the centre of an inside-channel part (the camera mount) | 48 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | picture "1120 Series Product Insight #2" on the maker's product page, read from the rendered picture: the right-hand 48mm dimension from the pillow block's bearing centre line to the inside part's centre line (the two 24mm dimensions beside it split it at the channel base's outside face); the picture's text: "An inside channel part and an outside channel part have a center-to-center distance of 48mm."; the offset holds for the arrangement the picture shows, the bearing carried outside the channel; part maker's own document |
| R12.19 | part-level given, camera position relative to the tilt axis, bearing-side half of the lever arm (the deck height): distance from the bearing centre of an outside-channel part on the channel base (the tilt bearing block) to the base's outside face | 24 | mm | https://www.gobilda.com/1120-series-u-channel-2-hole-72mm-length/ | 06.12.2026 | maker's own product page, picture "1120 Series Product Insight #2", read from the rendered picture: the upper right-hand 24mm dimension, from the pillow block's bearing centre line to the channel base's outside face; the picture's text: "The 24mm deck height keeps it aligned with the pattern when mounted to the outside of the channel."; part maker's own document; arrangement: bearing block on the channel's outside face |
