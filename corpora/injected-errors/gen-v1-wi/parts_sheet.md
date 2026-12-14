**Stand-in design, not the reference solution. Winch: a hand-switched 12 V battery winch built from Pololu 37D gearmotors, Pololu motor driver carriers, Bioenno LiFePO4 packs, Littelfuse ATO blade fuses, Samson AmSteel-Blue rope, goBILDA flanged ball bearings, a goBILDA drum and RS PRO aluminium strut profile; design givens from the Tiger BHW Brake Hand Winch, model BHW-0800.**

# Parts sheet, battery winch stand-in

Choice of parts: every part was chosen because its maker publishes its figures on a page or PDF that could be read on 06.12.2026. Pololu publishes a spec tab for each 37D gearmotor and each motor driver carrier, Bioenno publishes a user manual with a specification summary for each battery pack, Littelfuse's ATO sheet gives each fuse rating with its resistance and melting I²t, Samson publishes a diameter-by-diameter strength table for AmSteel-Blue (a Dyneema rope), goBILDA names each bearing's and drum's dimensions in the product title and gives its weight, and RS publishes a datasheet with mass per metre for each RS PRO strut profile. The winch has no design choice beyond the parts, so each part role carries alternatives from the same maker's family, in sections suffixed with a letter.

Conventions: every row has an id of the form R, section, dot, row number. Values are copied with the source's own unit. Where the source writes a figure fused to its unit (for example "14.6V" or "12A"), the figure is split from the unit. Where one source cell holds two figures (for example "12V, 6Ah"), each figure is its own row. Where the unit cell's characters differ from the unit as printed (a trailing full stop, a superscript, an inch mark or letter case), the note quotes the printed text. Values from product titles are cited to the product page that carries the title. A number no source states is not on this sheet. All sources were retrieved on 06.12.2026.

Source keys (full URLs are in every row):
- Pololu 37D gearmotor spec tabs: https://www.pololu.com/product/4753/specs and the pages for items 4755 and 4756
- Pololu motor driver spec tabs: https://www.pololu.com/product/1451/specs and the pages for items 2991 and 2992
- Bioenno user manuals: https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1206A_User_Manual_rev_04_23_2019.pdf and the manuals for BLF-1203A and BLF-1212A
- Littelfuse ATO 257 sheet: https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf
- Samson AmSteel-Blue: https://www.samsonrope.com/amsteel--blue
- Tiger BHW Brake Hand Winch: https://tigerlifting.com/products/bhw-brake-hand-winch/

## 1. Gearmotor: Pololu 50:1 Metal Gearmotor 37Dx70L mm 12V with 64 CPR Encoder (Helical Pinion) (item #4753)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R1.01 | size | 37D × 70L | mm | https://www.pololu.com/product/4753/specs | 06.12.2026 | footnote: "Length measurement is from gearbox face plate to back of encoder cap (it does not include the output shaft)." |
| R1.02 | weight | 205 | g | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R1.03 | shaft diameter | 6 | mm | https://www.pololu.com/product/4753/specs | 06.12.2026 | footnote: "D shaft." |
| R1.04 | gear ratio | 50:1 | ratio | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R1.05 | no-load speed @ 12V | 200 | rpm | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R1.06 | no-load current @ 12V | 0.2 | A | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R1.07 | stall current @ 12V | 5.5 | A | https://www.pololu.com/product/4753/specs | 06.12.2026 | footnote: "Stalling is likely to damage the gearmotor. Stall parameters come from a theoretical extrapolation of performance at loads far from stall." |
| R1.08 | stall torque @ 12V | 21 | kg·cm | https://www.pololu.com/product/4753/specs | 06.12.2026 | same stall footnote |
| R1.09 | max output power @ 12V | 10 | W | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R1.10 | no-load speed @ 6V | 100 | rpm | https://www.pololu.com/product/4753/specs | 06.12.2026 | footnote: "This motor will run at 6 V but is intended for operation at 12 V." |
| R1.11 | no-load current @ 6V | 0.15 | A | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R1.12 | stall current @ 6V | 3.0 | A | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R1.13 | stall torque @ 6V | 12 | kg·cm | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R1.14 | max efficiency @ 12V | 51 | % | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R1.15 | speed at max efficiency | 180 | rpm | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R1.16 | torque at max efficiency | 2.2 | kg·cm | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R1.17 | current at max efficiency | 0.66 | A | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R1.18 | output power at max efficiency | 4.0 | W | https://www.pololu.com/product/4753/specs | 06.12.2026 | |
| R1.19 | lead length | 20 | cm | https://www.pololu.com/product/4753/specs | 06.12.2026 | footnote: "May vary by a few centimeters." |
| R1.20 | encoder resolution | 64 | CPR | https://www.pololu.com/product/4753/specs | 06.12.2026 | |

