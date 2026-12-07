**Stand-in design, not the reference solution. Kit: none; a heated, temperature-controlled enclosure built from catalogue parts (resistive heater, logic-level MOSFET, 12 V or 24 V supply, NTC thermistor, Arduino-class board, XPS insulating board on a 20 mm aluminium frame, levelling feet), with the reference product's own givens taken from one published reference product, the Jeio Tech (Lab Companion) IB-05G 60 L general incubator, and the part-level givens that it does not state (wall thickness, the insulating board's thermal conductivity, the heater's size) taken from part makers' own documents.**

# Parts sheet, heated enclosure stand-in (second pass, 05.12.2026)

Choice of parts: every part was chosen because its maker publishes a datasheet or a product page that states its numbers with units. The heater is either an RS silicone rubber heater mat or a STEGO PTC heater, both offered for 12 V; the switch is an Infineon logic-level HEXFET; the supply is a Mean Well LRS unit in its 12 V or 24 V version; the sensor is a Vishay or a TDK (EPCOS) 10 kΩ NTC thermistor; the controller is an Arduino UNO R3 or an Arduino Nano; the walls are BASF Styrodur extruded polystyrene board, whose technical data gives the declared thermal conductivity per board thickness; the frame is Framing Tech 20 x 20 mm profile with a stated mass per metre; the feet are Ganter GN 6311.4 levelling feet. There is no fan and no motor. The reference product's own givens (maximum temperature, permissible ambient temperature) come from one reference product of the same kind, a 60 L natural-convection lab incubator, as listed by its distributor and in its maker's catalogue; the same specification also gives the inside dimensions, the insulation thickness and the heater power. The part-level givens it does not state come from part makers' own documents: the wall thickness from a Hammond box drawing, the insulating board's thermal conductivity from the BASF Styrodur technical data, and the heater's size from STEGO's RC 016 product page.

Conventions: a count a source states is a row of its own, in the unit "count". Every row has an id made of the letter R, the section number and the row number. Values are copied verbatim from the source; where the source writes a unit with a symbol the converter does not read, the unit cell spells the same unit in ASCII (°C as degC, °F as degF, % as percent, °C/W as degC/W, W/(m·K) as W/(m*K), m²·K/W as m^2*K/W, cm² as cm^2, cm⁴ as cm^4, mVp-p as mV, KG and Kg as kg, KN as kN, V ac and V dc as V), and the note gives the source's own spelling. A thin space used as a thousands separator in a source is dropped. A range, a product of dimensions, a fraction or a value without a unit is kept verbatim as text. A number no source states is not on this sheet. Values from drawings were read from the rendered or extracted page, which is cited. All sources were retrieved on 06.12.2026.

Source keys (full URLs are in every row):
- Reference product specification: https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html (Jeio Tech IB-05G, as listed by the distributor Montreal Biotech)
- Reference product maker's catalogue: https://hpi.com.vn/wp-content/uploads/2022/12/catalog-jeiotech-ib-g.pdf (Jeio Tech IB-G series, hosted by a reseller)
- RS silicone heater datasheets: https://docs.rs-online.com/a72d/0900766b815f0e1f.pdf and https://nonprod.docs.rs-online.com/7967/0900766b8157efbe.pdf
- STEGO catalogue (hosted by Farnell): https://www.farnell.com/datasheets/1795581.pdf
- Infineon IRLZ44NPbF and IRLB8721PbF datasheets on infineon.com
- Mean Well LRS-50 and LRS-100 specifications on meanwell.com
- Vishay NTCLE100E3: https://www.vishay.com/docs/29049/ntcle100.pdf; TDK B57861S: https://www.tdk-electronics.tdk.com/inf/50/db/ntc/NTC_Mini_sensors_S861.pdf
- BASF Styrodur technical data (April 2016 tables, hosted by the retailer Back to Earth): https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf
- Arduino documentation pages and datasheets on docs.arduino.cc
- Framing Tech product pages on framingtech.com
- Ganter GN 6311.4 datasheet (hosted by RS): https://docs.rs-online.com/518c/A700000016021744.pdf
- Hammond 1591XXG box drawing (wall thickness given): https://www.hammfg.com/pdf/1591XXG.pdf
- STEGO RC 016 product page (heater size given): https://www.stego-group.com/en-se/products/rc-016-1

