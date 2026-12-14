**Stand-in design, not the reference solution. System: a single-axis motorised linear stage, built from a THK precision ball screw and nut, a HIWIN MGN12 miniature linear guide, a Pololu 37D 12 V gearmotor with 64 CPR encoder, a TI DRV8871 driver breakout, a Mean Well 12 V adapter, an Arduino UNO R3, a Ruland 8 mm × 6 mm coupling, 608 ball bearings and Framing Tech T-slot aluminium stock.**

# Parts sheet, linear stage stand-in (first pass, 05.12.2026)

Choice of parts: every part role has at least one alternative on the sheet, so a revision can swap a part without leaving the sheet. The parts were chosen because their makers publish the numbers a statics, drive and power check needs: THK's ball screw pages state lead, screw shaft length, load ratings and nut mass; the HIWIN catalogue states block and rail dimensions, masses and load ratings for both MGN sizes; Pololu publishes full gearmotor and encoder specifications; TI publishes the driver ICs' datasheets; Mean Well, Arduino, Ruland, NSK and NTN publish datasheets for the adapter, the boards, the coupling and the bearings; Framing Tech publishes mass per length and section properties for the frame stock. The design givens (the screw's lead and length, the guide's carriage mass and load ratings, the payload and the travel) come from one published reference product of the same kind: the THK KR26 LM Guide Actuator (model KR2602A), a ball screw turning on an LM Guide, all from THK's own KR catalogue No. 209-18E and THK's KR26 product page.

Conventions: a count a source states is a row of its own, in the unit "count". Every row has an id made of the letter R, the section label, a dot and a two-digit row number. Values are copied verbatim with the source's own unit and its own decimal mark; where the source glues the unit to the number, the number and the unit are split into their cells and the source's string is quoted in the note. A minimum, a typical and a maximum are separate rows. The HIWIN dimension table and the Mean Well plug and case drawing were read from the rendered pages; the other PDF figures were read from the PDFs' text layer. A number no source states is not on this sheet. All sources were retrieved on 06.12.2026.

Source keys (full URLs are in every row):
- THK BNK0802-3 and BNK0810-3 ball screws: https://tech.thk.com/en/products/pdfs/en_a15_162.pdf and https://tech.thk.com/en/products/pdfs/en_a15_164.pdf
- HIWIN MG Series catalogue (G99TE24-2410): https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf
- Pololu 37D gearmotors: https://www.pololu.com/product/4752 and https://www.pololu.com/product/4753
- TI DRV8871 and DRV8874 datasheets: https://www.ti.com/lit/ds/symlink/drv8871.pdf and https://www.ti.com/lit/ds/symlink/drv8874.pdf
- Mean Well GST40A and GST25E: https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF and https://www.meanwell.com/Upload/PDF/GST25E/GST25E-SPEC.PDF
- Arduino datasheets: https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf, https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf, https://docs.arduino.cc/resources/datasheets/A000005-datasheet.pdf
- THK LM Guide Actuator KR catalogue No. 209-18E: https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf
- THK KR26-A/KR26-B product page: https://www.thk.com/us/en/products/lm_guide_actuator/full_ball/kr26/ab_direct_cover

Source caveats: the HIWIN catalogue is HIWIN's own document (footer "G99TE24-2410") served from a distributor's (Motion USA) storage; hiwin.com's catalogue link returned 404 on 05.12.2026. The Ruland, NSK and NTN datasheets are the makers' own product datasheets as served by RS Components' document store (docs.rs-online.com); ruland.com returned a browser challenge and the NSK and SKF product pages need JavaScript.

## 1b. Lead screw and nut: THK BNK0802-3 precision ball screw with finished shaft ends (lead 2), BNK 0802-3RRG0+235LC5Y

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R1b.01 | lead | 2 | mm | https://tech.thk.com/en/products/pdfs/en_a15_162.pdf | 06.12.2026 | catalogue 515-1E p. A15-163, "Ball screw specifications", row "Lead (mm)" |
| R1b.02 | ball center-to-center diameter (BCD) | 8.3 | mm | https://tech.thk.com/en/products/pdfs/en_a15_162.pdf | 06.12.2026 | A15-163, "Ball screw specifications", row "BCD (mm)" |
| R1b.03 | thread minor diameter | 7 | mm | https://tech.thk.com/en/products/pdfs/en_a15_162.pdf | 06.12.2026 | A15-163, "Ball screw specifications", row "Thread minor diameter (mm)" |
| R1b.04 | threaded grooves (starts) | 1 | count | https://tech.thk.com/en/products/pdfs/en_a15_162.pdf | 06.12.2026 | A15-163, "Threading direction, No. of threaded grooves": "Rightward, 1" |
| R1b.05 | basic dynamic load rating Ca | 1.4 | kN | https://tech.thk.com/en/products/pdfs/en_a15_162.pdf | 06.12.2026 | A15-163, "Ball screw specifications", same for G0, GT and G2 |
| R1b.06 | basic static load rating C0a | 2.3 | kN | https://tech.thk.com/en/products/pdfs/en_a15_162.pdf | 06.12.2026 | A15-163, "Ball screw specifications", same for G0, GT and G2 |
| R1b.07 | nut mass | 0.034 | kg | https://tech.thk.com/en/products/pdfs/en_a15_162.pdf | 06.12.2026 | A15-163 table, column "Nut mass", unit row "kg"; same for every model on the page |
| R1b.08 | shaft mass per length | 0.27 | kg/m | https://tech.thk.com/en/products/pdfs/en_a15_162.pdf | 06.12.2026 | A15-163 table, column "Shaft mass", unit row "kg/m" |
| R1b.09 | permissible rotational speed | 3,500 | min-1 | https://tech.thk.com/en/products/pdfs/en_a15_162.pdf | 06.12.2026 | A15-163 table, column "Permissible rotational speed"; printed "min⁻¹" (superscript), unit cell in ASCII spelling |
| R1b.10 | screw shaft length L3, BNK 0802-3RRG0+235LC5Y | 235 | mm | https://tech.thk.com/en/products/pdfs/en_a15_162.pdf | 06.12.2026 | A15-162 table "Screw shaft length", column L3; the table's unit is given as "Unit: mm" on A15-163 |
| R1b.11 | stroke, BNK 0802-3RRG0+235LC5Y | 150 | mm | https://tech.thk.com/en/products/pdfs/en_a15_162.pdf | 06.12.2026 | A15-162 table, column "Stroke"; "Unit: mm" on A15-163 |