## 1a. Alternative gearmotor: Pololu Metal Gearmotor with 64 CPR Encoder (Helical Pinion) (item #4755)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R1a.01 | size | 37D × 72.5L | mm | https://www.pololu.com/product/4755/specs | 06.12.2026 | same length footnote as item #4753 |
| R1a.02 | weight | 210 | g | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.03 | shaft diameter | 6 | mm | https://www.pololu.com/product/4755/specs | 06.12.2026 | "D shaft." |
| R1a.04 | gear ratio | 102.08:1 | ratio | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.05 | no-load speed @ 12V | 100 | rpm | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.06 | no-load current @ 12V | 0.2 | A | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.07 | stall current @ 12V | 5.5 | A | https://www.pololu.com/product/4755/specs | 06.12.2026 | stall footnote as item #4753 |
| R1a.08 | stall torque @ 12V | 34 | kg·cm | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.09 | max output power @ 12V | 8 | W | https://www.pololu.com/product/4755/specs | 06.12.2026 | footnote: "This is the output power at the maximum recommended operating load of 10 kg⋅cm; higher power might be achievable for brief durations at higher loads" |
| R1a.10 | maximum recommended operating load | 10 | kg⋅cm | https://www.pololu.com/product/4755/specs | 06.12.2026 | from the max output power footnote |
| R1a.11 | no-load speed @ 6V | 49 | rpm | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.12 | no-load current @ 6V | 0.15 | A | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.13 | stall current @ 6V | 3.0 | A | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.14 | stall torque @ 6V | 21 | kg·cm | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.15 | max efficiency @ 12V | 44 | % | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.16 | speed at max efficiency | 87 | rpm | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.17 | torque at max efficiency | 4.2 | kg·cm | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.18 | current at max efficiency | 0.72 | A | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.19 | output power at max efficiency | 3.8 | W | https://www.pololu.com/product/4755/specs | 06.12.2026 | |
| R1a.20 | lead length | 20 | cm | https://www.pololu.com/product/4755/specs | 06.12.2026 | "May vary by a few centimeters." |
| R1a.21 | encoder resolution | 64 | CPR | https://www.pololu.com/product/4755/specs | 06.12.2026 | |

## 1b. Alternative gearmotor: Pololu Metal Gearmotor with 64 CPR Encoder (Helical Pinion) (item #4756)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R1b.01 | size | 37D × 72.5L | mm | https://www.pololu.com/product/4756/specs | 06.12.2026 | same length footnote as item #4753 |
| R1b.02 | weight | 210 | g | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.03 | shaft diameter | 6 | mm | https://www.pololu.com/product/4756/specs | 06.12.2026 | "D shaft." |
| R1b.04 | gear ratio | 131.25:1 | ratio | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.05 | no-load speed @ 12V | 76 | rpm | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.06 | no-load current @ 12V | 0.2 | A | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.07 | stall current @ 12V | 5.5 | A | https://www.pololu.com/product/4756/specs | 06.12.2026 | stall footnote as item #4753 |
| R1b.08 | stall torque @ 12V | 45 | kg·cm | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.09 | max output power @ 12V | 6 | W | https://www.pololu.com/product/4756/specs | 06.12.2026 | footnote: "This is the output power at the maximum recommended operating load of 10 kg⋅cm" |
| R1b.10 | maximum recommended operating load | 10 | kg⋅cm | https://www.pololu.com/product/4756/specs | 06.12.2026 | from the max output power footnote |
| R1b.11 | no-load speed @ 6V | 38 | rpm | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.12 | no-load current @ 6V | 0.15 | A | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.13 | stall current @ 6V | 3.0 | A | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.14 | stall torque @ 6V | 28 | kg·cm | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.15 | max efficiency @ 12V | 45 | % | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.16 | speed at max efficiency | 66 | rpm | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.17 | torque at max efficiency | 6.0 | kg·cm | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.18 | current at max efficiency | 0.74 | A | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.19 | output power at max efficiency | 4.1 | W | https://www.pololu.com/product/4756/specs | 06.12.2026 | |
| R1b.20 | lead length | 20 | cm | https://www.pololu.com/product/4756/specs | 06.12.2026 | "May vary by a few centimeters." |
| R1b.21 | encoder resolution | 64 | CPR | https://www.pololu.com/product/4756/specs | 06.12.2026 | |

## 2. Motor driver: Pololu VNH5019 Motor Driver Carrier (item #1451)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R2.01 | size | 1.50″ × 1.1″ × 0.30″ | in | https://www.pololu.com/product/1451/specs | 06.12.2026 | printed "1.50″ × 1.1″ × 0.30″"; footnote: "Without included headers." Boards before December 2014 are 0.37″ tall |
| R2.02 | weight | 6.5 | g | https://www.pololu.com/product/1451/specs | 06.12.2026 | "Without included headers." |
| R2.03 | motor driver | VNH5019 | text | https://www.pololu.com/product/1451/specs | 06.12.2026 | |
| R2.04 | motor channels | 1 | count | https://www.pololu.com/product/1451/specs | 06.12.2026 | |
| R2.05 | minimum operating voltage | 5.5 | V | https://www.pololu.com/product/1451/specs | 06.12.2026 | |
| R2.06 | maximum operating voltage | 24 | V | https://www.pololu.com/product/1451/specs | 06.12.2026 | footnote: "Not recommended for use with 24V batteries." |
| R2.07 | continuous output current per channel | 12 | A | https://www.pololu.com/product/1451/specs | 06.12.2026 | |
| R2.08 | peak output current per channel | 30 | A | https://www.pololu.com/product/1451/specs | 06.12.2026 | |
| R2.09 | current sense | 0.14 | V/A | https://www.pololu.com/product/1451/specs | 06.12.2026 | |
| R2.10 | maximum PWM frequency | 20 | kHz | https://www.pololu.com/product/1451/specs | 06.12.2026 | |
| R2.11 | reverse voltage protection limit | -16 | V | https://www.pololu.com/product/1451/specs | 06.12.2026 | footnote to "Reverse voltage protection?: Y": "To -16 V. Connecting supplies over 16 V in reverse can damage the motor driver." |