## 1. Design givens: reference product Jeio Tech (Lab Companion) IB-05G general incubator, 60 L, as listed by the distributor Montreal Biotech and in its maker's catalogue; wall thickness, board thermal conductivity and heater size from part makers' own documents

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R1.01 | interior dimension, W | 400 | mm | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "Interior (W x D x H, mm / inch) 400 × 360 × 420 / 15.7 × 14.2 × 16.5"; first figure; Jeio Tech specification reproduced on a distributor page |
| R1.02 | interior dimension, D | 360 | mm | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; same string, second figure; distributor page |
| R1.03 | interior dimension, H | 420 | mm | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; same string, third figure; distributor page |
| R1.04 | exterior dimension, W | 595 | mm | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "Exterior (W x D x H, mm / inch) 595 × 555 × 745 / 23 × 22 × 29"; first figure; distributor page |
| R1.05 | exterior dimension, D | 555 | mm | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; same string, second figure; distributor page |
| R1.06 | exterior dimension, H | 745 | mm | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; same string, third figure; distributor page |
| R1.07 | insulation thickness, first figure | 20 | mm | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "Insulation: Nonflammable polystyrene (20mm/10mm)"; the page does not say which faces carry which figure; distributor page |
| R1.08 | insulation thickness, second figure | 10 | mm | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; same string; distributor page |
| R1.09 | internal wall sheet thickness | 0.8t | text | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "Internal: Stainless steel, 0.8t"; "External: Steel, 0.8t powder coating"; no unit printed; distributor page |
| R1.10 | temperature range, maximum | 70 | degC | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "Range (℃ / ℉) Amb. +5 to 70 / Amb. +9 to 158"; "Temperature Range Ambient +5°C - 70°C"; printed "℃"; distributor page |
| R1.11 | temperature range, minimum above ambient | Amb. +5 | degC | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; printed "℃"; relative to ambient, kept as text; distributor page |
| R1.12 | permissible environmental condition, temperature, minimum | 5 | degC | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "Permissible Environmental Condition: Temperature 5¹C to 40¹C Maximum relative humidity 80% Altitude up to 2,000m"; printed "¹C", the degree sign printed as ¹; distributor page |
| R1.13 | permissible environmental condition, temperature, maximum | 40 | degC | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; same string; printed "¹C"; distributor page |
| R1.14 | permissible environmental condition, maximum relative humidity | 80 | percent | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; printed "80%"; distributor page |
| R1.15 | heater power | 300 | W | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "Heater (60Hz/50Hz): Incoloy pin 300W"; distributor page |
| R1.16 | electrical requirement, current at 120V, 60Hz | 2.8 | A | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "Electrical requirements (120V, 60Hz) 2.8A"; distributor page |
| R1.17 | supply voltage | 120 | V | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; from the same heading "(120V, 60Hz)"; distributor page |
| R1.18 | chamber volume | 60 | L | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "Chamber volume (L / cu ft) 60 / 2.1"; distributor page |
| R1.19 | temperature fluctuation at 37 ℃ | 0.1 | degC | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "Fluctuation at 37℃ (±℃ / ℉) 0.1 / 0.18"; printed "±℃"; distributor page |
| R1.20 | temperature variation at 37 ℃ | 0.6 | degC | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "Variation at 37℃ (±℃ / ℉) 0.6 / 1.08"; printed "±℃"; distributor page |
| R1.21 | heat up time | Within 45 min to 40¹C | text | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; the page reads "Heat up time 40¹C Within 45 min"; distributor page |
| R1.22 | heat up time, minutes | 45 | min | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "40¹C Within 45 min" (to 40 °C, the degree sign printed as ¹); distributor page |
| R1.23 | net weight | 45 | kg | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "Net weight (Kg / lbs) 45 / 99"; "Net Weight 45kg"; printed "Kg" in the first; distributor page |
| R1.24 | number of wire shelves, standard | 2 | count | https://www.montreal-biotech.com/en/incubator-ib-05g-60l.html | 06.12.2026 | reference product's own document; "No. of wire shelf (standard / max.) 2 / 7"; distributor page |
| R1.25 | maximum temperature, maker's catalogue | 70 | degC | https://hpi.com.vn/wp-content/uploads/2022/12/catalog-jeiotech-ib-g.pdf | 06.12.2026 | reference product's own document; Jeio Tech IB-G catalogue: "Temperature range from ambient +5°C to 70°C."; printed "°C"; third-party copy of the maker's catalogue, hosted by a Vietnamese reseller |
| R1.26 | box wall thickness, Hammond 1591XXG box | 2.00 | mm | https://www.hammfg.com/pdf/1591XXG.pdf | 06.12.2026 | part maker's own document; Hammond 1591XXG drawing, section B-B: the label WALL THICKNESS (two lines) at 2.00 [.08]; the unit is stated in the title block, Dimensions: mm [inches] (three lines); box maker's drawing; a part-level given, not stated by the reference product |
| R1.27 | insulating board, Styrodur 2800 C, 20 mm, declared thermal conductivity λD | 0.033 | W/(m*K) | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | part maker's own document; table "Thermal conductivity W/(m·K) and thermal resistance (m²·K)/W of Styrodur®", April 2016, row 20 mm; "λD = declared thermal conductivity according to DIN EN 13164"; printed "W/(m·K)"; the board maker's (BASF) datasheet, a third-party copy hosted by the retailer Back to Earth; a part-level given |
| R1.28 | heater width, STEGO RC 016 flat enclosure heater | 25 | mm | https://www.stego-group.com/en-se/products/rc-016-1 | 06.12.2026 | part maker's own document; "Width 25 mm", overview technical data; heater maker's product page; a part-level given |
| R1.29 | heater depth, STEGO RC 016, article 01602.0-00 | 30 | mm | https://www.stego-group.com/en-se/products/rc-016-1 | 06.12.2026 | part maker's own document; product variants table, column "Depth", row 01602.0-00; heater maker's product page; a part-level given |