## 1c. Alternative lead screw and nut of the same family: THK BNK0810-3 precision ball screw with finished shaft ends (lead 10), BNK 0810-3GT+255LC5Y

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R1c.01 | lead | 10 | mm | https://tech.thk.com/en/products/pdfs/en_a15_164.pdf | 06.12.2026 | catalogue 515-1E p. A15-165, "Ball screw specifications", row "Lead (mm)" |
| R1c.02 | ball center-to-center diameter (BCD) | 8.4 | mm | https://tech.thk.com/en/products/pdfs/en_a15_164.pdf | 06.12.2026 | A15-165, "Ball screw specifications", row "BCD (mm)" |
| R1c.03 | thread minor diameter | 6.7 | mm | https://tech.thk.com/en/products/pdfs/en_a15_164.pdf | 06.12.2026 | A15-165, "Ball screw specifications", row "Thread minor diameter (mm)" |
| R1c.04 | threaded grooves (starts) | 2 | count | https://tech.thk.com/en/products/pdfs/en_a15_164.pdf | 06.12.2026 | A15-165, "Threading direction, No. of threaded grooves": "Rightward, 2" |
| R1c.05 | basic dynamic load rating Ca | 2.16 | kN | https://tech.thk.com/en/products/pdfs/en_a15_164.pdf | 06.12.2026 | A15-165, "Ball screw specifications", same for GT and G2 |
| R1c.06 | basic static load rating C0a | 3.82 | kN | https://tech.thk.com/en/products/pdfs/en_a15_164.pdf | 06.12.2026 | A15-165, "Ball screw specifications", same for GT and G2 |
| R1c.07 | nut mass | 0.049 | kg | https://tech.thk.com/en/products/pdfs/en_a15_164.pdf | 06.12.2026 | A15-165 table, column "Nut mass", unit row "kg"; same for every model on the page |
| R1c.08 | shaft mass per length | 0.3 | kg/m | https://tech.thk.com/en/products/pdfs/en_a15_164.pdf | 06.12.2026 | A15-165 table, column "Shaft mass", unit row "kg/m" |
| R1c.09 | permissible rotational speed | 3,500 | min-1 | https://tech.thk.com/en/products/pdfs/en_a15_164.pdf | 06.12.2026 | A15-165 table, column "Permissible rotational speed"; printed "min⁻¹" (superscript), unit cell in ASCII spelling |
| R1c.10 | screw shaft length L3, BNK 0810-3GT+255LC5Y | 255 | mm | https://tech.thk.com/en/products/pdfs/en_a15_164.pdf | 06.12.2026 | A15-164 table "Screw shaft length", column L3; the table's unit is given as "Unit: mm" on A15-165 |
| R1c.11 | stroke, BNK 0810-3GT+255LC5Y | 150 | mm | https://tech.thk.com/en/products/pdfs/en_a15_164.pdf | 06.12.2026 | A15-164 table, column "Stroke"; "Unit: mm" on A15-165 |

## 2. Linear guide: HIWIN MGN12C block on MGNR12 rail

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R2.01 | carriage mass (block weight), MGN12C | 0.034 | kg | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | catalogue p. 88 (PDF p. 13), 2-4-19 "Dimensions for MGN/MGW Series", (1) MGN-C / MGN-H, column "Weight, Block kg"; read from the rendered page; third-party copy |
| R2.02 | basic dynamic load rating C, MGN12C | 2.84 | kN | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table, "Basic Dynamic Load Rating C(kN)"; third-party copy |
| R2.03 | basic static load rating C0, MGN12C | 3.92 | kN | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table, "Basic Static Load Rating C0 (kN)"; third-party copy |
| R2.04 | static rated moment MR, MGN12C | 25.48 | N-m | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2.05 | static rated moment MP, MGN12C | 13.72 | N-m | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2.06 | static rated moment MY, MGN12C | 13.72 | N-m | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2.07 | rail mass per length (rail weight), MGN12 | 0.65 | kg/m | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table, "Weight, Rail kg/m", shared by MGN12C and MGN12H; third-party copy |
| R2.08 | assembly height H, MGN12 | 13 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table, "Dimensions of Assembly (mm)"; third-party copy |
| R2.09 | block width W, MGN12 | 27 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table, "Dimensions of Block (mm)"; third-party copy |
| R2.10 | block mounting hole spacing B, MGN12 | 20 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2.11 | block mounting hole spacing C, MGN12C | 15 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2.12 | block body length L1, MGN12C | 21.7 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2.13 | block length L, MGN12C | 34.7 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2.14 | rail width WR, MGN12 | 12 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table, "Dimensions of Rail (mm)"; third-party copy |
| R2.15 | rail height HR, MGN12 | 8 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2.16 | rail mounting hole pitch P, MGN12 | 25 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2.17 | rail end distance E, MGN12 | 10 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2.18 | rail mounting bolt, MGN12 | M3x8 | text | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table, "Mounting Bolt for Rail"; third-party copy |
| R2.19 | radial stiffness, MGN12C, preload Z0 | 67 | N/µm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | Table 2-4-7 "Radial stiffness for MG Series"; third-party copy |
| R2.20 | radial stiffness, MGN12C, preload Z1 | 109 | N/µm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | Table 2-4-7; third-party copy |

## 2a. Alternative linear guide blocks of the same family: HIWIN MGN12H, MGN9C, MGN9H

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R2a.01 | carriage mass (block weight), MGN12H | 0.054 | kg | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | catalogue p. 88, 2-4-19 (1), read from the rendered page; third-party copy |
| R2a.02 | basic dynamic load rating C, MGN12H | 3.72 | kN | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.03 | basic static load rating C0, MGN12H | 5.88 | kN | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.04 | static rated moment MR, MGN12H | 38.22 | N-m | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.05 | static rated moment MP, MGN12H | 36.26 | N-m | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; MY is also 36.26; third-party copy |
| R2a.06 | block length L, MGN12H | 45.4 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.07 | carriage mass (block weight), MGN9C | 0.016 | kg | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.08 | basic dynamic load rating C, MGN9C | 1.86 | kN | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.09 | basic static load rating C0, MGN9C | 2.55 | kN | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.10 | static rated moment MR, MGN9C | 11.76 | N-m | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.11 | static rated moment MP, MGN9C | 7.35 | N-m | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; MY is also 7.35; third-party copy |
| R2a.12 | block length L, MGN9C | 28.9 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.13 | carriage mass (block weight), MGN9H | 0.026 | kg | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.14 | basic dynamic load rating C, MGN9H | 2.55 | kN | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.15 | basic static load rating C0, MGN9H | 4.02 | kN | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.16 | rail mass per length (rail weight), MGN9 | 0.38 | kg/m | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table, shared by MGN9C and MGN9H; third-party copy |
| R2a.17 | assembly height H, MGN9 | 10 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.18 | block width W, MGN9 | 20 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.19 | rail width WR, MGN9 | 9 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |
| R2a.20 | rail mounting hole pitch P, MGN9 | 20 | mm | https://s3.amazonaws.com/www.motionusa.com/hiwin/2025/MG%20Series-2025.pdf | 06.12.2026 | same table; third-party copy |