## 2a. Alternative motor driver: Pololu G2 High-Power Motor Driver (item #2991)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R2a.01 | size | 1.3″ × 0.8″ | in | https://www.pololu.com/product/2991/specs | 06.12.2026 | printed "1.3″ × 0.8″" |
| R2a.02 | weight | 3.3 | g | https://www.pololu.com/product/2991/specs | 06.12.2026 | footnote: "Without included connectors." |
| R2a.03 | motor channels | 1 | count | https://www.pololu.com/product/2991/specs | 06.12.2026 | |
| R2a.04 | minimum operating voltage | 6.5 | V | https://www.pololu.com/product/2991/specs | 06.12.2026 | |
| R2a.05 | maximum operating voltage | 30 | V | https://www.pololu.com/product/2991/specs | 06.12.2026 | footnote: "Absolute maximum; higher voltages can permanently destroy the motor driver." |
| R2a.06 | recommended maximum operating voltage | 24 | V | https://www.pololu.com/product/2991/specs | 06.12.2026 | footnote: "Recommended maximum is approximately 24 V, which leaves a safety margin for ripple voltage on the supply line. Not recommended for use with 24V batteries." |
| R2a.07 | continuous output current per channel | 17 | A | https://www.pololu.com/product/2991/specs | 06.12.2026 | footnote: "Typical results with 100% duty cycle at room temperature." |
| R2a.08 | current sense | 0.02 | V/A | https://www.pololu.com/product/2991/specs | 06.12.2026 | |
| R2a.09 | maximum PWM frequency | 100 | kHz | https://www.pololu.com/product/2991/specs | 06.12.2026 | |
| R2a.10 | minimum logic voltage | 1.8 | V | https://www.pololu.com/product/2991/specs | 06.12.2026 | |
| R2a.11 | maximum logic voltage | 5.5 | V | https://www.pololu.com/product/2991/specs | 06.12.2026 | |

## 2b. Alternative motor driver: Pololu G2 High-Power Motor Driver (item #2992)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R2b.01 | size | 1.3″ × 0.8″ | in | https://www.pololu.com/product/2992/specs | 06.12.2026 | printed "1.3″ × 0.8″" |
| R2b.02 | weight | 3.3 | g | https://www.pololu.com/product/2992/specs | 06.12.2026 | footnote: "Without included connectors." |
| R2b.03 | motor channels | 1 | count | https://www.pololu.com/product/2992/specs | 06.12.2026 | |
| R2b.04 | minimum operating voltage | 6.5 | V | https://www.pololu.com/product/2992/specs | 06.12.2026 | |
| R2b.05 | maximum operating voltage | 40 | V | https://www.pololu.com/product/2992/specs | 06.12.2026 | footnote: "Absolute maximum; higher voltages can permanently destroy the motor driver." |
| R2b.06 | recommended maximum operating voltage | 34 | V | https://www.pololu.com/product/2992/specs | 06.12.2026 | footnote: "Recommended maximum is approximately 34 V, which leaves a safety margin for ripple voltage on the supply line." |
| R2b.07 | continuous output current per channel | 13 | A | https://www.pololu.com/product/2992/specs | 06.12.2026 | footnote: "Typical results with 100% duty cycle at room temperature." |
| R2b.08 | current sense | 0.04 | V/A | https://www.pololu.com/product/2992/specs | 06.12.2026 | |
| R2b.09 | maximum PWM frequency | 100 | kHz | https://www.pololu.com/product/2992/specs | 06.12.2026 | |
| R2b.10 | minimum logic voltage | 1.8 | V | https://www.pololu.com/product/2992/specs | 06.12.2026 | |
| R2b.11 | maximum logic voltage | 5.5 | V | https://www.pololu.com/product/2992/specs | 06.12.2026 | |

## 3. Battery pack: Bioenno Power BLF-1206A LiFePO4 battery, 12 V 6 Ah

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R3.01 | nominal voltage | 12 | V | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1206A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "Battery nominal voltage and capacity: 12V, 6Ah"; user manual last revised 04/23/2019, on Bioenno's store file host; the product page at bioennopower.com could not be fetched (HTTP 429) on 05.12.2026 |
| R3.02 | capacity | 6 | Ah | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1206A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | same cell "12V, 6Ah" |
| R3.03 | charging voltage | 14.6 | V | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1206A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "14.6V" |
| R3.04 | charging current | 2 | A | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1206A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "2A"; the charging instructions say "The charging current should be between 2A to 5A." |
| R3.05 | open circuit voltage range | 10-14.6 | VDC | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1206A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "10-14.6VDC" |
| R3.06 | maximum continuous discharge current | 12 | A | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1206A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "12A" |
| R3.07 | maximum peak pulse current | 24 | A | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1206A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "24A (2 sec.)" |
| R3.08 | maximum load power | 144 | watts | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1206A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | "Please make sure your electrical load consumes a current less than 12A continuous and 144 watts of power." |
| R3.09 | weight | 0.7 | kg | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1206A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | printed "1.4 lbs. (0.7 kg.)" |
| R3.10 | dimensions | 108 x 64 x 69 | mm | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1206A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "4.4 in. x 2.6 in. x 2.8 in. (108 mm x 64 mm x 69 mm)" |
| R3.11 | operating temperature | - 10°C to 60°C | °C | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1206A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | |
| R3.12 | protection | Overcharge, overdischarge, overcurrent, temperature, balancing | text | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1206A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | "Protection: PCM/BMS"; FAQ: past the rated continuous current "the PCM shuts off the battery after 2 sec." |

