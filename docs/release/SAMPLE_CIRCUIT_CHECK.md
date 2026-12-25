# Sample circuit check: the nine example boards against the data sheets

Status: draft, 2026-12-23. Checked at the head of `integrate-2026-12-21`.

**Warning:** This is a check by reading. We did not build or test any hardware. We did not run the boards, and we did
not run a circuit simulation. A finding in this file is a difference between a board file and a data sheet, or an
open question. A board with no finding is not proven.

## Summary

We read the pin map of every IC, regulator, converter, memory and diode with a part number on the nine boards. We
compared each map with the manufacturer's data sheet for the exact package. We also checked supply ranges, external
parts, enable and reset pins, unused pins, decoupling, polarity, voltage ratings, and the net rules of each board.

Two findings are "wrong". Both are on `fpga_bga_6layer`. Eight findings are "weak". While we fixed the boards we found two more: the claim of 2.5 A for each motor, and the note on reverse input on `buck_5v`. Both are in the fix status. The other pin maps agree with
their data sheets on every pin that we could compare.

| Board | Wrong | Weak | Note |
|---|---|---|---|
| `sensor_node` | 0 | 0 | 5 |
| `usbc_uart` | 0 | 0 | 4 |
| `buck_5v` | 0 | 1 | 3 |
| `rs485_isolated` | 0 | 3 | 3 |
| `motor_driver` | 0 | 2 | 3 |
| `adc_frontend` | 0 | 0 | 5 |
| `macropad_4x4` | 0 | 1 | 3 |
| `rp2040_4layer` | 0 | 1 | 4 |
| `fpga_bga_6layer` | 2 | 0 | 6 |
| Total | 2 | 8 | 36 |

### Wrong findings

- `fpga_bga_6layer` F1: the five LVDS inputs are on bank 3 with VCCIO_3 at 3.3 V. The data sheet supports an LVDS25 input
  only with VCCIO at 2.5 V. See the proposed change in the F1 row.
- `fpga_bga_6layer` F2: the PLL ground balls GNDPLL0 and GNDPLL1 are on board ground. The data sheet says that they
  must not be. See the proposed change in the F2 row.

### Fix status (2026-12-23)

The generators carry the fixes below. The board files changed on `fpga_bga_6layer`, `motor_driver`,
`rs485_isolated` and `rp2040_4layer`. The other boards are made again with new note text only. The routing results
in the board READMEs were from the old files. We have now routed all nine boards again (see the routing section below).
For each changed board we made it again with its generator, then ran KiCad ERC and DRC on the unrouted board with
the schematic parity check. The DRC shows the same violation types as before the change (the open connections, and
silk warnings; the silk warnings rise with the number of new parts). The ERC is unchanged: two pin-to-pin warnings
on `fpga_bga_6layer`, one on `sensor_node`, and one error on `usbc_uart` (the V3 output of U2 joins the output of U3, as
the CH340 data sheet asks at 3.3 V). No test file uses the example boards.

| Finding | Status | What we did |
|---|---|---|
| F1 | fixed | U5 `AP2112K-2.5` gives +2V5. VCCIO_3 (E4, G4) is on it, with 100 nF. CLK12 moved from ball F3 to ball L5 (GBIN5, bank 2). The 15 X pins in bank 3 are 2.5 V I/O: the board notes say so. |
| F2 | fixed | GNDPLL0 and GNDPLL1 are nets of their own. Each PLL has a filter, 100 ohm, 4.7 uF and 100 nF, and the capacitors return to its GNDPLL net, as the iCE40 Hardware Checklist asks (D21, sections 2.1 and 2.2, Figure 2.1). The checklist applies the filter even when the PLL is not used. |
| B5 | limit stated | No TVS diode fits 7 V to 30 V and also clamps below 35 V. D1 stays. The notes and the README say that it clips small transients only. We found one more fault while we did this: D1 is bidirectional, so the old note about reverse input was wrong. The note is corrected. The board has no reverse protection. |
| M2, M3 | changed | The data sheet gives 2 A RMS at 25 C on FR-4 and 3.6 A peak (D9, section 8.2.2.2). The old claim of 2.5 A for each motor was wrong. The board now claims 2 A each, 4 A on VM. R(ILIM) stays 27k (trip 2.2 A to 2.6 A). A higher trip current is not supported by the data sheet. The TVS diode stays with a stated limit, as for B5. |
| R3, R4 | fixed | Pins 11 and 14 are the net GND2C and join the bus ground through FB2. Pin 12 is VISOOUT and joins VISOIN (pin 19) through FB1. Pin 16 and pin 20 stay on the bus ground. The GND2 pour has a notch around FB1 and FB2. The ferrite beads have no part number: the data sheet gives about 2 kohm at 100 MHz and we confirmed no part. |
| R6 | limit stated | The real gap is 6 mm at the pours and 7.25 mm between the pads of U1. The package gives 7.7 mm and 7.6 mm. The README says that the board does not reach the package rating and states no working voltage. |
| P4 | fixed | The note now says: one column high, rows with pull-downs. |
| Q6 | fixed | Class `USB` is 0.28 mm wide: 90.3 ohm with the project formula. The fab rules allow it (minimum track 0.127 mm). |
| S9 and the note rows | fixed | The hole value text follows the footprint (M2). J2 pin 4 of `sensor_node` is named as the TX output. `usbc_uart` states that J2 has two outputs. The AGND note of `macropad_4x4` follows the Pico data sheet. |
| README warning | changed | The warning says: checked by reading, not built or tested. |

Not changed, and still open: R9, B6, B7, B8, A3 to A7, P8, Q5, Q8 to Q10, F6 to F12, S4, S5, M5 to M7, T6 to T7 and
everything under "Not checked". The ferrite beads of `rs485_isolated` and the oscillator, crystal and fuse parts on
other boards still have no part number. We did not add a part that we could not confirm from a data sheet.

### Routing of the corrected boards (2026-12-23)

We routed all nine boards again with `examples/boards/tools/route.py`, with the budget of each board, on the CPU with four
threads, one board at a time. We compared each result with the result of commit `7ddaf37` (the old boards). The router
code was not changed. The READMEs, notes, pictures and `result.json` files are new, and the "to measure again" marks are gone.