## 3. Gearmotor with encoder: Pololu 30:1 Metal Gearmotor 37Dx68L mm 12V with 64 CPR Encoder (Helical Pinion), #4752

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R3.01 | size | 37D × 68L | mm | https://www.pololu.com/product/4752/specs | 06.12.2026 | footnote: "Length measurement is from gearbox face plate to back of encoder cap (it does not include the output shaft)." |
| R3.02 | mass (weight) | 200 | g | https://www.pololu.com/product/4752/specs | 06.12.2026 | |
| R3.03 | shaft diameter | 6 | mm | https://www.pololu.com/product/4752/specs | 06.12.2026 | "D shaft" |
| R3.04 | output shaft length | 16 | mm | https://www.pololu.com/product/4752 | 06.12.2026 | "These units have a 16 mm-long, 6 mm-diameter D-shaped output shaft." |
| R3.05 | gear ratio | 30:1 | ratio | https://www.pololu.com/product/4752/specs | 06.12.2026 | |
| R3.06 | no-load speed @ 12V | 330 | rpm | https://www.pololu.com/product/4752/specs | 06.12.2026 | |
| R3.07 | no-load current @ 12V | 0.2 | A | https://www.pololu.com/product/4752/specs | 06.12.2026 | |
| R3.08 | stall current @ 12V | 5.5 | A | https://www.pololu.com/product/4752/specs | 06.12.2026 | footnote: "Stalling is likely to damage the gearmotor. Stall parameters come from a theoretical extrapolation of performance at loads far from stall." |
| R3.09 | stall torque @ 12V | 14 | kg·cm | https://www.pololu.com/product/4752/specs | 06.12.2026 | same footnote; the description gives "14 kg⋅cm (190 oz⋅in)" |
| R3.10 | max output power @ 12V | 12 | W | https://www.pololu.com/product/4752/specs | 06.12.2026 | |
| R3.11 | no-load speed @ 6V | 170 | rpm | https://www.pololu.com/product/4752/specs | 06.12.2026 | "This motor will run at 6 V but is intended for operation at 12 V." |
| R3.12 | no-load current @ 6V | 0.15 | A | https://www.pololu.com/product/4752/specs | 06.12.2026 | |
| R3.13 | stall current @ 6V | 3.0 | A | https://www.pololu.com/product/4752/specs | 06.12.2026 | |
| R3.14 | stall torque @ 6V | 7.9 | kg·cm | https://www.pololu.com/product/4752/specs | 06.12.2026 | |
| R3.15 | max efficiency @ 12V | 54 | % | https://www.pololu.com/product/4752/specs | 06.12.2026 | |
| R3.16 | speed at max efficiency | 280 | rpm | https://www.pololu.com/product/4752/specs | 06.12.2026 | |
| R3.17 | torque at max efficiency | 1.8 | kg·cm | https://www.pololu.com/product/4752/specs | 06.12.2026 | |
| R3.18 | current at max efficiency | 0.78 | A | https://www.pololu.com/product/4752/specs | 06.12.2026 | |
| R3.19 | output power at max efficiency | 5.1 | W | https://www.pololu.com/product/4752/specs | 06.12.2026 | |
| R3.20 | lead length | 20 | cm | https://www.pololu.com/product/4752/specs | 06.12.2026 | "May vary by a few centimeters." |
| R3.21 | encoder resolution (motor shaft) | 64 | CPR | https://www.pololu.com/product/4752/specs | 06.12.2026 | the description: "when counting both edges of both channels" |
| R3.22 | encoder counts per revolution of the gearbox output shaft | 1920 | CPR | https://www.pololu.com/product/4752 | 06.12.2026 | "64 counts per revolution (CPR) of the motor shaft and 1920 CPR of the gearbox’s output shaft" |
| R3.23 | encoder supply voltage Vcc, minimum | 3.5 | V | https://www.pololu.com/product/4752 | 06.12.2026 | "The Hall sensor requires an input voltage, Vcc, between 3.5 and 20 V and draws a maximum of 10 mA." |
| R3.24 | encoder supply voltage Vcc, maximum | 20 | V | https://www.pololu.com/product/4752 | 06.12.2026 | same sentence |
| R3.25 | encoder supply current, maximum | 10 | mA | https://www.pololu.com/product/4752 | 06.12.2026 | same sentence |
| R3.26 | motor/encoder leads | 6 | count | https://www.pololu.com/product/4752 | 06.12.2026 | "six color-coded, 8″ (20 cm) leads terminated by a 1×6 female header with a 0.1″ pitch" |

## 3a. Alternative gearmotor of the same family: Pololu 50:1 Metal Gearmotor 37Dx70L mm 12V with 64 CPR Encoder (Helical Pinion), #4753

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R3a.01 | size | 37D × 70L | mm | https://www.pololu.com/product/4753/specs | 06.12.2026 | same length footnote as #4752 |
| R3a.02 | mass (weight) | 205 | g | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R3a.03 | shaft diameter | 6 | mm | https://www.pololu.com/product/4753/specs | 06.12.2026 | "D shaft" |
| R3a.04 | gear ratio | 50:1 | ratio | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R3a.05 | no-load speed @ 12V | 200 | rpm | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R3a.06 | no-load current @ 12V | 0.2 | A | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R3a.07 | stall current @ 12V | 5.5 | A | https://www.pololu.com/product/4753/specs | 06.12.2026 | stall footnote as #4752 |
| R3a.08 | stall torque @ 12V | 21 | kg·cm | https://www.pololu.com/product/4753/specs | 06.12.2026 | the description gives "21 kg⋅cm (290 oz⋅in)" |
| R3a.09 | max output power @ 12V | 10 | W | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R3a.10 | no-load speed @ 6V | 100 | rpm | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R3a.11 | stall torque @ 6V | 12 | kg·cm | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R3a.12 | max efficiency @ 12V | 51 | % | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R3a.13 | speed at max efficiency | 180 | rpm | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R3a.14 | torque at max efficiency | 2.2 | kg·cm | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R3a.15 | current at max efficiency | 0.66 | A | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R3a.16 | output power at max efficiency | 4.0 | W | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R3a.17 | encoder resolution (motor shaft) | 64 | CPR | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R3a.18 | encoder counts per revolution of the gearbox output shaft | 3200 | CPR | https://www.pololu.com/product/4753 | 06.12.2026 | "64 counts per revolution of the motor shaft, which corresponds to 3200 counts per revolution of the gearbox’s output shaft" |
| R3a.19 | output shaft length | 16 | mm | https://www.pololu.com/product/4753 | 06.12.2026 | "These units have a 16 mm-long, 6 mm-diameter D-shaped output shaft." |