## 3a. Alternative battery pack: Bioenno Power BLF-1203A LiFePO4 battery, 12 V 3 Ah

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R3a.01 | nominal voltage | 12 | V | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1203A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "12V, 3Ah" |
| R3a.02 | capacity | 3 | Ah | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1203A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | same cell |
| R3a.03 | charging voltage | 14.6 | V | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1203A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "14.6V" |
| R3a.04 | charging current | 2A-3A | A | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1203A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | |
| R3a.05 | maximum continuous discharge current | 7 | A | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1203A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "7A" |
| R3a.06 | maximum peak pulse current | 14 | A | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1203A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "14A (2 sec.)" |
| R3a.07 | maximum load power | 84 | watts | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1203A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | "less than 7A continuous and 84 watts of power" |
| R3a.08 | weight | 0.63 | kg | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1203A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | printed "0.8 lbs. (0.63 kg.)"; the two figures in that cell do not agree with each other, and both are copied as printed |
| R3a.09 | weight (imperial) | 0.8 | lbs | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1203A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | printed "0.8 lbs."; same cell "0.8 lbs. (0.63 kg.)" |
| R3a.10 | dimensions | 68 x 54 x 72 | mm | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1203A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "2.6 in. x 2.2 in. x 2.6 in. (68 mm x 54 mm x 72 mm)" |

## 3b. Alternative battery pack: Bioenno Power BLF-1212A LiFePO4 battery, 12 V 12 Ah

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R3b.01 | nominal voltage | 12 | V | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1212A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "12V, 12Ah" |
| R3b.02 | capacity | 12 | Ah | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1212A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | same cell |
| R3b.03 | charging voltage | 14.6 | V | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1212A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "14.6V" |
| R3b.04 | charging current | 2 | A | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1212A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "2A" |
| R3b.05 | maximum continuous discharge current | 20 | A | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1212A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "20A" |
| R3b.06 | maximum peak pulse current | 40 | A | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1212A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "40A (2 sec.)" |
| R3b.07 | maximum load power | 240 | watts | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1212A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | "less than 20A continuous and 240 watts of power" |
| R3b.08 | weight | 1.5 | kg | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1212A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "3.3 lbs. (1.5 kg)" |
| R3b.09 | dimensions | 215 x 56 x 79 | mm | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1212A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | cell "8.5 in. x 2.2 in. x 3.1 in. (215 mm x 56 mm x 79 mm)" |
| R3b.10 | series connection | This battery will not operate in series configuration. | text | https://cdn.shopify.com/s/files/1/0219/0154/files/BLF-1212A_User_Manual_rev_04_23_2019.pdf | 06.12.2026 | |

## 4. Fuse: Littelfuse ATO fast-acting blade fuse, 257 series, 10 A (catalog 257 010)

All rows in this section and its alternatives cite the Littelfuse "Blade Terminal & Special Purpose Fuses, ATO® Fuse Fast-Acting Type" sheet (257 series). Source caveat: this is Littelfuse's sheet as hosted by RS Components; littelfuse.com refused automated access on 05.12.2026, so no newer revision was checked.

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R4.01 | ampere rating | 10 | A | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | ordering table, catalog number 257 010, body colour Red; SOURCE CAVEAT: third-party copy of Littelfuse's 257 series sheet, hosted by RS Components; littelfuse.com refused automated access on 05.12.2026, so no newer revision was checked |
| R4.02 | voltage rating | 32 | VDC | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | ordering table, column "Voltage Rating (VDC)"; third-party copy, mirror caveat as for the first fuse row |
| R4.03 | nominal cold resistance | 0.0077 | Ohms | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | ordering table; third-party copy, mirror caveat as for the first fuse row |
| R4.04 | minimum melting I²t | 115 | A2 Sec. | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | printed "A² Sec."; ordering table, column "Minimum Melting I 2 t (A2 Sec.)"; third-party copy, mirror caveat as for the first fuse row |
| R4.05 | interrupting rating | 1000 | A | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | cell "INTERRUPTING RATING: 1000A @ 32VDC"; third-party copy, mirror caveat as for the first fuse row |
| R4.06 | opening time at 110% of ampere rating | 100 Hours Minimum | text | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | electrical characteristics, 1–40 Amp; third-party copy, mirror caveat as for the first fuse row |
| R4.07 | opening time at 200% of ampere rating | .15 sec., Min.; 5 sec., Max. | text | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | electrical characteristics, 3 – 40 Amp; third-party copy, mirror caveat as for the first fuse row |
| R4.08 | opening time at 350% of ampere rating | .080 sec., Min.; 0.5 sec., Max. | text | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | electrical characteristics, 3 – 40 Amp; third-party copy, mirror caveat as for the first fuse row |

## 4a. Alternative fuses: Littelfuse ATO 257 series, 15 A, 20 A and 25 A (catalog 257 015, 257 020, 257 025)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R4a.01 | 257 015 ampere rating | 15 | A | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | body colour Blue, voltage rating 32 VDC; third-party copy, mirror caveat as for the first fuse row |
| R4a.02 | 257 015 nominal cold resistance | 0.0048 | Ohms | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | third-party copy, mirror caveat as for the first fuse row |
| R4a.03 | 257 015 minimum melting I²t | 340 | A2 Sec. | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | printed "A² Sec."; third-party copy, mirror caveat as for the first fuse row |
| R4a.04 | 257 020 ampere rating | 20 | A | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | body colour Yellow, voltage rating 32 VDC; third-party copy, mirror caveat as for the first fuse row |
| R4a.05 | 257 020 nominal cold resistance | 0.0033 | Ohms | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | third-party copy, mirror caveat as for the first fuse row |
| R4a.06 | 257 020 minimum melting I²t | 520 | A2 Sec. | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | printed "A² Sec."; third-party copy, mirror caveat as for the first fuse row |
| R4a.07 | 257 025 ampere rating | 25 | A | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | body colour Natural, voltage rating 32 VDC; third-party copy, mirror caveat as for the first fuse row |
| R4a.08 | 257 025 nominal cold resistance | 0.0025 | Ohms | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | third-party copy, mirror caveat as for the first fuse row |
| R4a.09 | 257 025 minimum melting I²t | 1080 | A2 Sec. | https://assets.rs-online.com/v1698936282/Datasheets/681cc411c267c0f30ba69238f150b741.pdf | 06.12.2026 | printed "A² Sec."; third-party copy, mirror caveat as for the first fuse row |