## 2. Heater element: RS silicone rubber heater mats at 12 V (RS 9209990, RS 9209994, RS PRO 245-506)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R2.01 | RS 9209990, width | 2 | in | https://docs.rs-online.com/a72d/0900766b815f0e1f.pdf | 06.12.2026 | range table on the datasheet of stock no. 921-0001, column "Width (in)" |
| R2.02 | RS 9209990, length | 6 | in | https://docs.rs-online.com/a72d/0900766b815f0e1f.pdf | 06.12.2026 | column "Length (in)" |
| R2.03 | RS 9209990, wattage | 60 | W | https://docs.rs-online.com/a72d/0900766b815f0e1f.pdf | 06.12.2026 | column "Wattage (W)" |
| R2.04 | RS 9209990, voltage | 12 | V | https://docs.rs-online.com/a72d/0900766b815f0e1f.pdf | 06.12.2026 | printed "V ac" in the column header "Voltage (V ac)" |
| R2.05 | RS 9209994, width | 2 | in | https://docs.rs-online.com/a72d/0900766b815f0e1f.pdf | 06.12.2026 | same table |
| R2.06 | RS 9209994, length | 8 | in | https://docs.rs-online.com/a72d/0900766b815f0e1f.pdf | 06.12.2026 | same table |
| R2.07 | RS 9209994, wattage | 80 | W | https://docs.rs-online.com/a72d/0900766b815f0e1f.pdf | 06.12.2026 | same table |
| R2.08 | RS 9209994, voltage | 12 | V | https://docs.rs-online.com/a72d/0900766b815f0e1f.pdf | 06.12.2026 | printed "V ac" in the column header "Voltage (V ac)" |
| R2.09 | silicone rubber heater mats, application temperature | 250 | degC | https://docs.rs-online.com/a72d/0900766b815f0e1f.pdf | 06.12.2026 | "outstanding performance in applications up to 250°C"; printed "°C" |
| R2.11 | RS PRO 245-506, power rating | 2.5 | W | https://nonprod.docs.rs-online.com/7967/0900766b8157efbe.pdf | 06.12.2026 | "Power Rating 2.5 W"; RS datasheet on RS's nonprod document host |
| R2.12 | RS PRO 245-506, supply voltage | 12 | V | https://nonprod.docs.rs-online.com/7967/0900766b8157efbe.pdf | 06.12.2026 | "Supply Voltage 12 V dc"; printed "V dc"; RS datasheet on RS's nonprod document host |
| R2.13 | RS PRO 245-506, mat size | 50 x 50 | mm | https://nonprod.docs.rs-online.com/7967/0900766b8157efbe.pdf | 06.12.2026 | "Rectangular Mat Size 50 x 50 mm"; RS datasheet on RS's nonprod document host |
| R2.14 | RS PRO 245-506, thickness | 1.4 | mm | https://nonprod.docs.rs-online.com/7967/0900766b8157efbe.pdf | 06.12.2026 | "Thickness 1.4 mm"; RS datasheet on RS's nonprod document host |
| R2.15 | RS PRO 245-506, peak temperature | 300 | degC | https://nonprod.docs.rs-online.com/7967/0900766b8157efbe.pdf | 06.12.2026 | printed "+300°C"; RS datasheet on RS's nonprod document host |
| R2.16 | RS PRO 245-506, operating temperature (maximum) | 200 | degC | https://nonprod.docs.rs-online.com/7967/0900766b8157efbe.pdf | 06.12.2026 | "Operating temperature +200°C (maximum)"; "Not suitable for stand-alone operation"; printed "°C"; RS datasheet on RS's nonprod document host |
| R2.17 | RS PRO 245-506, lead length | 500 | mm | https://nonprod.docs.rs-online.com/7967/0900766b8157efbe.pdf | 06.12.2026 | PTFE insulated lead; RS datasheet on RS's nonprod document host |

## 2a. Alternative heater element: STEGO RC 016 PTC heaters, AC/DC 12-30 V versions

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R2a.01 | 01602.0-03, heating capacity | 8 | W | https://www.farnell.com/datasheets/1795581.pdf | 06.12.2026 | RC 016 table; footnote: "at 68 °F (20 °C) ambient temperature"; third-party copy of the STEGO catalogue, hosted by Farnell |
| R2a.02 | 01602.0-03, operating voltage | AC/DC 12-30 V | V | https://www.farnell.com/datasheets/1795581.pdf | 06.12.2026 | a range; third-party copy of the STEGO catalogue, hosted by Farnell |
| R2a.03 | 01602.0-03, max. current (inrush) | 3.7 | A | https://www.farnell.com/datasheets/1795581.pdf | 06.12.2026 | third-party copy of the STEGO catalogue, hosted by Farnell |
| R2a.05 | 01602.0-03, weight (approx.) | 20 | g | https://www.farnell.com/datasheets/1795581.pdf | 06.12.2026 | printed 0.7 oz. (20 g); third-party copy of the STEGO catalogue, hosted by Farnell |
| R2a.06 | 01609.0-01, heating capacity | 10 | W | https://www.farnell.com/datasheets/1795581.pdf | 06.12.2026 | at 20 °C ambient; third-party copy of the STEGO catalogue, hosted by Farnell |
| R2a.07 | 01609.0-01, max. current (inrush) | 5.7 | A | https://www.farnell.com/datasheets/1795581.pdf | 06.12.2026 | third-party copy of the STEGO catalogue, hosted by Farnell |
| R2a.09 | 01609.0-01, weight (approx.) | 28 | g | https://www.farnell.com/datasheets/1795581.pdf | 06.12.2026 | printed 1.0 oz. (28 g); third-party copy of the STEGO catalogue, hosted by Farnell |
| R2a.10 | 01610.0-01, heating capacity | 13 | W | https://www.farnell.com/datasheets/1795581.pdf | 06.12.2026 | at 20 °C ambient; third-party copy of the STEGO catalogue, hosted by Farnell |
| R2a.11 | 01610.0-01, max. current (inrush) | 10.0 | A | https://www.farnell.com/datasheets/1795581.pdf | 06.12.2026 | third-party copy of the STEGO catalogue, hosted by Farnell |
| R2a.13 | 01610.0-01, weight (approx.) | 34 | g | https://www.farnell.com/datasheets/1795581.pdf | 06.12.2026 | printed 1.2 oz. (34 g); third-party copy of the STEGO catalogue, hosted by Farnell |
| R2a.14 | RC 016 operating / storage temperature | -45 to +70 | degC | https://www.farnell.com/datasheets/1795581.pdf | 06.12.2026 | printed "-49 to +158 °F (-45 to +70 °C)"; heating element "PTC resistor - temperature limiting"; third-party copy of the STEGO catalogue, hosted by Farnell |