## 4. Motor driver: Adafruit DRV8871 DC Motor Driver Breakout Board (Product ID 3190) with TI DRV8871

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R4.01 | motor power voltage, minimum (board) | 6.5 | V | https://www.adafruit.com/product/3190 | 06.12.2026 | "6.5V to 45V motor power voltage" |
| R4.02 | motor power voltage, maximum (board) | 45 | V | https://www.adafruit.com/product/3190 | 06.12.2026 | same line |
| R4.03 | peak current (board) | 3.6 | A | https://www.adafruit.com/product/3190 | 06.12.2026 | "3.6A peak current" |
| R4.04 | typical RDS(on), high + low (board page) | 565 | mΩ | https://www.adafruit.com/product/3190 | 06.12.2026 | "565mΩ Typical RDS(on) (high + low)" |
| R4.05 | logic level on IN pins, maximum (board) | 5.5 | V | https://www.adafruit.com/product/3190 | 06.12.2026 | "Up to 5.5V logic level on IN pins" |
| R4.06 | power supply voltage VM, recommended minimum | 6.5 | V | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | TI SLVSCY9B (revised July 2016), 6.3 Recommended Operating Conditions |
| R4.07 | power supply voltage VM, recommended maximum | 45 | V | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.3 |
| R4.08 | power supply voltage VM, absolute maximum | 50 | V | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.1 Absolute Maximum Ratings |
| R4.09 | output current (100% duty cycle), absolute maximum | 3.5 | A | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.1 |
| R4.10 | peak output current Ipeak, maximum | 3.6 | A | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.3; "Power dissipation and thermal limits must be observed" |
| R4.11 | logic input PWM frequency, maximum | 200 | kHz | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.3; "If the PWM frequency is 200 kHz, the usable duty cycle range is 16% to 84%." |
| R4.12 | logic input voltage, maximum | 5.5 | V | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.3 |
| R4.13 | operating ambient temperature TA | –40 to 125 | °C | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.3 |
| R4.14 | junction-to-ambient thermal resistance RθJA | 41.1 | °C/W | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.4, DDA (HSOP) 8 pins |
| R4.15 | junction-to-case (top) thermal resistance RθJC(top) | 53.1 | °C/W | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.4 |
| R4.16 | junction-to-board thermal resistance RθJB | 23.1 | °C/W | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.4 |
| R4.17 | VM operating supply current, typical | 3 | mA | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.5, VM = 12 V |
| R4.18 | VM operating supply current, maximum | 10 | mA | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.5, VM = 12 V |
| R4.19 | high-side FET on resistance, typical | 307 | mΩ | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.5, VM = 24 V, I = 1 A, fPWM = 25 kHz |
| R4.20 | high-side FET on resistance, maximum | 360 | mΩ | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | same conditions |
| R4.21 | low-side FET on resistance, typical | 258 | mΩ | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | same conditions |
| R4.22 | low-side FET on resistance, maximum | 320 | mΩ | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | same conditions |
| R4.23 | constant for calculating current regulation VILIM, typical | 64 | kV | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.5; min 59, max 69 |
| R4.24 | PWM off-time tOFF | 25 | µs | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.5 |
| R4.25 | overcurrent protection trip level IOCP, minimum | 3.7 | A | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.5 |
| R4.26 | overcurrent protection trip level IOCP, typical | 4.5 | A | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.5 |
| R4.27 | overcurrent protection trip level IOCP, maximum | 6.4 | A | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.5 |
| R4.28 | overcurrent retry time tRETRY | 3 | ms | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.5 |
| R4.29 | thermal shutdown temperature TSD, minimum | 150 | °C | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.5 |
| R4.30 | thermal shutdown temperature TSD, typical | 175 | °C | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.5 |
| R4.31 | thermal shutdown hysteresis THYS | 40 | °C | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.5 |
| R4.32 | input logic high voltage VIH, minimum | 1.5 | V | https://www.ti.com/lit/ds/symlink/drv8871.pdf | 06.12.2026 | 6.5 |

## 4a. Alternative motor driver: Pololu DRV8874 Single Brushed DC Motor Driver Carrier (#4035) with TI DRV8874

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R4a.01 | mass (weight) | 0.9 | g | https://www.pololu.com/product/4035/specs | 06.12.2026 | "Without included hardware." |
| R4a.02 | size | 0.6″ × 0.7″ | in | https://www.pololu.com/product/4035/specs | 06.12.2026 | printed "0.6″ × 0.7″", unit cell in ASCII spelling of the inch mark |
| R4a.03 | minimum operating voltage | 4.5 | V | https://www.pololu.com/product/4035/specs | 06.12.2026 | |
| R4a.04 | maximum operating voltage | 37 | V | https://www.pololu.com/product/4035/specs | 06.12.2026 | |
| R4a.05 | continuous output current per channel | 2.1 | A | https://www.pololu.com/product/4035/specs | 06.12.2026 | |
| R4a.06 | peak output current per channel | 4.4 | A | https://www.pololu.com/product/4035/specs | 06.12.2026 | "Default current limit with 5 V on SLEEP, determined by on-board resistors." |
| R4a.07 | current sense | 1.13 | V/A | https://www.pololu.com/product/4035/specs | 06.12.2026 | |
| R4a.08 | maximum PWM frequency | 100 | kHz | https://www.pololu.com/product/4035/specs | 06.12.2026 | |
| R4a.09 | minimum logic voltage | 1.8 | V | https://www.pololu.com/product/4035/specs | 06.12.2026 | |
| R4a.10 | maximum logic voltage | 5.5 | V | https://www.pololu.com/product/4035/specs | 06.12.2026 | |
| R4a.11 | power supply voltage VVM, recommended maximum | 37 | V | https://www.ti.com/lit/ds/symlink/drv8874.pdf | 06.12.2026 | TI SLVSF66A (revised December 2019), 6.3; min 4.5 |
| R4a.12 | peak output current IOUT, maximum | 6 | A | https://www.ti.com/lit/ds/symlink/drv8874.pdf | 06.12.2026 | 6.3; "Power dissipation and thermal limits must be observed" |
| R4a.13 | junction-to-ambient thermal resistance RθJA | 36.0 | °C/W | https://www.ti.com/lit/ds/symlink/drv8874.pdf | 06.12.2026 | 6.4, PWP (HTSSOP) 16 pins |
| R4a.14 | high-side MOSFET on resistance, typical | 100 | mΩ | https://www.ti.com/lit/ds/symlink/drv8874.pdf | 06.12.2026 | 6.5, VVM = 24 V, IO = 2 A, TJ = 25°C |
| R4a.15 | high-side MOSFET on resistance, maximum | 120 | mΩ | https://www.ti.com/lit/ds/symlink/drv8874.pdf | 06.12.2026 | same conditions |
| R4a.16 | low-side MOSFET on resistance, typical | 100 | mΩ | https://www.ti.com/lit/ds/symlink/drv8874.pdf | 06.12.2026 | VVM = 24 V, IO = –2 A, TJ = 25°C |
| R4a.17 | current mirror scaling factor AIPROPI | 450 | µA/A | https://www.ti.com/lit/ds/symlink/drv8874.pdf | 06.12.2026 | 6.5 |
| R4a.18 | overcurrent protection trip point IOCP, minimum | 6 | A | https://www.ti.com/lit/ds/symlink/drv8874.pdf | 06.12.2026 | 6.5; typical 10 |
| R4a.19 | thermal shutdown temperature TTSD, typical | 175 | °C | https://www.ti.com/lit/ds/symlink/drv8874.pdf | 06.12.2026 | 6.5; min 160, max 190 |
| R4a.20 | VM active mode current, typical | 3 | mA | https://www.ti.com/lit/ds/symlink/drv8874.pdf | 06.12.2026 | 6.5, VVM = 24 V; max 7 |