## 5. Rope: Samson AmSteel-Blue (product code 872), 2.5 mm

All rows in this section and its alternatives are from the product page's "Specifications" table (imperial and metric). The page's footnote says that ISO strength specifications are for unspliced rope and all other strength specifications are for spliced rope.

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R5.01 | diameter | 2.5 | mm | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "MM"; imperial 7/64; 8-strand construction at this size (page footnote) |
| R5.02 | circumference | 7.5 | mm | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "MM" |
| R5.03 | weight per 100 m | 0.45 | kg | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "KG" |
| R5.04 | weight per 100 ft | 0.3 | lbs | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "LBS" |
| R5.05 | average strength | 730 | kg | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "KG"; spliced rope |
| R5.06 | minimum strength | 650 | kg | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "KG"; spliced rope |
| R5.07 | ISO 2307 strength | 0.73 | metric tons | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "METRIC TONS"; unspliced rope |
| R5.08 | average strength (imperial) | 1,600 | lbs | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "LBS"; spliced rope |
| R5.09 | minimum strength (imperial) | 1,400 | lbs | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "LBS"; spliced rope |

## 5a. Alternative rope: Samson AmSteel-Blue, 3 mm

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R5a.01 | diameter | 3 | mm | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "MM"; column "DIAM. (MM)"; imperial "DIAM. (INCH)" 1/8 |
| R5a.02 | circumference | 9 | mm | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "MM"; column "CIRC. (MM)" |
| R5a.03 | weight per 100 m | 0.74 | kg | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "KG"; column "WEIGHT PER 100 M (KG)" |
| R5a.04 | weight per 100 ft | 0.5 | lbs | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "LBS"; column "WEIGHT PER 100 FT. (LBS)" |
| R5a.05 | average strength | 1,100 | kg | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "KG"; column "AVG. STRENGTH (KG)"; spliced rope |
| R5a.06 | minimum strength | 1,000 | kg | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "KG"; column "MIN. STRENGTH (KG)"; spliced rope |
| R5a.07 | ISO 2307 strength | 1.1 | metric tons | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "METRIC TONS"; column "ISO 2307 STRENGTH (METRIC TONS)"; unspliced rope |
| R5a.08 | average strength (imperial) | 2,500 | lbs | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "LBS"; column "AVG. STRENGTH (LBS)"; spliced rope |
| R5a.09 | minimum strength (imperial) | 2,300 | lbs | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "LBS"; column "MIN. STRENGTH (LBS)"; spliced rope |

## 5b. Alternative rope: Samson AmSteel-Blue, 4 mm

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R5b.01 | diameter | 4 | mm | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "MM"; imperial 5/32 |
| R5b.02 | circumference | 12 | mm | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "MM" |
| R5b.03 | weight per 100 m | 1.1 | kg | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "KG" |
| R5b.04 | weight per 100 ft | 0.75 | lbs | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "LBS" |
| R5b.05 | average strength | 1,800 | kg | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "KG"; spliced rope |
| R5b.06 | minimum strength | 1,600 | kg | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "KG"; spliced rope |
| R5b.07 | ISO 2307 strength | 1.8 | metric tons | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "METRIC TONS"; unspliced rope |
| R5b.08 | average strength (imperial) | 4,000 | lbs | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "LBS"; spliced rope |
| R5b.09 | minimum strength (imperial) | 3,600 | lbs | https://www.samsonrope.com/amsteel--blue | 06.12.2026 | printed "LBS"; spliced rope |

## 6. Drum bearings: goBILDA 32mm ID Flanged Ball Bearing (39mm OD, 5mm Thickness) (SKU 1601-0039-0032)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R6.01 | inside diameter | 32 | mm | https://www.gobilda.com/32mm-id-flanged-ball-bearing-39mm-od-5mm-thickness/ | 06.12.2026 | product title "32mm ID Flanged Ball Bearing (39mm OD, 5mm Thickness)" |
| R6.02 | outside diameter | 39 | mm | https://www.gobilda.com/32mm-id-flanged-ball-bearing-39mm-od-5mm-thickness/ | 06.12.2026 | product title |
| R6.03 | thickness | 5 | mm | https://www.gobilda.com/32mm-id-flanged-ball-bearing-39mm-od-5mm-thickness/ | 06.12.2026 | product title |
| R6.04 | weight | 10 | g | https://www.gobilda.com/32mm-id-flanged-ball-bearing-39mm-od-5mm-thickness/ | 06.12.2026 | spec "Weight: 10g" |
| R6.05 | material | High-Carbon Steel | text | https://www.gobilda.com/32mm-id-flanged-ball-bearing-39mm-od-5mm-thickness/ | 06.12.2026 | |