## 3. MOSFET: Infineon (International Rectifier) IRLZ44NPbF, logic-level HEXFET, TO-220AB

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R3.01 | VDSS | 55 | V | https://www.infineon.com/dgdl/irlz44npbf.pdf?fileId=5546d462533600a40153567217c32725 | 06.12.2026 | datasheet PD - 94831, 11/11/03 |
| R3.02 | RDS(on) max, VGS = 10V, ID = 25A | 0.022 | Ω | https://www.infineon.com/dgdl/irlz44npbf.pdf?fileId=5546d462533600a40153567217c32725 | 06.12.2026 | Electrical Characteristics, TJ = 25°C |
| R3.03 | RDS(on) max, VGS = 5.0V, ID = 25A | 0.025 | Ω | https://www.infineon.com/dgdl/irlz44npbf.pdf?fileId=5546d462533600a40153567217c32725 | 06.12.2026 | |
| R3.04 | RDS(on) max, VGS = 4.0V, ID = 21A | 0.035 | Ω | https://www.infineon.com/dgdl/irlz44npbf.pdf?fileId=5546d462533600a40153567217c32725 | 06.12.2026 | |
| R3.05 | VGS(th) min | 1.0 | V | https://www.infineon.com/dgdl/irlz44npbf.pdf?fileId=5546d462533600a40153567217c32725 | 06.12.2026 | VDS = VGS, ID = 250µA |
| R3.06 | VGS(th) max | 2.0 | V | https://www.infineon.com/dgdl/irlz44npbf.pdf?fileId=5546d462533600a40153567217c32725 | 06.12.2026 | |
| R3.07 | ID continuous, TC = 25°C, VGS @ 10V | 47 | A | https://www.infineon.com/dgdl/irlz44npbf.pdf?fileId=5546d462533600a40153567217c32725 | 06.12.2026 | Absolute Maximum Ratings |
| R3.08 | PD, TC = 25°C | 110 | W | https://www.infineon.com/dgdl/irlz44npbf.pdf?fileId=5546d462533600a40153567217c32725 | 06.12.2026 | |
| R3.09 | RθJC junction-to-case | 1.4 | degC/W | https://www.infineon.com/dgdl/irlz44npbf.pdf?fileId=5546d462533600a40153567217c32725 | 06.12.2026 | printed "°C/W", Max. |
| R3.10 | RθJA junction-to-ambient | 62 | degC/W | https://www.infineon.com/dgdl/irlz44npbf.pdf?fileId=5546d462533600a40153567217c32725 | 06.12.2026 | printed "°C/W", Max. |
| R3.11 | VGS gate-to-source voltage | ±16 | V | https://www.infineon.com/dgdl/irlz44npbf.pdf?fileId=5546d462533600a40153567217c32725 | 06.12.2026 | |
| R3.12 | Qg total gate charge | 48 | nC | https://www.infineon.com/dgdl/irlz44npbf.pdf?fileId=5546d462533600a40153567217c32725 | 06.12.2026 | ID = 25A, VDS = 44V, VGS = 5.0V |
| R3.13 | TJ operating junction temperature | -55 to + 175 | degC | https://www.infineon.com/dgdl/irlz44npbf.pdf?fileId=5546d462533600a40153567217c32725 | 06.12.2026 | printed "°C" |

## 3a. Alternative MOSFET: Infineon (International Rectifier) IRLB8721PbF, TO-220AB

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R3a.01 | VDS | 30 | V | https://www.infineon.com/dgdl/irlb8721pbf.pdf?fileId=5546d462533600a40153566056732591 | 06.12.2026 | datasheet PD - 97390, 4/22/09 |
| R3a.02 | RDS(on) max, VGS = 10V, ID = 31A | 8.7 | mΩ | https://www.infineon.com/dgdl/irlb8721pbf.pdf?fileId=5546d462533600a40153566056732591 | 06.12.2026 | typ. 6.5 |
| R3a.03 | RDS(on) max, VGS = 4.5V, ID = 25A | 16 | mΩ | https://www.infineon.com/dgdl/irlb8721pbf.pdf?fileId=5546d462533600a40153566056732591 | 06.12.2026 | typ. 13.1 |
| R3a.04 | VGS(th) min | 1.35 | V | https://www.infineon.com/dgdl/irlb8721pbf.pdf?fileId=5546d462533600a40153566056732591 | 06.12.2026 | VDS = VGS, ID = 25μA |
| R3a.05 | VGS(th) max | 2.35 | V | https://www.infineon.com/dgdl/irlb8721pbf.pdf?fileId=5546d462533600a40153566056732591 | 06.12.2026 | |
| R3a.06 | ID continuous, TC = 25°C, VGS @ 10V | 62 | A | https://www.infineon.com/dgdl/irlb8721pbf.pdf?fileId=5546d462533600a40153566056732591 | 06.12.2026 | |
| R3a.07 | PD, TC = 25°C | 65 | W | https://www.infineon.com/dgdl/irlb8721pbf.pdf?fileId=5546d462533600a40153566056732591 | 06.12.2026 | |
| R3a.08 | RθJC junction-to-case | 2.3 | degC/W | https://www.infineon.com/dgdl/irlb8721pbf.pdf?fileId=5546d462533600a40153566056732591 | 06.12.2026 | printed "°C/W", Max. |
| R3a.09 | RθJA junction-to-ambient | 62 | degC/W | https://www.infineon.com/dgdl/irlb8721pbf.pdf?fileId=5546d462533600a40153566056732591 | 06.12.2026 | printed "°C/W", Max. |
| R3a.10 | Qg total gate charge (typ.) | 7.6 | nC | https://www.infineon.com/dgdl/irlb8721pbf.pdf?fileId=5546d462533600a40153566056732591 | 06.12.2026 | VDS = 15V, VGS = 4.5V, ID = 25A |