## 5. 12 V mains adapter: Mean Well GST40A12-P1J

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R5.01 | DC voltage | 12 | V | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | File Name: GST40A-SPEC 2026-04-03; "12V" |
| R5.02 | rated current | 3.34 | A | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | "3.34A"; current range "0 ~ 3.34A" |
| R5.03 | rated power (max.) | 40 | W | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | "40W" |
| R5.04 | ripple & noise (max.) | 120 | mVp-p | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | "120mVp-p" |
| R5.05 | voltage tolerance | ±3.0% | % | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | |
| R5.06 | efficiency (typ.) | 89.5 | % | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | "89.5%" |
| R5.07 | input voltage range | 90 ~ 264VAC | VAC | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | |
| R5.08 | hold up time (typ.) at 230 VAC | 50 | ms | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | "50ms / 230VAC" |
| R5.09 | leakage current (max.) | 0.75 | mA | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | "0.75mA / 240VAC" |
| R5.10 | overload protection | 105 ~ 150% rated output power | text | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | "Protection type : Hiccup mode, recovers automatically after fault condition is removed" |
| R5.11 | over voltage protection, 12 V model | 12.6 ~ 16.2V | V | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | "Protection type : Shut down o/p voltage, re-power on to recover" |
| R5.12 | working temperature | -30 ~ +70℃ | °C | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | "(Refer to "Derating Curve")"; printed "-30 ~ +70℃" |
| R5.13 | dimension | 125*50*31.5mm (L*W*H) | mm | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | |
| R5.14 | mass (packing) | 0.28 | Kg | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | "PACKING 0.28Kg; 40pcs/12.02Kg/1.04CUFT" |
| R5.15 | DC plug P1J outside diameter | 5.5 | mm | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | "Standard plug: P1J" drawing, p. 3, read from the rendered page; inside 2.1, length "11 ± 0.5mm" |
| R5.16 | DC plug P1J inside diameter | 2.1 | mm | https://www.meanwell.com/Upload/PDF/GST40A/GST40A-SPEC.PDF | 06.12.2026 | same drawing, p. 3, read from the rendered page |

## 5a. Alternative 12 V mains adapter of the same family: Mean Well GST25E12-P1J

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R5a.01 | DC voltage | 12 | V | https://www.meanwell.com/Upload/PDF/GST25E/GST25E-SPEC.PDF | 06.12.2026 | File Name: GST25E-SPEC 2026-04-03; "12V" |
| R5a.02 | rated current | 2.08 | A | https://www.meanwell.com/Upload/PDF/GST25E/GST25E-SPEC.PDF | 06.12.2026 | "2.08A"; current range "0 ~ 2.08A" |
| R5a.03 | rated power (max.) | 25 | W | https://www.meanwell.com/Upload/PDF/GST25E/GST25E-SPEC.PDF | 06.12.2026 | "25W" |
| R5a.04 | ripple & noise (max.) | 80 | mVp-p | https://www.meanwell.com/Upload/PDF/GST25E/GST25E-SPEC.PDF | 06.12.2026 | "80mVp-p" |
| R5a.05 | efficiency (typ.) | 86.5 | % | https://www.meanwell.com/Upload/PDF/GST25E/GST25E-SPEC.PDF | 06.12.2026 | "86.5%" |
| R5a.06 | input voltage range | 85 ~ 264VAC | VAC | https://www.meanwell.com/Upload/PDF/GST25E/GST25E-SPEC.PDF | 06.12.2026 | |
| R5a.07 | leakage current (max.) | 0.25 | mA | https://www.meanwell.com/Upload/PDF/GST25E/GST25E-SPEC.PDF | 06.12.2026 | "0.25mA / 240VAC" |
| R5a.08 | dimension | 79*54*33mm (L*W*H) | mm | https://www.meanwell.com/Upload/PDF/GST25E/GST25E-SPEC.PDF | 06.12.2026 | |
| R5a.09 | mass (packing) | 202.5 | g | https://www.meanwell.com/Upload/PDF/GST25E/GST25E-SPEC.PDF | 06.12.2026 | "PACKING 202.5g; 60pcs/13.2Kg/1.15CUFT" |
| R5a.10 | working temperature | -30 ~ +70℃ | °C | https://www.meanwell.com/Upload/PDF/GST25E/GST25E-SPEC.PDF | 06.12.2026 | printed "-30 ~ +70℃" |

## 6. Microcontroller board: Arduino UNO R3 (SKU A000066)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R6.01 | DC barrel jack voltage range VIN, minimum | 7 | V | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | datasheet "Modified: 19/11/2026", 2.2 Power Consumption |
| R6.02 | DC barrel jack voltage range VIN, maximum | 12 | V | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | 2.2; "The VIN input voltage can get up to 20V, but this is its absolute maximum rating, and we do not recommend to work up to that value." |
| R6.03 | VIN absolute maximum rating | 20 | V | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | note under 2.2 |
| R6.04 | USB connector voltage, maximum | 5.5 | V | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | 2.2 |
| R6.05 | AVR CPU clock | 16 | MHz | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | "AVR CPU at up to 16 MHz"; section 3.2 says "ATmega328P running at up to 20 MHz" |
| R6.06 | flash | 32 | kB | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | "32 kB Flash" |
| R6.07 | SRAM | 2 | kB | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | "2 kB SRAM" |
| R6.08 | EEPROM | 1 | kB | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | "1 kB EEPROM" |
| R6.09 | PWM channels | 6 | count | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | "Six PWM channels" |
| R6.10 | 16-bit timer/counters | 1 | count | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | "1x 16-bit Timer/Counter with a dedicated period register, input capture and compare channels" |
| R6.11 | 8-bit timer/counters | 2 | count | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | "2x 8-bit Timer/Counter" |
| R6.12 | thermal limits for the whole board | -40 °C (-40 °F) to 85 °C ( 185 °F) | °C | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | 2.1 "Conservative thermal limits for the whole board" |
| R6.13 | regulator and power jack | SPX1117M3-L-5 Regulator; Power jack 2.1x5.5mm | text | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | 3.1 Board Topology |