## 6a. Alternative bearing: goBILDA 12mm ID Flanged Ball Bearing (32mm OD, 10mm Thickness) (SKU 1601-1032-0012)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R6a.01 | inside diameter | 12 | mm | https://www.gobilda.com/12mm-id-flanged-ball-bearing-32mm-od-10mm-thickness/ | 06.12.2026 | product title "12mm ID Flanged Ball Bearing (32mm OD, 10mm Thickness)" |
| R6a.02 | outside diameter | 32 | mm | https://www.gobilda.com/12mm-id-flanged-ball-bearing-32mm-od-10mm-thickness/ | 06.12.2026 | product title |
| R6a.03 | thickness | 10 | mm | https://www.gobilda.com/12mm-id-flanged-ball-bearing-32mm-od-10mm-thickness/ | 06.12.2026 | product title |
| R6a.04 | weight | 36 | g | https://www.gobilda.com/12mm-id-flanged-ball-bearing-32mm-od-10mm-thickness/ | 06.12.2026 | spec "Weight: 36g" |

## 6b. Alternative bearing: goBILDA 1611 Series Flanged Ball Bearing (8mm ID x 14mm OD, 5mm Thickness) - 2 Pack (SKU 1611-0514-0008)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R6b.01 | inside diameter | 8 | mm | https://www.gobilda.com/1611-series-flanged-ball-bearing-8mm-id-x-14mm-od-5mm-thickness-2-pack/ | 06.12.2026 | product title |
| R6b.02 | outside diameter | 14 | mm | https://www.gobilda.com/1611-series-flanged-ball-bearing-8mm-id-x-14mm-od-5mm-thickness-2-pack/ | 06.12.2026 | product title |
| R6b.03 | thickness | 5 | mm | https://www.gobilda.com/1611-series-flanged-ball-bearing-8mm-id-x-14mm-od-5mm-thickness-2-pack/ | 06.12.2026 | product title |
| R6b.04 | weight | 3 | g | https://www.gobilda.com/1611-series-flanged-ball-bearing-8mm-id-x-14mm-od-5mm-thickness-2-pack/ | 06.12.2026 | spec "3g Each" |
| R6b.05 | bearings per pack | 2 | count | https://www.gobilda.com/1611-series-flanged-ball-bearing-8mm-id-x-14mm-od-5mm-thickness-2-pack/ | 06.12.2026 | product title "- 2 Pack" |

## 6c. Alternative bearing: goBILDA 1611 Series Flanged Ball Bearing (6mm ID x 14mm OD, 5mm Thickness) - 2 Pack (SKU 1611-0514-0006)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R6c.01 | inside diameter | 6 | mm | https://www.gobilda.com/1611-series-flanged-ball-bearing-6mm-id-x-14mm-od-5mm-thickness-2-pack/ | 06.12.2026 | product title |
| R6c.02 | outside diameter | 14 | mm | https://www.gobilda.com/1611-series-flanged-ball-bearing-6mm-id-x-14mm-od-5mm-thickness-2-pack/ | 06.12.2026 | product title |
| R6c.03 | thickness | 5 | mm | https://www.gobilda.com/1611-series-flanged-ball-bearing-6mm-id-x-14mm-od-5mm-thickness-2-pack/ | 06.12.2026 | product title |
| R6c.04 | weight | 3 | g | https://www.gobilda.com/1611-series-flanged-ball-bearing-6mm-id-x-14mm-od-5mm-thickness-2-pack/ | 06.12.2026 | spec "3g Each" |
| R6c.05 | bearings per pack | 2 | count | https://www.gobilda.com/1611-series-flanged-ball-bearing-6mm-id-x-14mm-od-5mm-thickness-2-pack/ | 06.12.2026 | product title "- 2 Pack" |

## 7. Drum: goBILDA 4102 Series Aluminum Flanged Tube (27mm ID x 32mm OD, 55mm Length) (SKU 4102-2732-0055)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R7.01 | outside diameter | 32 | mm | https://www.gobilda.com/4102-series-aluminum-flanged-tube-27mm-id-x-32mm-od-55mm-length/ | 06.12.2026 | product title "4102 Series Aluminum Flanged Tube (27mm ID x 32mm OD, 55mm Length)"; the page says the tube seats in 32mm bore pillow blocks and 32mm bearings |
| R7.02 | inside diameter | 27 | mm | https://www.gobilda.com/4102-series-aluminum-flanged-tube-27mm-id-x-32mm-od-55mm-length/ | 06.12.2026 | product title |
| R7.03 | length | 55 | mm | https://www.gobilda.com/4102-series-aluminum-flanged-tube-27mm-id-x-32mm-od-55mm-length/ | 06.12.2026 | product title |
| R7.04 | weight | 36 | g | https://www.gobilda.com/4102-series-aluminum-flanged-tube-27mm-id-x-32mm-od-55mm-length/ | 06.12.2026 | spec "Weight: 36g"; the spec sheet PDF (https://www.gobilda.com/content/spec_sheets/4102-2732-0055_spec-sheet.pdf) also gives 36g |
| R7.05 | material | Aluminum | text | https://www.gobilda.com/4102-series-aluminum-flanged-tube-27mm-id-x-32mm-od-55mm-length/ | 06.12.2026 | finish "Clear Anodized" |