## 4. Supply: Mean Well LRS-50-12 (12 V)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R4.01 | DC voltage | 12 | V | https://www.meanwell.com/Upload/PDF/LRS-50/LRS-50-SPEC.PDF | 06.12.2026 | file name LRS-50-SPEC 2025-04-07 |
| R4.02 | rated current | 4.2 | A | https://www.meanwell.com/Upload/PDF/LRS-50/LRS-50-SPEC.PDF | 06.12.2026 | |
| R4.03 | rated power | 50.4 | W | https://www.meanwell.com/Upload/PDF/LRS-50/LRS-50-SPEC.PDF | 06.12.2026 | |
| R4.04 | ripple & noise (max.) | 120 | mV | https://www.meanwell.com/Upload/PDF/LRS-50/LRS-50-SPEC.PDF | 06.12.2026 | printed "120mVp-p" |
| R4.05 | voltage adj. range | 10.2 ~ 13.8V | V | https://www.meanwell.com/Upload/PDF/LRS-50/LRS-50-SPEC.PDF | 06.12.2026 | |
| R4.06 | efficiency (typ.) | 86 | percent | https://www.meanwell.com/Upload/PDF/LRS-50/LRS-50-SPEC.PDF | 06.12.2026 | printed "86%" |
| R4.07 | working temperature | -30 ~ +70℃ | degC | https://www.meanwell.com/Upload/PDF/LRS-50/LRS-50-SPEC.PDF | 06.12.2026 | printed "℃"; "(Refer to "Derating Curve")" |
| R4.08 | dimension | 99*82*30mm (L*W*H) | mm | https://www.meanwell.com/Upload/PDF/LRS-50/LRS-50-SPEC.PDF | 06.12.2026 | |
| R4.09 | packing weight | 0.21 | kg | https://www.meanwell.com/Upload/PDF/LRS-50/LRS-50-SPEC.PDF | 06.12.2026 | printed "0.21Kg; 60pcs/14Kg/0.93CUFT" |

## 4a. Alternative supplies: Mean Well LRS-50-24, LRS-100-12, LRS-100-24

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R4a.01 | LRS-50-24, DC voltage | 24 | V | https://www.meanwell.com/Upload/PDF/LRS-50/LRS-50-SPEC.PDF | 06.12.2026 | |
| R4a.02 | LRS-50-24, rated current | 2.2 | A | https://www.meanwell.com/Upload/PDF/LRS-50/LRS-50-SPEC.PDF | 06.12.2026 | |
| R4a.03 | LRS-50-24, rated power | 52.8 | W | https://www.meanwell.com/Upload/PDF/LRS-50/LRS-50-SPEC.PDF | 06.12.2026 | |
| R4a.04 | LRS-50-24, efficiency (typ.) | 88 | percent | https://www.meanwell.com/Upload/PDF/LRS-50/LRS-50-SPEC.PDF | 06.12.2026 | printed "88%" |
| R4a.05 | LRS-100-12, DC voltage | 12 | V | https://www.meanwell.com/Upload/PDF/LRS-100/LRS-100-SPEC.PDF | 06.12.2026 | |
| R4a.06 | LRS-100-12, rated current | 8.5 | A | https://www.meanwell.com/Upload/PDF/LRS-100/LRS-100-SPEC.PDF | 06.12.2026 | |
| R4a.07 | LRS-100-12, rated power | 102 | W | https://www.meanwell.com/Upload/PDF/LRS-100/LRS-100-SPEC.PDF | 06.12.2026 | |
| R4a.08 | LRS-100-24, DC voltage | 24 | V | https://www.meanwell.com/Upload/PDF/LRS-100/LRS-100-SPEC.PDF | 06.12.2026 | |
| R4a.09 | LRS-100-24, rated current | 4.5 | A | https://www.meanwell.com/Upload/PDF/LRS-100/LRS-100-SPEC.PDF | 06.12.2026 | |
| R4a.10 | LRS-100-24, rated power | 108 | W | https://www.meanwell.com/Upload/PDF/LRS-100/LRS-100-SPEC.PDF | 06.12.2026 | |
| R4a.11 | LRS-100-24, efficiency (typ.) | 90 | percent | https://www.meanwell.com/Upload/PDF/LRS-100/LRS-100-SPEC.PDF | 06.12.2026 | printed "90%" |
| R4a.12 | LRS-100 dimension | 129*97*30mm (L*W*H) | mm | https://www.meanwell.com/Upload/PDF/LRS-100/LRS-100-SPEC.PDF | 06.12.2026 | |
| R4a.13 | LRS-100 packing weight | 0.33 | kg | https://www.meanwell.com/Upload/PDF/LRS-100/LRS-100-SPEC.PDF | 06.12.2026 | printed "0.33Kg ; 40pcs/14.2Kg/0.87CUFT" |