## 6a. Alternative microcontroller board: Arduino UNO R4 Minima (SKU ABX00080)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R6a.01 | input voltage from VIN pad / DC jack, minimum | 6 | V | https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf | 06.12.2026 | datasheet "Modified: 19/11/2026", 2 Recommended Operating Conditions |
| R6a.02 | input voltage from VIN pad / DC jack, typical | 7.0 | V | https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf | 06.12.2026 | 2 |
| R6a.03 | input voltage from VIN pad / DC jack, maximum | 24 | V | https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf | 06.12.2026 | 2; "Recommended input voltage (VIN) is 6-24 V" |
| R6a.04 | input voltage from USB connector, maximum | 5.5 | V | https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf | 06.12.2026 | 2; min 4.8, typ 5.0 |
| R6a.05 | operating temperature, maximum | 85 | °C | https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf | 06.12.2026 | 2; min -40, typ 25 |
| R6a.06 | microprocessor clock | 48 | MHz | https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf | 06.12.2026 | "48 MHz Arm® Cortex®-M4 microprocessor with a floating point unit (FPU)" |
| R6a.07 | flash | 256 | kB | https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf | 06.12.2026 | "256 kB Flash Memory" |
| R6a.08 | SRAM | 32 | kB | https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf | 06.12.2026 | "32 kB SRAM" |
| R6a.09 | data memory (EEPROM) | 8 | kB | https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf | 06.12.2026 | "8 kB Data Memory (EEPROM)" |
| R6a.10 | GPIO current | 8 | mA | https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf | 06.12.2026 | 9.3: "The GPIOs on the R7FA4M1AB3CFM#AA0 microcontroller can handle up to 8 mA." |
| R6a.11 | operating voltage | 5 | V | https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf | 06.12.2026 | "5 V operating voltage" |
| R6a.12 | digital pins (GPIO) | 14 | count | https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf | 06.12.2026 | "14x digital pins (GPIO), D0-D13" |
| R6a.13 | PWM pins | 6 | count | https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf | 06.12.2026 | "6x PWM pins: D3,D5,D6,D9,D10,D11" |

## 6b. Alternative microcontroller board: Arduino Nano (SKU A000005)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R6b.01 | clock frequency | 16 | MHz | https://docs.arduino.cc/resources/datasheets/A000005-datasheet.pdf | 06.12.2026 | datasheet "Modified: 19/11/2026"; "Achieve up to 16 MIPS for 16 MHz clock frequency" |
| R6b.02 | flash | 32 | kB | https://docs.arduino.cc/resources/datasheets/A000005-datasheet.pdf | 06.12.2026 | "32 kB of which 2 KB used by bootloader" |
| R6b.03 | internal SRAM | 2 | kB | https://docs.arduino.cc/resources/datasheets/A000005-datasheet.pdf | 06.12.2026 | "2 kB internal SRAM" |
| R6b.04 | EEPROM | 1 | kB | https://docs.arduino.cc/resources/datasheets/A000005-datasheet.pdf | 06.12.2026 | "1 kB EEPROM" |
| R6b.05 | digital I/O | 20 | count | https://docs.arduino.cc/resources/datasheets/A000005-datasheet.pdf | 06.12.2026 | "20 Digital" |
| R6b.06 | analog I/O | 8 | count | https://docs.arduino.cc/resources/datasheets/A000005-datasheet.pdf | 06.12.2026 | "8 Analog" |
| R6b.07 | PWM outputs | 6 | count | https://docs.arduino.cc/resources/datasheets/A000005-datasheet.pdf | 06.12.2026 | "6 PWM Output" |
| R6b.08 | unregulated external power supply | 7-15V | V | https://docs.arduino.cc/resources/datasheets/A000005-datasheet.pdf | 06.12.2026 | "7-15V unregulated external power supply (pin 30)" |
| R6b.09 | thermal limits for the whole board | -40 °C to 85 °C | °C | https://docs.arduino.cc/resources/datasheets/A000005-datasheet.pdf | 06.12.2026 | 2.1 |

## 7. Coupling: Ruland MCLX-8-6-F one-piece clamp style rigid coupling, 8 mm × 6 mm bores

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R7.01 | bore B1 | 8 | mm | https://docs.rs-online.com/354a/A700000014000263.pdf | 06.12.2026 | Ruland product datasheet as served by RS Components' document store; third-party copy |
| R7.02 | small bore B2 | 6 | mm | https://docs.rs-online.com/354a/A700000014000263.pdf | 06.12.2026 | third-party copy |
| R7.03 | outer diameter (OD) | 24 | mm | https://docs.rs-online.com/354a/A700000014000263.pdf | 06.12.2026 | third-party copy |
| R7.04 | length (L) | 35 | mm | https://docs.rs-online.com/354a/A700000014000263.pdf | 06.12.2026 | third-party copy |
| R7.05 | B1 max shaft penetration | 17.5 | mm | https://docs.rs-online.com/354a/A700000014000263.pdf | 06.12.2026 | B2 is also 17.5 mm; third-party copy |
| R7.06 | rated torque | 50 | Nm | https://docs.rs-online.com/354a/A700000014000263.pdf | 06.12.2026 | "Performance ratings are for guidance only."; third-party copy |
| R7.07 | moment of inertia | 8.233 x 10-6 | kg-m2 | https://docs.rs-online.com/354a/A700000014000263.pdf | 06.12.2026 | third-party copy; printed "8.233 x 10⁻⁶ kg-m²" (superscripts), unit cell in ASCII spelling |
| R7.08 | maximum speed | 4,000 | RPM | https://docs.rs-online.com/354a/A700000014000263.pdf | 06.12.2026 | third-party copy |
| R7.09 | weight | 0.231500 | lbs | https://docs.rs-online.com/354a/A700000014000263.pdf | 06.12.2026 | "Weight (lbs) 0.231500"; third-party copy |
| R7.10 | screw seating torque | 2.1 | Nm | https://docs.rs-online.com/354a/A700000014000263.pdf | 06.12.2026 | forged clamp screw M3; third-party copy |
| R7.11 | number of screws | 4 | count | https://docs.rs-online.com/354a/A700000014000263.pdf | 06.12.2026 | "4 ea"; third-party copy |
| R7.12 | full bearing support required, zero backlash | "Full Bearing Support Required? No"; "Zero-Backlash? Yes" | text | https://docs.rs-online.com/354a/A700000014000263.pdf | 06.12.2026 | material "1215 Carbon Steel Bar"; temperature "-40°F to 350°F (-40°C to 176°C)"; third-party copy |