## 7a. Alternative drum: goBILDA 4102 Series Aluminum Flanged Tube (28mm ID x 32mm OD, 39mm Length) (SKU 4102-2832-0039)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R7a.01 | outside diameter | 32 | mm | https://www.gobilda.com/4102-series-aluminum-flanged-tube-28mm-id-x-32mm-od-39mm-length/ | 06.12.2026 | product title; the page marks the item discontinued, replaced by SKU 4102-2732-0055 |
| R7a.02 | inside diameter | 28 | mm | https://www.gobilda.com/4102-series-aluminum-flanged-tube-28mm-id-x-32mm-od-39mm-length/ | 06.12.2026 | product title |
| R7a.03 | length | 39 | mm | https://www.gobilda.com/4102-series-aluminum-flanged-tube-28mm-id-x-32mm-od-39mm-length/ | 06.12.2026 | spec "Length: 39mm" |
| R7a.04 | weight | 21 | g | https://www.gobilda.com/4102-series-aluminum-flanged-tube-28mm-id-x-32mm-od-39mm-length/ | 06.12.2026 | spec "Weight: 21g" |

## 7b. Alternative drum: goBILDA 3410 Series Servo Mount Winch Pulley, 38mm Spool Diameter (SKU 3410-0025-0038)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R7b.01 | spool diameter | 38 | mm | https://www.gobilda.com/3410-series-servo-mount-winch-pulley-25t-spline-38mm-spool-diameter/ | 06.12.2026 | product title "3410 Series Servo Mount Winch Pulley (25T Spline, 38mm Spool Diameter)"; the page marks the item discontinued, replaced by SKU 3407-0002-0112 |
| R7b.02 | weight | 9.0 | g | https://www.gobilda.com/3410-series-servo-mount-winch-pulley-25t-spline-38mm-spool-diameter/ | 06.12.2026 | spec "Weight: 9.0g" |
| R7b.03 | material | Plastic | text | https://www.gobilda.com/3410-series-servo-mount-winch-pulley-25t-spline-38mm-spool-diameter/ | 06.12.2026 | the page: "It is a dual spool pulley" |

## 7d. Alternative drum: goBILDA 3407 Series Hub-Mount Winch Pulley (Dual Spool, 112mm Circumference) (SKU 3407-0002-0112)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R7d.01 | spool circumference | 112 | mm | https://www.gobilda.com/3407-series-hub-mount-winch-pulley-dual-spool-112mm-circumference/ | 06.12.2026 | product title; the page states no diameter |
| R7d.02 | weight (product page) | 5.7 | g | https://www.gobilda.com/3407-series-hub-mount-winch-pulley-dual-spool-112mm-circumference/ | 06.12.2026 | spec "Weight: 5.7g"; conflicts with the spec sheet's 8.4g, both copied as printed |
| R7d.03 | weight (spec sheet) | 8.4 | g | https://www.gobilda.com/content/spec_sheets/3407-0002-0112_spec_sheet.pdf | 06.12.2026 | "Product Weight: 8.4g", read from the rendered page |
| R7d.04 | material | Plastic | text | https://www.gobilda.com/3407-series-hub-mount-winch-pulley-dual-spool-112mm-circumference/ | 06.12.2026 | |

## 8. Frame stock: RS PRO Strut Profile Type I, 40x20, 8 mm Groove, Frame Profile, 2000 mm Length (RS Stock No. 801-795)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R8.01 | mass per length | 0.88 | kg/m | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | "Mass (G)"; RS PRO is RS Components' own brand |
| R8.02 | profile size | 40 x 20 | mm | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | |
| R8.03 | length | 2000 | mm | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | |
| R8.04 | groove size | 8 | mm | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | |
| R8.05 | moment of inertia Ix | 4.98 | cm4 | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | printed "cm⁴"; "Moment of Inertia (Ix, Iy)" lists 4.98 cm4 then 1.17 cm4 |
| R8.06 | moment of inertia Iy | 1.17 | cm4 | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | printed "cm⁴" |
| R8.07 | section modulus Wx | 2.35 | cm3 | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | printed "cm³"; "Section Modulus (Wx, Wy)" lists 2.35 cm3 then 1.05 cm3 |
| R8.08 | section modulus Wy | 1.05 | cm3 | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | printed "cm³" |
| R8.09 | material | Frame Profile anodized | text | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | features: "Light-weight aluminium alloy" |

## 8a. Alternative frame stock: RS PRO Strut Profile Type I, 20x55, 8 mm Groove, 2000 mm Length

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R8a.01 | mass per length | 1.48 | kg/m | https://docs.rs-online.com/663c/A700000015512586.pdf | 06.12.2026 | "Mass (G)" |
| R8a.02 | profile size | 20 x 55 | mm | https://docs.rs-online.com/663c/A700000015512586.pdf | 06.12.2026 | "Connecting Profile for Surface Profiles" |
| R8a.03 | length | 2000 | mm | https://docs.rs-online.com/663c/A700000015512586.pdf | 06.12.2026 | |
| R8a.04 | groove size | 8 | mm | https://docs.rs-online.com/663c/A700000015512586.pdf | 06.12.2026 | |
| R8a.05 | moment of inertia Ix | 2.02 | cm4 | https://docs.rs-online.com/663c/A700000015512586.pdf | 06.12.2026 | printed "cm⁴"; listed 2.02 cm4 then 10.79 cm4 |
| R8a.06 | moment of inertia Iy | 10.79 | cm4 | https://docs.rs-online.com/663c/A700000015512586.pdf | 06.12.2026 | printed "cm⁴" |
| R8a.07 | section modulus Wx | 1.93 | cm3 | https://docs.rs-online.com/663c/A700000015512586.pdf | 06.12.2026 | printed "cm³"; listed 1.93 cm3 then 3.91 cm3 |
| R8a.08 | section modulus Wy | 3.91 | cm3 | https://docs.rs-online.com/663c/A700000015512586.pdf | 06.12.2026 | printed "cm³" |