## 5. Thermistor: Vishay BCcomponents NTCLE100E3, 10 kΩ version (NTCLE100E3103)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R5.01 | resistance at 25 °C (R25) | 10000 | Ω | https://www.vishay.com/docs/29049/ntcle100.pdf | 06.12.2026 | ordering table, "10 000" in column R25 (Ω); SAP number 103*B0; revision 07-May-2025 |
| R5.02 | B25/85-value | 3977 | K | https://www.vishay.com/docs/29049/ntcle100.pdf | 06.12.2026 | same row |
| R5.03 | B25/85 tolerance | 0.75 | percent | https://www.vishay.com/docs/29049/ntcle100.pdf | 06.12.2026 | printed "(± %)"; printed ± 0.75 in column B25/85-TOL. (± %) |
| R5.04 | R25 tolerance options | 2, 3, 5 | percent | https://www.vishay.com/docs/29049/ntcle100.pdf | 06.12.2026 | printed "(± %)"; column R25-TOL. (± %) |
| R5.05 | R25 tolerance, SAP letter J | 5 | percent | https://www.vishay.com/docs/29049/ntcle100.pdf | 06.12.2026 | printed "%"; "Replace * in SAP by J for 5 %, H for 3 %, G for 2 %" |
| R5.06 | R25 tolerance, SAP letter G | 2 | percent | https://www.vishay.com/docs/29049/ntcle100.pdf | 06.12.2026 | same note; printed "%" |
| R5.07 | thermal time constant τ | 15 | s | https://www.vishay.com/docs/29049/ntcle100.pdf | 06.12.2026 | quick reference data, "(for information only)" |
| R5.08 | response time (in oil) | 1.2 | s | https://www.vishay.com/docs/29049/ntcle100.pdf | 06.12.2026 | printed ≈ 1.2 |
| R5.09 | maximum power dissipation at 55 °C | 500 | mW | https://www.vishay.com/docs/29049/ntcle100.pdf | 06.12.2026 | |
| R5.10 | operating temperature range, zero power, continuously | -40 to +125 | degC | https://www.vishay.com/docs/29049/ntcle100.pdf | 06.12.2026 | printed "°C" |
| R5.11 | weight | 0.3 | g | https://www.vishay.com/docs/29049/ntcle100.pdf | 06.12.2026 | printed ≈ 0.3 |

## 5a. Alternative thermistor: TDK (EPCOS) B57861S0103F045, 10 k, miniature sensor with bendable wires

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R5a.01 | R25 | 10 | kΩ | https://www.tdk-electronics.tdk.com/inf/50/db/ntc/NTC_Mini_sensors_S861.pdf | 06.12.2026 | printed "10 k" in column "R25 Ω"; data sheet dated January 2018 |
| R5a.02 | B25/100 | 3988 | K | https://www.tdk-electronics.tdk.com/inf/50/db/ntc/NTC_Mini_sensors_S861.pdf | 06.12.2026 | printed 3988 ±0.3% |
| R5a.03 | B value tolerance | 0.3 | percent | https://www.tdk-electronics.tdk.com/inf/50/db/ntc/NTC_Mini_sensors_S861.pdf | 06.12.2026 | printed "%"; "B value tolerance = 0.3%, resistance tolerance = ±1%" |
| R5a.04 | resistance tolerance | ±1 | percent | https://www.tdk-electronics.tdk.com/inf/50/db/ntc/NTC_Mini_sensors_S861.pdf | 06.12.2026 | same heading; printed "%" |
| R5a.05 | rated temperature TR | 25 | degC | https://www.tdk-electronics.tdk.com/inf/50/db/ntc/NTC_Mini_sensors_S861.pdf | 06.12.2026 | printed "°C" |
| R5a.06 | max. power at 25 °C, P25 | 60 | mW | https://www.tdk-electronics.tdk.com/inf/50/db/ntc/NTC_Mini_sensors_S861.pdf | 06.12.2026 | |
| R5a.07 | dissipation factor δth (in air) | 1.5 | mW/K | https://www.tdk-electronics.tdk.com/inf/50/db/ntc/NTC_Mini_sensors_S861.pdf | 06.12.2026 | the cell reads "approx. 1.5 / 3.2"; the second figure is for the 350 mm lead version |
| R5a.08 | thermal cooling time constant τc (in air) | 15 | s | https://www.tdk-electronics.tdk.com/inf/50/db/ntc/NTC_Mini_sensors_S861.pdf | 06.12.2026 | the cell reads "approx. 15 / 12" |
| R5a.09 | heat capacity Cth | 22.5 | mJ/K | https://www.tdk-electronics.tdk.com/inf/50/db/ntc/NTC_Mini_sensors_S861.pdf | 06.12.2026 | the cell reads "approx. 22.5 / 38.4" |
| R5a.10 | component length | 50 | mm | https://www.tdk-electronics.tdk.com/inf/50/db/ntc/NTC_Mini_sensors_S861.pdf | 06.12.2026 | ordering table, B57861S0103F045 row |