## 7a. Alternative coupling: ServoCity 6mm to 8mm Clamping Shaft Coupler, SKU 625091

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R7a.01 | weight | 6.6 | g | https://www.servocity.com/6mm-to-8mm-clamping-shaft-coupler/ | 06.12.2026 | "0.23 oz (6.6g)" |
| R7a.02 | bore, small | 6 | mm | https://www.servocity.com/6mm-to-8mm-clamping-shaft-coupler/ | 06.12.2026 | "Bore 6mm to 8mm" |
| R7a.03 | bore, large | 8 | mm | https://www.servocity.com/6mm-to-8mm-clamping-shaft-coupler/ | 06.12.2026 | same line |
| R7a.04 | tapped holes with screws | 2 | count | https://www.servocity.com/6mm-to-8mm-clamping-shaft-coupler/ | 06.12.2026 | "two equally spaced 6-32 tapped holes with screws"; material aluminum |

## 8. Screw bearings: NSK 608ZZ1 deep groove ball bearing

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R8.01 | bore diameter d | 8 | mm | https://docs.rs-online.com/77ae/A700000014498677.pdf | 06.12.2026 | NSK product datasheet (created 2025/05/28) as served by RS Components' document store; third-party copy |
| R8.02 | outside diameter D | 22 | mm | https://docs.rs-online.com/77ae/A700000014498677.pdf | 06.12.2026 | third-party copy |
| R8.03 | width B | 7 | mm | https://docs.rs-online.com/77ae/A700000014498677.pdf | 06.12.2026 | third-party copy |
| R8.04 | basic dynamic load rating Cr | 3650 | N | https://docs.rs-online.com/77ae/A700000014498677.pdf | 06.12.2026 | third-party copy |
| R8.05 | basic static load rating C0r | 1370 | N | https://docs.rs-online.com/77ae/A700000014498677.pdf | 06.12.2026 | third-party copy |
| R8.06 | limiting speed, grease lubrication | 34000 | min-1 | https://docs.rs-online.com/77ae/A700000014498677.pdf | 06.12.2026 | third-party copy |
| R8.07 | mass approx. | 0.0122 | kg | https://docs.rs-online.com/77ae/A700000014498677.pdf | 06.12.2026 | third-party copy |
| R8.08 | number of balls z | 7 | count | https://docs.rs-online.com/77ae/A700000014498677.pdf | 06.12.2026 | third-party copy |
| R8.09 | ball diameter Dw | 3.969 | mm | https://docs.rs-online.com/77ae/A700000014498677.pdf | 06.12.2026 | third-party copy |
| R8.10 | diameter of shaft abutment db (max.) | 10.5 | mm | https://docs.rs-online.com/77ae/A700000014498677.pdf | 06.12.2026 | third-party copy |
| R8.11 | diameter of housing abutment Db (max.) | 19 | mm | https://docs.rs-online.com/77ae/A700000014498677.pdf | 06.12.2026 | third-party copy |

## 8a. Alternative screw bearing: NTN 608ZZC3/5K deep groove ball bearing

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R8a.01 | internal diameter d | 8 | mm | https://docs.rs-online.com/75cd/A700000014902713.pdf | 06.12.2026 | NTN Europe technical data sheet as served by RS Components' document store; third-party copy |
| R8a.02 | external diameter D | 22 | mm | https://docs.rs-online.com/75cd/A700000014902713.pdf | 06.12.2026 | third-party copy |
| R8a.03 | bearing/inner ring width B | 7 | mm | https://docs.rs-online.com/75cd/A700000014902713.pdf | 06.12.2026 | third-party copy |
| R8a.04 | dynamic load C | 3700000 | mN | https://docs.rs-online.com/75cd/A700000014902713.pdf | 06.12.2026 | third-party copy |
| R8a.05 | static load C0 | 1400000 | mN | https://docs.rs-online.com/75cd/A700000014902713.pdf | 06.12.2026 | third-party copy |
| R8a.06 | fatigue limit load Cu | 97000 | mN | https://docs.rs-online.com/75cd/A700000014902713.pdf | 06.12.2026 | third-party copy |
| R8a.07 | mass | 0,012 | kg | https://docs.rs-online.com/75cd/A700000014902713.pdf | 06.12.2026 | decimal comma as printed; third-party copy |
| R8a.08 | grease lubrication limit speed | 192000 | °/s | https://docs.rs-online.com/75cd/A700000014902713.pdf | 06.12.2026 | third-party copy |
| R8a.09 | min shoulder diameter IR da min | 10 | mm | https://docs.rs-online.com/75cd/A700000014902713.pdf | 06.12.2026 | third-party copy |
| R8a.10 | max shoulder diameter OR Da max | 20 | mm | https://docs.rs-online.com/75cd/A700000014902713.pdf | 06.12.2026 | third-party copy |

## 9. Frame stock: Framing Tech 20x20-05 aluminium T-slot profile (four 5 mm T-slots)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R9.01 | mass per length (weight) | 0.491 | kg/m | https://www.framingtech.com/products/metric-profiles/20mm-with-5mm-t-slot/20-x-20-05 | 06.12.2026 | "Weight 0.491 kg/m (0.330 lbs/ft)" |
| R9.02 | mass per length (weight), imperial | 0.330 | lbs/ft | https://www.framingtech.com/products/metric-profiles/20mm-with-5mm-t-slot/20-x-20-05 | 06.12.2026 | same line |
| R9.03 | section area | 1.82 | cm² | https://www.framingtech.com/products/metric-profiles/20mm-with-5mm-t-slot/20-x-20-05 | 06.12.2026 | page label "Surface Area 1.82 cm²" |
| R9.04 | moment of inertia I(x) | 0.74 | cm⁴ | https://www.framingtech.com/products/metric-profiles/20mm-with-5mm-t-slot/20-x-20-05 | 06.12.2026 | "I(x) = 0.74 cm⁴, I(y) = 0.74 cm⁴" |
| R9.05 | moment of inertia I(y) | 0.74 | cm⁴ | https://www.framingtech.com/products/metric-profiles/20mm-with-5mm-t-slot/20-x-20-05 | 06.12.2026 | same line |
| R9.06 | stock length | 3 | meters | https://www.framingtech.com/products/metric-profiles/20mm-with-5mm-t-slot/20-x-20-05 | 06.12.2026 | "Length 3 meters (118 in) (9.8 ft)" |
| R9.07 | T-slots | 4 | count | https://www.framingtech.com/products/metric-profiles/20mm-with-5mm-t-slot/20-x-20-05 | 06.12.2026 | "Has four 5mm T-slots" |
| R9.08 | material and finish | 6063-T6 Aluminum, Clear Anodized | text | https://www.framingtech.com/products/metric-profiles/20mm-with-5mm-t-slot/20-x-20-05 | 06.12.2026 | cross-references "0.0.448.05 / 20-2020 / 650045" |