## 8b. Alternative frame stock: RS PRO strut profile 40 x 40 mm (RS Stock No. 761-3319), from the 40x20 datasheet's "Similar Products" table

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R8b.01 | mass per length | 1.75 | kg/m | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | p. 4 "Similar Products", column 761-3319 |
| R8b.02 | profile size | 40 x 40 | mm | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | |
| R8b.03 | length | 1000 | mm | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | the same table lists the 3000 mm length as 761-3322 |
| R8b.05 | moment of inertia (Ix, Iy) | 9.18 | cm4 | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | printed "cm⁴"; one figure printed for both axes |
| R8b.06 | section modulus (Wx, Wy) | 4.59 | cm3 | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | printed "cm³"; one figure printed for both axes |
| R8b.07 | number of grooves | 4 | count | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | |

## 8c. Alternative frame stock: RS PRO Strut Profile, 20 x 40 mm, 5 mm Groove, 1000 mm, black

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R8c.01 | mass per length | 0,89 | kg/m | https://docs.rs-online.com/dd51/A700000015512464.pdf | 06.12.2026 | "Mass (G)", printed with a decimal comma |
| R8c.02 | profile size | 20 x 40 | mm | https://docs.rs-online.com/dd51/A700000015512464.pdf | 06.12.2026 | |
| R8c.03 | length | 1000 | mm | https://docs.rs-online.com/dd51/A700000015512464.pdf | 06.12.2026 | |
| R8c.04 | groove size | 5 | mm | https://docs.rs-online.com/dd51/A700000015512464.pdf | 06.12.2026 | |
| R8c.05 | number of grooves | 6 | count | https://docs.rs-online.com/dd51/A700000015512464.pdf | 06.12.2026 | |

## 9. Design givens: Tiger BHW Brake Hand Winch, model BHW-0800, the reference winch

The reference is a hand-cranked brake winch with a steel wire rope on a drum, rated by its maker for lifting. The rated lift and the reference winch's other figures are from its maker's own product page, the "Data Tables" tab (model BHW-0800); the rope rating is from the same maker's "Winch Wire Rope" table on that page, for the rope sold for this model. Under the givens reading decided on 06.12.2026, the frame stock's mass per length and the spool diameter come from part makers' own documents: the datasheet of the strut profile this sheet's frame role uses, and a winch pulley maker's product page.

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R9.12 | lifting capacity, 1st layer | 370 | kg | https://tigerlifting.com/products/bhw-brake-hand-winch/ | 06.12.2026 | reference product's own document; cell "800/370" in the column "Capacity (lbs/kg)", 1st Layer, row BHW-0800 |
| R9.13 | lifting capacity, 1st layer (imperial) | 800 | lbs | https://tigerlifting.com/products/bhw-brake-hand-winch/ | 06.12.2026 | reference product's own document; same cell "800/370" |
| R9.14 | lifting capacity, last layer | 170 | kg | https://tigerlifting.com/products/bhw-brake-hand-winch/ | 06.12.2026 | reference product's own document; cell "370/170" in the column "Capacity (lbs/kg)", Last Layer, row BHW-0800 |
| R9.16 | winch wire rope breaking load | 1162 | kg | https://tigerlifting.com/products/bhw-brake-hand-winch/ | 06.12.2026 | part maker's own document; the reference maker's rope table; printed "Kg" in the column "Breaking Load (Kg)"; "Winch Wire Rope" table, product code WWR-04-30, "Available For" BHW-0800 |
| R9.17 | winch wire rope diameter | 4 | mm | https://tigerlifting.com/products/bhw-brake-hand-winch/ | 06.12.2026 | part maker's own document; the reference maker's rope table; "Winch Wire Rope" table, column "Diameter (mm)", product code WWR-04-30 |
| R9.18 | cable diameter | 4 | mm | https://tigerlifting.com/products/bhw-brake-hand-winch/ | 06.12.2026 | reference product's own document; cell "⌀4/⌀5/32" in the column "Cable Diameter (mm/inch)", row BHW-0800 |
| R9.19 | unit weight | 3.0 | kg | https://tigerlifting.com/products/bhw-brake-hand-winch/ | 06.12.2026 | reference product's own document; column "Unit Weight (kg)", row BHW-0800 |
| R9.20 | gear ratio | 4.1:1 | ratio | https://tigerlifting.com/products/bhw-brake-hand-winch/ | 06.12.2026 | reference product's own document; row BHW-0800 |
| R9.21 | handle length | 160 | mm | https://tigerlifting.com/products/bhw-brake-hand-winch/ | 06.12.2026 | reference product's own document; column "Handle Length (mm)", row BHW-0800 |
| R9.22 | frame stock mass per length | 0.88 | kg/m | https://docs.rs-online.com/1a00/A700000015512672.pdf | 06.12.2026 | part maker's own document; maker datasheet for frame stock of this kind (RS PRO Strut Profile Type I, 40x20, the stock of this sheet's frame role, R8), "Mass (G)"; not the reference winch's own document |
| R9.23 | spool diameter | 38 | mm | https://www.gobilda.com/3410-series-servo-mount-winch-pulley-25t-spline-38mm-spool-diameter/ | 06.12.2026 | part maker's own document; maker product page for a winch spool (goBILDA 3410 Series Servo Mount Winch Pulley, SKU 3410-0025-0038), product title "38mm Spool Diameter"; not the reference winch's own document |