## 6. Insulating board: BASF Styrodur 2800 C extruded polystyrene (XPS)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R6.01 | board thickness, option 1 | 20 | mm | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | section 3.1, table "Thermal conductivity W/(m·K) and thermal resistance (m²·K)/W of Styrodur®", April 2016; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6.02 | 2800 C, 20 mm, declared thermal conductivity λD | 0.033 | W/(m*K) | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | "λD = declared thermal conductivity according to DIN EN 13164"; printed "W/(m·K)"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6.03 | 2800 C, 20 mm, declared thermal resistance RD | 0.60 | m^2*K/W | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | printed "(m²·K)/W"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6.04 | 2800 C, 20 mm, rated value λB (DIN 4108) | 0.034 | W/(m*K) | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | printed "W/(m·K)"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6.05 | board thickness, option 2 | 40 | mm | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | same table; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6.06 | 2800 C, 40 mm, declared thermal conductivity λD | 0.033 | W/(m*K) | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | printed "W/(m·K)"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6.07 | 2800 C, 40 mm, declared thermal resistance RD | 1.20 | m^2*K/W | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | printed "(m²·K)/W"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6.08 | 2800 C, 30 mm, declared thermal resistance RD | 0.90 | m^2*K/W | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | the 30 mm row gives λD 0.033; printed "(m²·K)/W"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6.09 | application temperature limit | 75 | degC | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | section 2, DIN EN 14706; the same 75 for all five types; printed "°C"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6.10 | 2800 C board length x breadth | 1,250 x 600 | mm | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | surface "textured"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6.11 | linear coefficient of thermal expansion, longitudinal | 0.08 | mm/(m*K) | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | printed "mm/(m·K)"; transverse 0.06; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6.12 | thermal conductivity at 20 °C (example 3035 CS, 60 mm) | 0.036 | W/(m*K) | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | section 3.3, temperature dependency, standard values; printed "W/(m·K)"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6.13 | thermal conductivity at 50 °C (example 3035 CS, 60 mm) | 0.039 | W/(m*K) | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | same table; printed "W/(m·K)"; third-party copy of a BASF document, hosted by the retailer Back to Earth |

## 6a. Alternative insulating board: BASF Styrodur 3000 CS

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R6a.01 | 3000 CS, 30 mm, declared thermal conductivity λD | 0.033 | W/(m*K) | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | 3000 CS has no 20 mm row; printed "W/(m·K)"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6a.02 | 3000 CS, 30 mm, declared thermal resistance RD | 0.90 | m^2*K/W | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | printed "(m²·K)/W"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6a.03 | 3000 CS, 50 mm, declared thermal conductivity λD | 0.033 | W/(m*K) | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | printed "W/(m·K)"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6a.04 | 3000 CS, 50 mm, declared thermal resistance RD | 1.50 | m^2*K/W | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | printed "(m²·K)/W"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6a.05 | 3000 CS, 50 mm, rated value λB (DIN 4108) | 0.034 | W/(m*K) | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | printed "W/(m·K)"; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6a.06 | board thickness, option 3 | 50 | mm | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | same table; third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6a.07 | 3000 CS compressive stress at 10% deformation | 300 | kPa | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | CS(10\Y); third-party copy of a BASF document, hosted by the retailer Back to Earth |
| R6a.08 | 3000 CS board length x breadth | 1,265 x 615 | mm | https://www.backtoearth.co.uk/wp-content/uploads/2023/10/styrodur_technical_data.pdf | 06.12.2026 | surface "smooth"; third-party copy of a BASF document, hosted by the retailer Back to Earth |

## 7. Microcontroller board: Arduino UNO R3 (SKU A000066)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R7.01 | main processor clock speed | 16 | MHz | https://docs.arduino.cc/hardware/uno-rev3/ | 06.12.2026 | Tech Specs: "Main Processor: ATmega328P 16 MHz" |
| R7.02 | I/O voltage | 5 | V | https://docs.arduino.cc/hardware/uno-rev3/ | 06.12.2026 | Tech Specs |
| R7.03 | input voltage (nominal) | 7-12V | V | https://docs.arduino.cc/hardware/uno-rev3/ | 06.12.2026 | Tech Specs |
| R7.04 | DC current per I/O pin | 20 | mA | https://docs.arduino.cc/hardware/uno-rev3/ | 06.12.2026 | Tech Specs |
| R7.05 | analog input pins | 6 | count | https://docs.arduino.cc/hardware/uno-rev3/ | 06.12.2026 | Tech Specs |
| R7.06 | weight | 25 | g | https://docs.arduino.cc/hardware/uno-rev3/ | 06.12.2026 | Tech Specs, Dimensions |
| R7.07 | width | 53.4 | mm | https://docs.arduino.cc/hardware/uno-rev3/ | 06.12.2026 | Tech Specs, Dimensions |
| R7.08 | length | 68.6 | mm | https://docs.arduino.cc/hardware/uno-rev3/ | 06.12.2026 | Tech Specs, Dimensions |
| R7.09 | VIN, DC barrel jack voltage range, min | 7 | V | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | section 2.2 Power Consumption |
| R7.10 | VIN, DC barrel jack voltage range, max | 12 | V | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | "The VIN input voltage can get up to 20V, but this is its absolute maximum rating" |
| R7.11 | conservative thermal limit for the whole board, max | 85 | degC | https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf | 06.12.2026 | printed "°C"; section 2.1; min -40 °C |