## 9a. Alternative frame stock of the same family: Framing Tech 20x40-05 aluminium T-slot profile (six 5 mm T-slots)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R9a.01 | mass per length (weight) | 0.89 | kg/m | https://www.framingtech.com/shop/20x40-05-3m-20mm-x-40mm-t-slot-profile-6-5mm-tslots-403227 | 06.12.2026 | "Weight 0.89 kg/m (0.598 lbs/ft)" |
| R9a.02 | section area | 3.29 | cm² | https://www.framingtech.com/shop/20x40-05-3m-20mm-x-40mm-t-slot-profile-6-5mm-tslots-403227 | 06.12.2026 | page label "Surface Area 3.29 cm²" |
| R9a.03 | moment of inertia I(x) | 1.40 | cm⁴ | https://www.framingtech.com/shop/20x40-05-3m-20mm-x-40mm-t-slot-profile-6-5mm-tslots-403227 | 06.12.2026 | "I(x)= 1.40 cm⁴"; the page leaves the I(y) value blank |
| R9a.04 | stock length | 3 | meters | https://www.framingtech.com/shop/20x40-05-3m-20mm-x-40mm-t-slot-profile-6-5mm-tslots-403227 | 06.12.2026 | "Length 3 meters (118 inches)" |
| R9a.05 | T-slots | 6 | count | https://www.framingtech.com/shop/20x40-05-3m-20mm-x-40mm-t-slot-profile-6-5mm-tslots-403227 | 06.12.2026 | "Has six 5mm T-slots"; material 6063-T6 Aluminum |

## 11. Design givens: reference stage THK KR26 LM Guide Actuator, model KR2602A (ball screw lead 2 mm, A type, direct motor coupling)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R11.01 | reference stage payload (maximum load capacity, horizontal), KR26, ball screw lead 2 mm | 27.5 | kg | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | catalogue No. 209-18E p. 9 "Series Overview", column "Maximum load capacity (kg)", Horizontal; footnote: the mass at the motor's rated speed and 0.15 G for leads under 10 mm; reference product's own document |
| R11.02 | reference stage travel (stroke with 1 block, A type), maximum | 210 | mm | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 32 "Motor Selection Information", column "Stroke (mm)"; printed "60 to 210", split; reference product's own document |
| R11.03 | reference stage travel (stroke with 1 block, A type), minimum | 60 | mm | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | same cell; printed "60 to 210", split; reference product's own document |
| R11.04 | ball screw lead | 2 | mm | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 31 "Basic Specifications", Ball screw, row "Ball screw lead (mm)", first column (the other column is the 6 mm lead); reference product's own document |
| R11.05 | ball screw shaft length, lower end of the stated range | 190 | mm | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 32 "Motor Selection Information", Ball screw, column "Shaft length (mm)"; printed "190 to 340", split; the range is given beside strokes 60 to 210; reference product's own document |
| R11.06 | ball screw shaft length, upper end of the stated range | 340 | mm | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | same cell; printed "190 to 340", split; reference product's own document |
| R11.07 | LM Guide carriage mass (block mass), A type (1 block) | 0.19 | kg | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 32 "Motor Selection Information", LM Guide, "Moving part mass (kg)", column "Block mass"; printed "A type: 0.19 B type: 0.38", split; reference product's own document |
| R11.08 | LM Guide basic dynamic load rating C | 7240 | N | https://www.thk.com/us/en/products/lm_guide_actuator/full_ball/kr26/ab_direct_cover | 06.12.2026 | THK product page "Models KR26-A/KR26-B With Cover, Direct Motor Coupling": "LM guide unit basic load ratings(N) : Basic dynamic load rating 7240"; the KR catalogue (p. 31) states it per block; reference product's own document |
| R11.09 | LM Guide basic static load rating C0 | 12150 | N | https://www.thk.com/us/en/products/lm_guide_actuator/full_ball/kr26/ab_direct_cover | 06.12.2026 | same page and line: "Basic static load rating 12150"; reference product's own document |
| R11.10 | LM Guide total moving part mass, A type (1 block) | 0.28 | kg | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 32, "Moving part mass (kg)", column "Total mass"; printed "A type: 0.28 B type: 0.56", split; reference product's own document |
| R11.11 | LM Guide sub-table mass, A type (1 block) | 0.09 | kg | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 32, "Moving part mass (kg)", column "Sub-table mass"; printed "A type: 0.09 B type: 0.18", split; reference product's own document |
| R11.12 | LM Guide mass per length | 3.9 | kg/m | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 31 "Basic Specifications", LM Guide, row "Mass (kg/m)"; reference product's own document |
| R11.13 | ball screw basic dynamic load rating Ca, 2 mm lead, normal or high accuracy grade | 2,350 | N | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 31 "Basic Specifications", Ball screw, "Basic dynamic load rating Ca (N)"; reference product's own document |
| R11.14 | ball screw basic static load rating C0a, 2 mm lead, normal or high accuracy grade | 4,020 | N | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 31 "Basic Specifications", Ball screw, "Basic static load rating C0a (N)"; reference product's own document |
| R11.15 | maximum load capacity, wall-mounted, KR26, ball screw lead 2 mm | 22 | kg | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 9 "Series Overview", column "Maximum load capacity (kg)", Wall-mounted; reference product's own document |
| R11.16 | estimated motor capacity, KR26 | 50 | W | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 9 "Series Overview", column "Estimated motor capacity (W)"; reference product's own document |
| R11.17 | maximum speed, ball screw lead 2 mm | 200 | mm/s | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 33 dimension table, row "Maximum speed (mm/s)", Ball screw lead: 2 mm; reference product's own document |
| R11.18 | outer rail length L, stroke 210 mm (A type) | 300 | mm | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 33 dimension table, "Dimensions (mm)", row L, column of stroke 210; reference product's own document |
| R11.19 | actuator mass, stroke 210 mm (A type) | 1.87 | kg | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 33 dimension table, row "Mass (kg)", column of stroke 210; reference product's own document |
| R11.20 | permissible input torque, direct coupling, 2 mm lead | 0.62 | N·m | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 31 "Basic Specifications", row "Permissible input torque (N·m)", Direct coupling; reference product's own document |
| R11.21 | backlash, normal grade | 0.02 | mm | https://tech.thk.com/upload/catalog_claim/pdf/209e_kr.pdf | 06.12.2026 | p. 31 "Accuracy", Normal grade (no symbol), row "Backlash (mm)"; reference product's own document |