| Board | Connections | Open | KiCad errors | Exit | Time | Against 7ddaf37 |
|---|---|---|---|---|---|---|
| `sensor_node` | 50 | 0 | 0 | 0 | 36 s | same result (51 s before) |
| `usbc_uart` | 55 | 0 | 0 | 2 | 66 s | same two failed rules, worse numbers: coupled on 16 % (24 %), lengths 0.88 mm apart (0.59 mm) |
| `buck_5v` | 29 | 0 | 0 | 0 | 19 s | same result |
| `adc_frontend` | 47 | 0 | 0 | 0 | 20 s | same result |
| `macropad_4x4` | 65 | 0 | 0 | 0 | 46 s | same result |
| `rs485_isolated` | 52 (50) | 0 | 0 | 0 | 65 s | clean with the 6 mm rule, with the two ferrite beads |
| `motor_driver` | 44 | 0 | 0 | 2 | 71 s | same exit code: the fab check rejects the thermal vias of the library footprint. VM narrower than its rule on 6.45 mm (13.84 mm before) |
| `rp2040_4layer` | 133 | 0 | 0 | 2 | 90 s | same six failed rules, nearly the same numbers (see below) |
| `fpga_bga_6layer` | 221 (209) | 20 (23) | 6 (7) | 2 | 1295 s | not finished, as before; see below |

Why some results moved: the router gives a different result for the same circuit and placement when the order of the
parts in the board file changes. Making a board again with the generator gives new ids and a new order. `usbc_uart` shows
this: its circuit and placement did not change, and the USB pair moved from 24 % to 16 % coupling.

**`usbc_uart`, RULES NOT MET.** The pair `/USB_D+` and `/USB_D-` runs at its 0.2 mm gap on 16 % of its length (80 % is
needed), and the two lengths differ by 0.88 mm (0.5 mm is allowed). The cause is the board and the router. The pair has
five pads on each net, and the pads of J1 are interleaved. The 80 % and the 0.5 mm are limits of the router
(`COUPLED_SHARE` and `match_mm` in `copperway/verify/si_rules.py`). The rules file of the board gives only the gap. The
CH340C data sheet gives neither limit. We changed neither the board nor the rule.

**`rp2040_4layer`, RULES NOT MET.** The router already used the width for 90 ohm on most of the pair before we set the class
`USB` to 0.28 mm, so the class change did not change the result: it makes the class agree with the rules file and the
data. The six failed rules are the same as before. Pieces beside the pads (0.64 mm and 1.69 mm on `/USB_D+` and `/USB_D-`,
2.23 mm and 2.19 mm on the two nets at the connector) are 0.2 mm wide (101.9 ohm), because the pads of U1 are 0.2 mm wide
on a 0.4 mm pitch. The pairs run at the gap on 27 % and 33 % (24 % and 28 % before). Each half is short and has a series
resistor of 27 ohm (the RP2040 data sheet asks for it), so the pads take a large part of the length. The cause is the
board and the router. A data sheet or a calculation does not support a change of the rule, so we kept it.

**`fpga_bga_6layer`, not finished.** The run ended with 20 open connections (all "not finished in the time limit"), 6 skew
errors, and 7 failed rules of the rules file. Against the old board, the open connections fell from 23 to 20 and the
pairs are coupled more (59 % to 72 %, before 12 % to 59 %). One thing is worse: the halves of the pair `LVDS2` differ by
5.34 mm (before, no pair was above 0.5 mm), and the LVDS group differs by 12.34 mm (6.69 mm). The nets of the second PLL
filter, the 2.5 V supply and its capacitor are routed. We think that the time limit causes the length error, as on the old
board. We did not test it with a longer budget. There is no routed copy of this board, as before.

We read the pictures once. The new text in them is the same silk text as before. In `rs485_isolated` the labels of C5 and
FB2 and of C1 and C2 touch each other, and the labels H1 and H2 are cut by the board edge. In `buck_5v` the labels of C1, C3, U1 and C4 overlap, and D2 touches R4. In `sensor_node`, `usbc_uart`, `rp2040_4layer` and `motor_driver` a few labels touch parts or each other. This was so before the change, and we did not move any part for it. We
moved FB2, R2 and R3 to stop the courtyards from overlapping. No part is outside a board. The KiCad pictures do not show
the pours.

### Two boards without a crossing in the USB pair (2026-12-23, later)

On `usbc_uart` the two channels of the ESD part U1 are exchanged (T1). On `rp2040_4layer` the resistors R1 and R2 changed places,
and each is turned by 180 degrees (Q3). ERC, DRC with parity and the net comparison find nothing new. We routed both again with the same
router, on the CPU with three threads. The check of the pair was corrected in between, so the old boards are given by the
corrected check too.

| Board, pair | Coupled, before | Coupled, now | Lengths apart, before | Lengths apart, now |
|---|---|---|---|---|
| `usbc_uart`, `USB_D` | 19 % | 31 % | 0.04 mm | 0.05 mm |
| `rp2040_4layer`, `USB_CON_D` (J1 to R1, R2) | 34 % | 59 % | 2.09 mm | 0.96 mm |
| `rp2040_4layer`, `USB_D` (R1, R2 to U1) | 30 % | 80 % | 0.24 mm | 0.04 mm |

Both boards have 0 open connections and 0 KiCad errors. **Both still end with `RULES NOT MET`.** `usbc_uart` misses one rule: the coupling
(80 % is needed). `rp2040_4layer` misses six: the coupling and the lengths (0.5 mm is allowed) of `USB_CON_D`, and the 90 ohm on
0.7 to 1.7 mm of each of the four nets, beside narrow pads. The pair from the resistors to U1 now meets its pair rule. These
numbers replace the ones above for the two boards.

### Effect on the router tests

The routing section above replaces the old results of the nine boards. Compare any new measurement with these numbers, not
with `7ddaf37`.

## How we made the check

1. We read the pin to net map of each part from the `.kicad_pcb` file of the board. The `make_board.py` script of
   each board is the source of these files. Run it with the Python of KiCad 10 to make them again. We ran no KiCad
   program and no generator. We changed no board file.
2. We read the ball names of the iCE40 symbol from the KiCad 10 library file on this PC.
3. We downloaded each data sheet into its own new folder, converted it to text with `pdftotext`, and read the text. We
   did not run anything that came from a download. We searched the web for public part numbers only.
