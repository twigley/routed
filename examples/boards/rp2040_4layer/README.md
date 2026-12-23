# rp2040_4layer

**Warning:** This board is an example, not a proven design. We checked the circuit against the data sheets by reading, see the [sample circuit check](../../../docs/release/SAMPLE_CIRCUIT_CHECK.md). Nobody built or tested it. Check the circuit again before you use any part of it.

RP2040 microcontroller board. QSPI flash, 12 MHz crystal, USB-C, 3.3 V regulator, all 30 GPIO on two headers.

- Copper layers: 4 (1.6 mm: F.Cu, In1 ground plane, In2 +3V3 plane, B.Cu. 0.21 mm prepreg below each outer layer)
- Rules file: `rules.yaml`, give it with `-c`
- Time budget: 15m

## What it shows

- A QFN with 0.4 mm pitch, where each pad needs its own short escape
- Ground and power planes on the inner layers, reached through vias
- A USB pair with a 90 ohm impedance from the stackup
- Decoupling capacitors on both sides, and a crystal that needs short tracks

## What to check in the routed board

- `all_routed`: All connections are routed and KiCad DRC has no error
- `planes_whole`: In1.Cu and In2.Cu carry no signal track. Vias do not cut a plane into pieces
- `usb_pair`: USB_D+ and USB_D- run coupled over In1.Cu from J1 through R1 and R2 to U1 pins 47 and 46, with no layer change
- `crystal`: XIN and XTAL_O are shorter than 12 mm, on F.Cu, and no other signal runs between them
- `decoupling`: Each of C2 to C7 has a via to its IOVDD pad within 2 mm
- `qspi`: The six QSPI tracks from U1 to U2 are shorter than 25 mm

## Last result

**To measure again:** The board files changed on 2026-12-23 (the class USB is 0.28 mm wide, for 90 ohm). The result below is from the old files.

pcbroute at commit `78189e4`, on the CPU of a laptop with 8 threads, budget 15m:

- 133 connections, 0 open, 0 KiCad DRC errors, 215 s.
- Message: All connections routed, no design-rule errors from the routing.
- Note from the router: narrower than the net class width: +1V1 2.49 mm, +3V3 2.15 mm, /USB_CON_D+ 2.07 mm, /USB_CON_D- 1.72 mm, /USB_D+ 0.31 mm, /USB_D- 0.85 mm.
- Note from the router: differential pair /USB_CON_D+//USB_CON_D-: the 0.15 mm gap holds on 36% of its length; 0.0 mm is closer.
- Note from the router: differential pair /USB_D+//USB_D-: the 0.15 mm gap holds on 33% of its length; 0.0 mm is closer.
- Note from the router: rules file: the impedance check failed (see rules_file.checks in the report).
- Note from the router: rules file: the diff pairs check failed (see rules_file.checks in the report).
- Note from the router: rules file: the reference check failed (see rules_file.checks in the report).
- Note from the router: rules file: the via stubs check failed (see rules_file.checks in the report).

The routed board is `routed/rp2040_4layer.kicad_pcb`.

## Notes on the result

All connections are routed and KiCad's DRC is clean. The checks of the rules file failed, and a person must look at
the USB pair:

- The pair is coupled on about one third of its length (`diff_pairs` in `result.json`). Each half of the pair is
  short (about 10 mm and 14 mm) and has a resistor in the middle, so the pads take a large part of the length.
- In the old files the tracks were 0.2 mm wide, which gives 102 ohm on this stack. The class `USB` is now 0.28 mm wide for about 90 ohm. The rules file asks for 90 ohm. The router kept the
  width of the net class `USB` and reported the difference.
- The reference check and the via stub check also failed. See `rules_file.checks` in the report of a run.

The files and the scripts are described in the [list of example boards](../README.md).