## 7a. Alternative microcontroller board: Arduino Nano (SKU A000005)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R7a.01 | processor clock speed | 16 | MHz | https://docs.arduino.cc/hardware/nano/ | 06.12.2026 | Tech Specs: "Processor: ATmega328 16 MHz" |
| R7a.02 | I/O voltage | 5 | V | https://docs.arduino.cc/hardware/nano/ | 06.12.2026 | Tech Specs |
| R7a.03 | DC current per I/O pin | 20 | mA | https://docs.arduino.cc/hardware/nano/ | 06.12.2026 | Tech Specs |
| R7a.04 | analog input pins | 8 | count | https://docs.arduino.cc/hardware/nano/ | 06.12.2026 | Tech Specs |
| R7a.05 | weight | 7 | g | https://docs.arduino.cc/hardware/nano/ | 06.12.2026 | Tech Specs, Dimensions |
| R7a.06 | width | 18 | mm | https://docs.arduino.cc/hardware/nano/ | 06.12.2026 | Tech Specs, Dimensions |
| R7a.07 | length | 45 | mm | https://docs.arduino.cc/hardware/nano/ | 06.12.2026 | Tech Specs, Dimensions |
| R7a.08 | conservative thermal limit for the whole board, max | 85 | degC | https://docs.arduino.cc/resources/datasheets/A000005-datasheet.pdf | 06.12.2026 | printed "°C"; section 2.1; min -40 °C |

## 8. Frame stock: Framing Tech 20 x 20-05 aluminium T-slot profile (a T-slot on each side)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R8.01 | weight (mass per length) | 0.491 | kg/m | https://www.framingtech.com/products/metric-profiles/20mm-with-5mm-t-slot/20-x-20-05 | 06.12.2026 | the page states "0.491 kg/m (0.330 lbs/ft)"; material 6063-T6 Aluminum, clear anodized |
| R8.02 | surface area (cross-section) | 1.82 | cm^2 | https://www.framingtech.com/products/metric-profiles/20mm-with-5mm-t-slot/20-x-20-05 | 06.12.2026 | printed "1.82 cm²" |
| R8.03 | moment of inertia I(x) | 0.74 | cm^4 | https://www.framingtech.com/products/metric-profiles/20mm-with-5mm-t-slot/20-x-20-05 | 06.12.2026 | printed "I(x) = 0.74 cm⁴, I(y) = 0.74 cm⁴" |
| R8.04 | stock length | 3 | m | https://www.framingtech.com/products/metric-profiles/20mm-with-5mm-t-slot/20-x-20-05 | 06.12.2026 | printed "3 meters (118 in) (9.8 ft)" |
| R8.05 | profile | 20mm x 20mm T-Slot Profile, light duty, center-bore for an M5 | text | https://www.framingtech.com/products/metric-profiles/20mm-with-5mm-t-slot/20-x-20-05 | 06.12.2026 | |

## 8a. Alternative frame stock: Framing Tech 20 x 20-05 2SA (T-slots on adjacent sides, the other sides smooth)

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R8a.01 | weight (mass per length) | 0.54 | kg/m | https://www.framingtech.com/20-x-20-05-2sa | 06.12.2026 | the page states "0.54 kg/m (0.362 lbs/ft)" |
| R8a.02 | surface area (cross-section) | 2.01 | cm^2 | https://www.framingtech.com/20-x-20-05-2sa | 06.12.2026 | printed "2.01 cm²" |
| R8a.03 | moment of inertia I(x) | 0.82 | cm^4 | https://www.framingtech.com/20-x-20-05-2sa | 06.12.2026 | printed "I(x)= 0.82 cm⁴, I(y) = 0.82 cm⁴" |
| R8a.04 | stock length | 3 | m | https://www.framingtech.com/20-x-20-05-2sa | 06.12.2026 | printed "3 meters (118 in) (9.8 ft)" |

## 9. Feet: Ganter GN 6311.4 adjustable feet, steel base and stem, M 10 thread

| row | quantity | value | unit | source URL | retrieved | note |
|---|---|---|---|---|---|---|
| R9.01 | GN 6311.4-50-M10-37-N, static load | 13 | kN | https://docs.rs-online.com/518c/A700000016021744.pdf | 06.12.2026 | printed "[KN]" in column "Static load [KN]"; base without coating; datasheet 7/2023; third-party copy of a Ganter datasheet, hosted by RS |
| R9.02 | GN 6311.4-50-M10-37-N, thread d2 | M 10 | text | https://docs.rs-online.com/518c/A700000016021744.pdf | 06.12.2026 | the dimension columns carry no unit in the extracted text; third-party copy of a Ganter datasheet, hosted by RS |
| R9.03 | GN 6311.4-50-M10-37-R, static load | 14 | kN | https://docs.rs-online.com/518c/A700000016021744.pdf | 06.12.2026 | printed "[KN]"; base with thermoplastic elastomer (TPE) no-slip coating; third-party copy of a Ganter datasheet, hosted by RS |
| R9.04 | GN 6311.4-50-M10-37-G, static load | 13 | kN | https://docs.rs-online.com/518c/A700000016021744.pdf | 06.12.2026 | printed "[KN]"; base with acetal (POM) technopolymer coating; third-party copy of a Ganter datasheet, hosted by RS |
| R9.05 | GN 6311.4-50-M12-41-N, static load | 13 | kN | https://docs.rs-online.com/518c/A700000016021744.pdf | 06.12.2026 | printed "[KN]"; M 12 alternative; third-party copy of a Ganter datasheet, hosted by RS |