4. We state a data sheet fact only after we read it in the file. A part with no readable data sheet is marked "not
   checked".
5. Calculated values (a track width for a current, an impedance, a divider result) are our own. They are marked
   "calculated". They are not data sheet facts.

Levels:

- **wrong:** The board does not work, or a part can be damaged.
- **weak:** The board works, but it goes against the advice of the data sheet.
- **note:** A small point, a missing detail, or a text that does not match.
- **ok:** We compared the item and found no difference. Ok rows are not counted.

## Data sheets that we read

The reference in a finding is the number in the first column, then the section, table or page.

| Ref | Document | Revision and date | URL |
|---|---|---|---|
| D1 | Microchip, ATtiny1614/1616/1617 data sheet (DS40002204) | DS40002204A, 05/2020 | [Microchip, ATtiny1614 data sheet](https://ww1.microchip.com/downloads/aemDocuments/documents/MCU08/ProductDocuments/DataSheets/ATtiny1614-16-17-DataSheet-DS40002204A.pdf) |
| D2 | Microchip, MCP1700 Low Quiescent Current LDO | DS20001826E, 2018 (a later revision F exists, not opened) | [Microchip, MCP1700 data sheet](https://ww1.microchip.com/downloads/en/DeviceDoc/MCP1700-Low-Quiescent-Current-LDO-20001826E.pdf) |
| D3 | Bosch Sensortec, BME280 data sheet | document BST-BME280-DS001-24, revision 1.24, 02/2024 | [Bosch Sensortec, BME280 data sheet](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme280-ds002.pdf) |
| D4 | Diodes Inc, AP63200/AP63201/AP63203/AP63205 | DS41326 rev. 3-2, 11/2024 | [Diodes Inc, AP63200 data sheet](https://www.diodes.com/assets/Datasheets/AP63200-AP63201-AP63203-AP63205.pdf) |
| D5 | Diodes Inc, AP2112 600 mA CMOS LDO | DS39724 rev. 2-2, 06/2017 | [Diodes Inc, AP2112 data sheet](https://www.diodes.com/assets/Datasheets/AP2112.pdf) |
| D6 | STMicroelectronics, USBLC6-2 | DS4260 rev. 7, 12/2021 | [STMicroelectronics, USBLC6-2 data sheet](https://www.st.com/resource/en/datasheet/usblc6-2.pdf) |
| D7 | WCH, CH340 data sheet | version 3C (copy on a distributor server; a later version exists, not opened) | [WCH, CH340 data sheet, copy of version 3C](https://wiki.kamamilabs.com/images/2/29/CH340DS1.PDF) |
| D8 | Analog Devices, ADM2582E/ADM2587E | rev. G (a copy on a distributor server; the Analog Devices server did not answer, rev. H is current) | [Analog Devices, ADM2587E data sheet, copy of rev. G](https://xonstorage.z8.web.core.windows.net/pdf/analogdevices_adm2582ebrwz_apr22_xonlink.pdf) and [current file on the Analog Devices site](https://www.analog.com/media/en/technical-documentation/data-sheets/adm2582e-2587e.pdf) |
| D9 | Texas Instruments, DRV8871 | SLVSCY9B, 07/2016 | [Texas Instruments, DRV8871 data sheet](https://www.ti.com/lit/ds/symlink/drv8871.pdf) |
| D10 | Microchip, MCP3204/3208 | DS21298E, 2008 | [Microchip, MCP3204 data sheet](https://ww1.microchip.com/downloads/en/DeviceDoc/21298e.pdf) |
| D11 | Microchip, MCP6001/1R/1U/2/4 | DS20001733K, 2019 (a copy on a distributor server; the Microchip server refused the download) | [Microchip, MCP6002 data sheet, distributor copy](https://static.chipdip.ru/lib/186/DOC027186897.pdf) |
| D12 | Texas Instruments, REF30E and REF30 | SBVS032K, 12/2025 | [Texas Instruments, REF30 data sheet](https://www.ti.com/lit/ds/symlink/ref30.pdf) |
| D13 | Raspberry Pi, RP2040 datasheet | release 14, build 17/12/2026 | [Raspberry Pi, RP2040 datasheet](https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf) |
| D14 | Raspberry Pi, Hardware design with RP2040 | release 2, build 20/08/2026 | [Raspberry Pi, Hardware design with RP2040](https://datasheets.raspberrypi.com/rp2040/hardware-design-with-rp2040.pdf) |
| D15 | Raspberry Pi, Pico datasheet | release 22, build 19/11/2026 | [Raspberry Pi, Pico datasheet](https://datasheets.raspberrypi.com/pico/pico-datasheet.pdf) |
| D16 | Winbond, W25Q16JV | revision D, 08/2016 (a copy on a distributor server; the Winbond server refused the download) | [Winbond, W25Q16JV data sheet, distributor copy](https://store.comet.bg/download-file.php?id=15463) |
| D17 | Lattice, iCE40 LP/HX Family Data Sheet | FPGA-DS-02029-4.2, 10/2023 (version 4.3 of 03/2025 exists, not opened) | [Lattice, iCE40 LP/HX data sheet, distributor copy](https://static.chipdip.ru/lib/054/DOC044054632.pdf) |
| D18 | Lattice, iCE40 Programming and Configuration | FPGA-TN-02001-3.4, 12/2022 | [Lattice, iCE40 Programming and Configuration, copy](https://iot-kmutnb.github.io/blogs/fpga/ice40_foss_tools/iCE40_Programming_Configuration_2022.pdf) |
| D19 | Diodes Inc, BAV16W/1N4148W | DS30086 rev. 32-2 | [Diodes Inc, 1N4148W data sheet](https://www.diodes.com/assets/Datasheets/ds30086.pdf) |
| D20 | Lattice, answer 5758 about the VCCPLL parts | web page, read 2026-12-23 | [Lattice, answer 5758](https://www.latticesemi.com/support/answerdatabase/5/7/5/5758) |
| D21 | Lattice, iCE40 Hardware Checklist | FPGA-TN-02006-2.4, 09/2025 | [Lattice, iCE40 Hardware Checklist](https://www.latticesemi.com/view_document?document_id=47779) |

## Board 1: `sensor_node`

Parts with a part number: U1 ATtiny1614-SS, U2 MCP1700-3302E, U3 BME280, D1 B5819W, SW1 B3U-1000P, three connectors.

| Ref | Item | Level | Finding | Source |
|---|---|---|---|---|
| S1 | U1, SOIC-14 | ok | All 14 pins agree: VDD 1, PA4 2 (LED), PA5 3 (BUTTON), PA6 4, PA7 5, PB3 6 (RXD), PB2 7 (TXD), PB1 8 (SDA), PB0 9 (SCL), PA0 10 (UPDI), PA1 to PA3 11 to 13, GND 14. Supply range is 1.8 V to 5.5 V. The board gives 3.3 V. | D1 section 4.1 (p. 14), Table 5-1, Table 36-2 |
| S2 | U1, UART names | note | The net TXD is the TxD output of U1. J2 pin 4 carries it with the name TXD. A USB-UART cable must join its RX line to this pin. Say so in the README. | D1 Table 5-1 |
| S3 | U2, SOT-23 | ok | Pins agree: GND 1, VOUT 2, VIN 3. Input range is 2.3 V to 6.0 V (absolute maximum 6.5 V). C1 and C2 are 1 uF ceramic, the value that the data sheet uses for a stable output. | D2 Table 3-1 (p. 11), section 1.0, features |
| S4 | C2, 1 uF in 0603 | note | The data sheet tests with 1 uF X5R or X7R. A small ceramic part loses capacity under DC bias. Use 2.2 uF for margin. This is our advice, not a data sheet text. | D2 section 1.0 |
| S5 | U2, low input | note | J1 is rated 3.6 V to 6 V. D1 drops part of that, and the LDO needs a dropout voltage. At the low end the 3.3 V rail can fall below 3.3 V. All loads still work (U1 from 1.8 V, U3 from 1.71 V). The forward voltage of D1 is not checked. | D2, D1 Table 36-2, D3 Table 1 |
| S6 | U3, LGA-8 | ok | Pins agree: GND 1, CSB 2, SDI 3 (SDA), SCK 4 (SCL), SDO 5, VDDIO 6, GND 7, VDD 8. CSB is on VDDIO, as I2C needs. SDO on ground gives address 0x76. The 4.7k pull-ups and the 100 nF capacitors agree with the connection diagram. VDD range is 1.71 V to 3.6 V. | D3 section 7.1 Table 35 (p. 38), section 7.2 (p. 39), section 6.2 (p. 32), Table 1 |
| S7 | D1, B5819W | note | The polarity is right: pad 1 (cathode) is on VIN_P. A reversed battery is blocked. Several makers sell the name B5819W. The board names no maker, so no data sheet applies. The ratings are not checked. | none |
| S8 | D2 and R3, LED | ok | The cathode goes to R3 and ground. The LED part is not named: ratings not checked. | none |
| S9 | H1 to H4, value text | note | The value is "M3", but the footprint is the 2.2 mm M2 hole. The same happens on `usbc_uart`, `adc_frontend`, `macropad_4x4` and `rp2040_4layer`. The default value in `kgen.py` `Design.hole` is the cause. | board file |
| S10 | Net rules | ok | Class `Power` is 0.4 mm. The currents are below 50 mA, so the width is enough. There is no rules file. | calculated |

## Board 2: `usbc_uart`

Parts with a part number: U1 USBLC6-2SC6, U2 CH340C, U3 AP2112K-3.3, F1 fuse, J1 USB-C connector.

| Ref | Item | Level | Finding | Source |
|---|---|---|---|---|
| T1 | U1, SOT-23-6 | ok | Pins agree: I/O1 1 and 6 (D+), GND 2, I/O2 3 and 4 (D-), VBUS 5. Until 2026-12-23 D- was on I/O1 and D+ on I/O2. The two channels are equal, so both ways are right: the data sheet gives one value for "any I/O pin to GND", it names no channel for D+ or D- in its pin list, and it states a capacitance match of 0.015 pF for the balance of D+ and D-. The VBUS pin is on +5V after F1. The data sheet gives VRM 5.25 V. | D6 page 1 and Table 2 (p. 2) |
| T2 | U2, SOP-16 | ok | Pins agree: GND 1, TXD 2, RXD 3, V3 4, UD+ 5, UD- 6, pins 7 and 8 empty, CTS 9, DSR 10, RI 11, DCD 12, DTR 13, RTS 14, R232 15, VCC 16. | D7 section 4 |
| T3 | U2, 3.3 V operation | ok | At 3.3 V the data sheet says to join V3 to VCC. VCC must be 3.1 V to 3.6 V. The board does this. C1 puts 100 nF on VCC. Pins 7 and 8 stay open ("must be suspended"). Unused modem inputs may dangle. R232 has a built-in pull-down. | D7 section 5.1, section 6.3 |
| T4 | U3, SOT-23-5 | ok | Pins agree: VIN 1, GND 2, EN 3, NC 4, VOUT 5. EN is on VIN, which means "normal work". Input 5 V is below the 6.0 V recommended maximum. C3 (1 uF) is on the input. C4 (1 uF) and C2 (10 uF) are on the output. All agree with the 1 uF test value. | D5 Pin Descriptions (p. 2), Recommended Operating Conditions (p. 3) |
| T5 | J2, supply pins | note | J2 pin 2 gives +5V and pin 3 gives +3V3. Both are outputs. The README must tell the user to use one of them. | board file |
| T6 | USB pair, 2 layers | note | Tracks of 0.25 mm with a gap of 0.2 mm on the 1.51 mm core give about 123 ohm (calculated with the project formula). The CH340C is a full-speed device and the pair is short. The data sheet gives no impedance. The `rules.yaml` file asks for a gap only. | D7 section 2, calculated |
| T7 | F1, 500 mA | note | The fuse has no part number, no hold or trip current, and no data sheet. Not checked. | none |
| T8 | H1 to H4, value text | note | See S9. | board file |
| T9 | LEDs D1 to D3 | ok | Polarity is right: anode on +3V3, cathode on the resistor or the signal. The TX and RX LEDs light when the idle-high line goes low. The data sheet says TXD is high at idle. | D7 section 5.1 |
| T10 | Net rules | ok | Class `Power` is 0.4 mm. The fuse limits the current to 500 mA. The width is enough (calculated, about 0.12 mm needed). | calculated |

## Board 3: `buck_5v`

Parts with a part number: U1 AP63200WU, D1 SMBJ33CA, L1 (Bourns SRN6045TA footprint), F1 fuse, connectors.

| Ref | Item | Level | Finding | Source |
|---|---|---|---|---|
| B1 | U1, TSOT-23-6 | ok | Pins agree: FB 1, EN 2, VIN 3, GND 4, SW 5, BST 6. Operating input is 3.8 V to 32 V. The board range of 7 V to 30 V is inside it. | D4 Pin Descriptions (p. 2), Recommended Operating Conditions (p. 4) |
| B2 | R1 and R2 | ok | The reference VFB is 0.8 V (0.792 V to 0.808 V). 0.8 V x (1 + 52.3 k / 10 k) = 4.98 V (calculated). The ratio equals the data sheet ratio for 5 V (157 k and 30 k). | D4 Electrical Characteristics (p. 5), Setting the Output Voltage (p. 12), Table 1 (p. 13) |
| B3 | L1, C1 to C6 | ok | L1 is 10 uH, as in Table 1 for 5 V. The input has 2 x 10 uF and the output 2 x 22 uF, as in Table 1. C4 is 100 nF from BST to SW, as the data sheet recommends. | D4 Table 1 (p. 13), pin 6 text |
| B4 | EN, R3 | ok | The data sheet says to attach EN to VIN or leave it open. R3 (100k) ties EN to VIN. The EN rating is 35 V. | D4 Pin Descriptions, Absolute Maximum Ratings (p. 4) |
| B5 | D1, SMBJ33CA | weak | The absolute maximum of VIN is 35 V (40 V for 400 ms). A 33 V TVS clamps far above that at surge current: the maximum clamp is 53.3 V and the minimum breakdown is 36.7 V (values from a distributor listing, the TVS data sheet was not opened). D1 does not protect U1 from a surge. It handles only small transients. Say so in the README, or limit the input range. | D4 Absolute Maximum Ratings (p. 4), distributor listing |
| B6 | Feed-forward capacitor | note | Table 1 lists a C4 of 100 pF across R1 for 5 V, and the text calls it optional. The board has none. | D4 Table 1, section 9 |
| B7 | L1, current rating | note | The part has no number. The data sheet asks for a DC rating at least 35 % above the load (2.7 A for 2 A). The ripple at 30 V input is about 0.83 A, so the peak is about 2.4 A (calculated). The current limit is 2.5 A to 3.1 A. The Bourns data sheet was not opened: not checked. | D4 section 10 (p. 13) |
| B8 | C1 and C2, 10 uF 50 V in 1206 | note | The data sheet says that more than 10 uF of ceramic is enough. A 1206 ceramic loses much of its capacity at 30 V bias. Check the effective value of the part that you buy. | D4 section 11 |
| B9 | Net rules | ok | Class `Power` is 1.0 mm. For 2 A on 35 um outer copper, 0.78 mm gives a 10 degree rise (calculated with the IPC-2221 curve fit). Clearance 0.25 mm at 30 V is not checked: the IPC-2221 table was not available. | calculated |
| B10 | F1, 3 A | ok | The input current at 7 V and 2 A out is about 1.4 A at most (calculated). The fuse has no part number: not checked. | calculated |

## Board 4: `rs485_isolated`

Parts with a part number: U1 ADM2587E, D1 and D2 SMBJ12CA, connectors, a solder jumper.

| Ref | Item | Level | Finding | Source |
|---|---|---|---|---|
| R1 | U1, SOIC-20W | ok | All 20 pins agree: GND1 1, 3, 9, 10; VCC 2 and 8; RxD 4; RE 5; DE 6; TxD 7; GND2 11, 14, 16, 20; VISOOUT 12; Y 13; Z 15; B 17; A 18; VISOIN 19. | D8 Table 10 (p. 8) |
| R2 | Half duplex wiring | note | The board joins Y to A (pins 13 and 18) and Z to B (pins 15 and 17). The data sheet shows this in Figure 41, a drawing that we could not read as text. It agrees with the pin text: Y and A are the non-inverting pins. | D8 Table 10, Figure 41 |
| R3 | U1 pin 16 | weak | The data sheet says: do not connect pin 16 to pin 14 and pin 11. The board puts pins 11, 14, 16 and 20 on one net, GND2, and also on one pour. The data sheet asks for a ferrite bead between pins 11 and 14 and the bus ground (Figure 35). This helps the radiated emissions. The board works without it. | D8 Table 10, PCB Layout and EMI (p. 17) |
| R4 | U1 pins 12 and 19 | weak | The data sheet says to join pin 19 to pin 12 through a ferrite bead and a short trace, and not to put VISOOUT on a plane. The board joins them with a plain net. The function is the same. The emissions can be higher. | D8 Table 10, PCB Layout and EMI (p. 17) |
| R5 | Decoupling | ok | Pin 2: 100 nF and 10 nF (C1, C2). Pin 8: 100 nF and 10 uF (C3, C4). Pins 12 and 11: 10 uF and 100 nF (C5, C6). Pins 19 and 20: 100 nF and 10 nF (C7, C8). All agree with the pin text. | D8 Table 10 |
| R6 | Isolation gap | weak | Table 6 gives 7.7 mm and 7.6 mm for the external air gap (clearance) and the external tracking (creepage) of the package, with a 2500 V rms rating. The board gap is 6 mm. The board does not reach the rating of the package, and the README does not state a working voltage. Say that the board is an example, or widen the gap. | D8 Table 6 (insulation specifications) |
| R7 | RE and DE | ok | RE is active low: R4 pulls it high (receiver off). DE is active high: R5 pulls it low (driver off). Both are safe defaults. | D8 Table 10 |
| R8 | Termination and bias | note | The isolated supply is 3.3 V and gives 15 mA to 29 mA outside the part, depending on the bus. The bias network and the 120 ohm resistor take about 3.7 mA (calculated). That fits. The receiver is fail-safe for open and short inputs, so the bias network is not needed. | D8 Table 14 (p. 18), fail-safe section |
| R9 | D1 and D2, SMBJ12CA | note | The bus pins allow -9 V to +14 V. A 12 V TVS can clamp above +14 V at a surge current. The part has its own 15 kV ESD protection. The TVS data sheet was not opened: not checked. | D8 Table 8 (p. 7) |
| R10 | Supply and rules | ok | VCC may be 3.0 V to 5.5 V. The supply current is up to 90 mA with a 100 ohm load at 3.3 V. Class `Logic` is 0.3 mm. The 6 mm rule in the `.kicad_dru` file covers the gap between the classes `Bus` and `Logic`. | D8 specification table, Table 1 |

## Board 5: `motor_driver`

Parts with a part number: U1 and U2 DRV8871DDA, D1 SMBJ48A, C1 electrolytic, F1 fuse, connectors.

| Ref | Item | Level | Finding | Source |
|---|---|---|---|---|
| M1 | U1 and U2, HSOP-8 | ok | Pins agree: GND 1, IN2 2, IN1 3, ILIM 4, VM 5, OUT1 6, PGND 7 (on ground), OUT2 8, pad on ground. The pad has 8 vias to the planes. The inputs have an internal pull-down of 100 kohm, so an open header is safe. | D9 Pin Functions (p. 3), Electrical Characteristics (p. 5) |
| M2 | R1 and R2, 27k | weak | The trip current is 64 kV / R. The constant VILIM is 59 kV to 69 kV. So 27k gives 2.19 A to 2.56 A, typical 2.37 A. The README says 2.5 A for each motor, so the driver can limit below the claimed current. Use 22k: 2.68 A to 3.14 A. Peak current of the part is 3.6 A. | D9 section 7.3.3, Electrical Characteristics |
| M3 | D1, SMBJ48A | weak | VM has an absolute maximum of 50 V. The TVS has a minimum breakdown of 53.3 V and a maximum clamp of 77.4 V (distributor listing, data sheet not opened). It does not protect U1 and U2. The 48 V stand-off is also above the rated 45 V supply. Say that it handles only small transients. | D9 Absolute Maximum Ratings (p. 3), distributor listing |
| M4 | C1, C2, C3 | ok | The data sheet wants 0.1 uF on VM and bulk capacitance rated for VM. C2 and C3 are 100 nF 100 V. C1 is 100 uF 63 V (the example uses 47 uF). Pin 1 of the radial footprint is plus, and it is on VM. | D9 Pin Functions, Typical Application |
| M5 | F1, 5 A | note | Two motors at 2.5 A make 5 A. A fuse at the same rating can open at the full load. The fuse has no part number: not checked. | none |
| M6 | Net rules | note | Class `Power` is 1.0 mm. At 5 A on 35 um outer copper, 1.0 mm gives about a 53 degree rise (calculated). The curve fit asks for about 2.8 mm for a 10 degree rise. The file `rules.yaml` gives 5 A, so the router makes the track wider. A track drawn by hand with the class width is too thin. The `OUT` nets at 2.5 A give about 11 degrees. | calculated |
| M7 | Clearance at 45 V | note | Class `Power` has a clearance of 0.25 mm at up to 45 V. The IPC-2221 table was not available: not checked. Compare it with the data of your fab. | none |

## Board 6: `adc_frontend`

Parts with a part number: U1 MCP6002, U2 MCP3204-CI/SL, U3 REF3025, FB1 ferrite bead, connectors.

| Ref | Item | Level | Finding | Source |
|---|---|---|---|---|
| A1 | U1, SOIC-8 | ok | Pins agree: VOUTA 1, VINA- 2, VINA+ 3, VSS 4, VINB+ 5, VINB- 6, VOUTB 7, VDD 8. Both amplifiers are followers. The supply range is 1.8 V to 6.0 V. The common-mode range is VSS - 0.3 V to VDD + 0.3 V, so 0 V to 2.5 V is inside it. | D11 Table 3-1, section 1.0 |
| A2 | U2, SOIC-14 | ok | Pins agree: CH0 1, CH1 2, CH2 3, CH3 4, NC 5 and 6, DGND 7, CS 8, DIN 9, DOUT 10, CLK 11, AGND 12, VREF 13, VDD 14. The unused inputs CH2 and CH3 are on ground. VDD range is 2.7 V to 5.5 V. VREF may be 0.25 V to VDD, so 2.5 V is allowed. | D10 Table 3-1 (p. 15 of the PDF), Electrical Characteristics |
| A3 | U2, sample rate | note | At 2.7 V the data sheet limits the clock to 1.0 MHz and the rate to 50 ksps. At 3.3 V the limit lies between these values and the 5 V values. State the rate in the firmware notes. | D10 features, Electrical Characteristics |
| A4 | U2, bypass | note | The data sheet recommends a 1 uF bypass capacitor close to the part. The board has 100 nF on two places (C6, C10) and 10 uF at C7 on the same rail. This is close to the advice. | D10 section 6.4 |
| A5 | U3, SOT-23 | ok | Pins agree: IN 1, OUT 2, GND 3. The data sheet asks for an input bypass above 0.47 uF. The rail has 10 uF and 100 nF. No load capacitor is needed. C9 (1 uF) is on VREF for U2. | D12 Table 5-1 (p. 3), section 8.3 |
| A6 | Input protection | note | J2 and J3 go through 10k to the op amp inputs. The inputs allow VSS - 1 V to VDD + 1 V. A higher input voltage needs a clamp. The board has none. The README says 0 V to 2.5 V. | D11 section 1.0, section 4.1.2 |
| A7 | FB1, 600 ohm | note | The bead has no part number and no current rating. Not checked. | none |
| A8 | Filter values | ok | 10k and 10 nF give 1.6 kHz (calculated). 100 ohm and 1 nF is the usual driver for the converter. | calculated |
| A9 | H1 to H4, value text | note | See S9. | board file |

## Board 7: `macropad_4x4`

Parts with a part number: A1 Raspberry Pi Pico, D1 to D16 1N4148W, SW17 EC11E, 16 Cherry MX switches.

| Ref | Item | Level | Finding | Source |
|---|---|---|---|---|
| P1 | A1, Pico | ok | Pin 36 is 3V3 and the board uses it. The GPIO numbers are read from the KiCad symbol, for example GPIO16 is pin 21. The pin figure of the data sheet is a drawing that we could not read. Pins VSYS, VBUS, 3V3_EN and RUN stay open. 3V3_EN has an internal pull-up, so this is right. | D15 section 2.1 |
| P2 | A1, SDA and SCL | ok | GPIO20 is I2C0 SDA and GPIO21 is I2C0 SCL. | D13 Table 2 (p. 13) |
| P3 | A1, 3V3 load | ok | The Pico 3V3 pin should carry less than 300 mA. The display header takes only a small current. | D15 section 2.1 |
| P4 | Matrix text | weak | The board text says that the firmware drives one column low and reads the rows with pull-ups. The diodes have the cathode on the row and the anode on the key. Current can only flow from column to row. The firmware must drive one column high and read the rows with pull-downs. The hardware is correct for this. The text is not. The Pico has both pull-ups and pull-downs. | D13 Table 635, board file |
| P5 | D1 to D16, 1N4148W | ok | The footprint pad 1 is the cathode. The part is SOD-123, 100 V. Polarity as P4. | D19 page 1, board file |
| P6 | Pico AGND | note | The note says that AGND joins GND inside the Pico. The data sheet says AGND is a separate analogue ground plane, and that you can connect it to digital ground if the ADC is not used. Leaving it open is safe here because no ADC pin is used. Change the sentence. | D15 section 2.1 |
| P7 | SW17, EC11E | ok | Common C is on ground. The A and B pins need pull-ups. The Pico pins have programmable pull-ups. No debounce parts are fitted. | D13 Table 635 |
| P8 | J1, display header | note | The display has no part number. The pin order GND, VCC, SCL, SDA is common, but it varies between modules. There are no I2C pull-ups on the board: the Pico pull-up is weak for 400 kHz. Not checked. | none |
| P9 | H1 to H4, value text | note | See S9. | board file |

## Board 8: `rp2040_4layer`

Parts with a part number: U1 RP2040, U2 W25Q16JVSS, U3 AP2112K-3.3, D1 B5819W, J1 USB-C connector, a crystal.

| Ref | Item | Level | Finding | Source |
|---|---|---|---|---|
| Q1 | U1, QFN-56 | ok | All pins agree: IOVDD 1, 10, 22, 33, 42, 49; DVDD 23 and 50; ADC_AVDD 43; VREG_VIN 44; VREG_VOUT 45; USB_VDD 48; XIN 20; XOUT 21; SWCLK 24; SWD 25; RUN 26; TESTEN 19 (on ground); USB_DM 46; USB_DP 47; QSPI_SD3 51, SCLK 52, SD0 53, SD2 54, SD1 55, SS 56; ground pad 57. GPIO0 is pin 2 and GPIO29 is pin 41. | D13 section 5.5.2 (Tables 636 to 642) |
| Q2 | Decoupling | ok | 100 nF at each IOVDD pin and at USB_VDD, ADC_AVDD and DVDD. 1 uF at VREG_VIN (C17) and at VREG_VOUT (C16), as the data sheet asks. | D14 sections 2.1.2 and 2.1.3 |
| Q3 | USB resistors | ok | The data sheet needs 27 ohm in series on each USB pin. R1 (D+) and R2 (D-) are 27 ohm. Since 2026-12-23 R1 is left of R2 and pad 1 of each points to J1, so that the pair does not cross. The circuit is the same. The pull-ups and pull-downs are inside the part. | D13 Table 641, section 1.4.2 |
| Q4 | Flash and boot | ok | U2 pins agree: /CS 1, DO 2, IO2 3, GND 4, DI 5, CLK 6, IO3 7, VCC 8. QSPI_SS has a 10k pull-up and a 1k resistor to the BOOT key, as in the reference design. | D16 section 3.1 (p. 5), D14 flash section |
| Q5 | Crystal | note | The crystal has the value "12MHz" and no part number. The 15 pF capacitors and the 1k resistor are right for a crystal with 10 pF load and 50 ohm maximum ESR. The reference design uses the Abracon ABM8-272-T3. Name the part. | D14 crystal section |
| Q6 | USB pair impedance | weak | The rules file asks for 90 ohm. Tracks of 0.2 mm with a gap of 0.15 mm on 0.21 mm of prepreg give 103 ohm (calculated with the project formula). The README already states 102 ohm. A width of 0.28 mm gives 90 ohm. Change the class `USB` width in `make_board.py`, or change the target. | calculated |
| Q7 | U3, D1, caps | ok | U3 pins agree with D5 (see T4). D1 has the anode on VBUS and the cathode on +5V. VBUS stays under the 6.0 V limit. C10 (1 uF) in and C11, C12 out. | D5 |
| Q8 | Suffix of U2 | note | The value "W25Q16JVSS" has no temperature or option code. The data sheet says that parts with option "IQ" have quad mode on by default. Name the full part number. | D16 section 3.3 |
| Q9 | USB ESD | note | The board has no ESD part on the USB lines. `usbc_uart` has one. Add one, or say that the board has none. | board file |
| Q10 | Header 5 V | note | J2 pin 1 and J3 pin 20 give +5V after D1. D1 blocks the flow back to VBUS. An outside 5 V source on a header feeds U3 only. | board file |
| Q11 | USB-C CC resistors | ok | R3 and R4 are 5k1 on CC1 and CC2. The USB Type-C specification was not opened: not checked. | none |

## Board 9: `fpga_bga_6layer`

Parts with a part number: U1 iCE40HX4K-BG121, U2 W25Q16JVSS, U3 AP2112K-3.3, U4 AP2112K-1.2, Y1 oscillator, connectors.

| Ref | Item | Level | Finding and proposed change | Source |
|---|---|---|---|---|
| F1 | LVDS inputs, VCCIO_3 | wrong | The LVDS25 input buffer exists in bank 3 only, and only with VCCIO at 2.5 V (the 3.3 V column is empty). The five pairs are on bank 3 (the IOL balls). VCCIO_3 (balls E4 and G4) is on +3V3. The pairs do not meet the data sheet. **Proposed change** in `make_board.py`: add a part U5 `Regulator_Linear:AP2112K-2.5` (SOT-23-5, `VIN` and `EN` on +5V, `VOUT` on a new net +2V5) with a 10 uF and a 100 nF capacitor on +2V5. Before the generic VCCIO rule, add `if name == "VCCIO_3": pins[ball] = "+2V5"`. Bank 3 has 26 balls in use. Ten are the LVDS pairs. Fifteen are X header pins, and one is CLK12 (ball F3, a 3.3 V oscillator output). Those 16 signals become 2.5 V signals. Move CLK12 to a ball of another bank, and write in the README that the X header pins of bank 3 are 2.5 V. Other choice: keep 3.3 V and drop the LVDS claim from the README and the notes. | D17 section 3.1.7 Table 3.7 (p. 19), Table 4.14, section 4.16.1; D5 for the 2.5 V option |
| F2 | GNDPLL0 and GNDPLL1 | wrong | The data sheet says that the PLL ground (GNDPLL) must not be connected to the board ground. The generator uses `name.startswith("GND")`, so the balls C5 and L6 go to GND. **Proposed change** in `make_board.py`: give C5 and L6 a net of their own for each PLL, and connect the ground side of the VCCPLL filter capacitors to that net, not to GND. The FPGA makes the ground connection inside. Open balls are not sufficient, because then the filter has no return. The [Lattice iCE40 Hardware Checklist](https://www.latticesemi.com/view_document?document_id=47779) asks for the filter on both VCCPLL and GNDPLL, also when the PLL is not used. We know the checklist from a search summary only: read it before the change. | D17 section 5.1.2 (p. 38) |
| F3 | VCCPLL filter | ok | R5 (100 ohm) from +1V2 to VCCPLL, with 10 uF, 100 nF and 100 nF to ground. The Lattice answer says that the 100 ohm resistor is needed even when the PLL is not used. The checklist gives the capacitor values and their return: not read, not checked. | D20 |
| F4 | Supplies | ok | VCC 1.14 V to 1.26 V: the AP2112K-1.2 gives 1.182 V to 1.218 V. VCCIO 1.71 V to 3.46 V. VPP_2V5 on 3.3 V is inside 2.30 V to 3.46 V. VCC_SPI on 3.3 V. VPP_FAST stays open. All bank supplies are connected. | D17 Table 4.2 (p. 21), D5 |
| F5 | Configuration pins | ok | CRESET_B has a 10k pull-up to VCCIO_2 (+3V3). CDONE has an internal pull-up; R3 (2k2) adds one. The flash is on the SPI pins: the balls named SDI (J9) and SDO (K9) go to the flash DO and DI. This agrees with the technical note, where SPI_SI is an input to the FPGA. The ball names come from the KiCad symbol. The Lattice pinout file was not opened. | D17 section 5.1.3, D18 Table 9.1, Figure 9.1 |
| F6 | SPI_SI text | note | The text of the data sheet D17 for SPI_SI and SPI_SO in master mode is the reverse of D18, section 9. We followed D18. Check the pin names with the Lattice pinout file before you build. | D17 section 5.1.3, D18 Table 9.1 |
| F7 | U2, SOIC-8 | ok | Pins agree with D16 (see Q4). /WP and /HOLD (IO2, IO3) are on +3V3: this is right for standard SPI. The bitstream of an HX4K is 135 183 bytes, and the flash has 2 MB. | D16 section 3.1, D18 Table 9.2 |
| F8 | LVDS_CLK pair | note | The pair named LVDS_CLK is on GBIN6 (ball G1) and not on GBIN7 (ball F3). The data sheet gives the direct LVDS clock input to global buffer 7 only. F3 carries the single-ended CLK12. The pair works as a data pair. The name suggests more. | D17 section 3.1.3 |
| F9 | U4, thermal | note | The drop is 3.8 V (5 V to 1.2 V). The SOT-23-5 has 184 degrees per watt. At 85 degrees ambient the part can lose about 0.35 W, which is about 90 mA. The HX4K core takes about 1.1 mA static; it grows with the design. Check the core current of your design. | D5 Absolute Maximum Ratings (p. 3), D17 Table 4.7 |
| F10 | Y1, oscillator | note | The value is "12MHz". The footprint is the Abracon ASE 3.2 mm x 2.5 mm. There is no full part number, so the data sheet is not checked. | none |
| F11 | LVDS impedance | note | The class width 0.11 mm with a gap of 0.15 mm on 0.1 mm of prepreg gives 109 ohm (calculated with the project formula). The rules file asks for 100 ohm, and the router widens the pair to about 0.119 mm. Tracks and gaps of 0.09 mm to 0.11 mm need a fab with a fine-line option: not checked. | calculated |
| F12 | Header 5 V | note | J5 pins 1 and 2 give +5V, and J1 takes +5V in. Two 5 V sources on one net are possible. Say which one the user uses. | board file |
| F13 | Net rules | ok | Class `Power` is 0.3 mm. The currents are small. | calculated |

## Not checked

- **Connectors, switches and passive parts with no data sheet reading:** USB-C connector HRO TYPE-C-31-M-12, the USB Type-C
  CC resistors, JST PH and SH connectors, Phoenix MKDS terminal blocks, Omron B3U switch, Cherry MX switches, Alps EC11E
  encoder, Abracon ASE oscillator, all crystals, the fuses, the ferrite beads, the inductor L1 of `buck_5v`, the LEDs.
  Most have no part number in the board file.
- **TVS diodes SMBJ12CA, SMBJ33CA and SMBJ48A:** The values come from distributor listings. We did not open a data sheet.
- **B5819W:** Several makers use the name. We found no single data sheet.
- **KiCad symbols and footprints:** We did not compare the pad layout of each footprint with the land pattern drawing of
  the maker. We compared pin numbers and names only.
- **Lattice iCE40 pinout file (HX4K, BG121):** We could not open it. See F5 and F6. The hardware checklist (D21) is now read. It gives the VCCPLL filter "per pin" (100 ohm, 4.7 uF, 100 nF) and says that GNDPLL must not be on the board ground. It does not say whether GNDPLL0 and GNDPLL1 may share one net. We gave each its own net.
- **Newer revisions:** The current revisions of D2, D7, D8, D11, D16 and D17 were not opened. Check them before you rely on a value.
- **IPC-2221 tables:** We did not have them. Clearance for 30 V and 45 V is not checked. The widths for a current use the
  usual IPC-2221 external-layer curve fit, which we state as "calculated".
- **Fab limits:** Fine tracks, vias and the stackups of the 4-layer and 6-layer boards are not compared with a fab.
- **Fuse and polyfuse choices, thermal rise, EMC and surge behavior:** Not checked.
