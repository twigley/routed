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

pcbroute at commit `da2d1db`, on the CPU of a laptop with 4 threads, budget 15m:

- 133 connections, 0 open, 0 KiCad DRC errors, 90 s.
- Message: RULES NOT MET: all connections are routed, but 6 of your own rules (rules file) are not met: /USB_CON_D+: 2.23 mm of 14.44 mm is up to 101.9 ohm, the rule asks for 90 ohm; /USB_CON_D-: 2.19 mm of 14.47 mm is up to 101.9 ohm, the rule asks for 90 ohm; /USB_D+: 0.64 mm of 9.63 mm is up to 101.9 ohm, the rule asks for 90 ohm; /USB_D-: 1.69 mm of 9.6 mm is up to 101.9 ohm, the rule asks for 90 ohm; pair /USB_CON_D+ and /USB_CON_D-: the two tracks run at the 0.15 mm gap on 33% of their length, at least 80% is needed; pair /USB_D+ and /USB_D-: the two tracks run at the 0.15 mm gap on 27% of their length, at least 80% is needed. KiCad's design rule check does not look at these rules. It found no error from the routing.
- Note from the router: narrower than the net class width: +1V1 4.76 mm (down to 0.2 mm wide), +3V3 2.08 mm (down to 0.2 mm wide), /USB_CON_D+ 2.23 mm (down to 0.2 mm wide), /USB_CON_D- 2.19 mm (down to 0.2 mm wide), /USB_D+ 0.64 mm (down to 0.2 mm wide), /USB_D- 1.69 mm (down to 0.2 mm wide).
- Note from the router: differential pair /USB_CON_D+//USB_CON_D-: the 0.15 mm gap holds on 41% of its length; 0.0 mm is closer.
- Note from the router: differential pair /USB_D+//USB_D-: the 0.15 mm gap holds on 49% of its length; 0.0 mm is closer.
- Note from the router: rule not met: /USB_CON_D+: 2.23 mm of 14.44 mm is up to 101.9 ohm, the rule asks for 90 ohm.
- Note from the router: rule not met: /USB_CON_D-: 2.19 mm of 14.47 mm is up to 101.9 ohm, the rule asks for 90 ohm.
- Note from the router: rule not met: /USB_D+: 0.64 mm of 9.63 mm is up to 101.9 ohm, the rule asks for 90 ohm.
- Note from the router: rule not met: /USB_D-: 1.69 mm of 9.6 mm is up to 101.9 ohm, the rule asks for 90 ohm.
- Note from the router: rule not met: pair /USB_CON_D+ and /USB_CON_D-: the two tracks run at the 0.15 mm gap on 33% of their length, at least 80% is needed.
- Note from the router: rule not met: pair /USB_D+ and /USB_D-: the two tracks run at the 0.15 mm gap on 27% of their length, at least 80% is needed.
- Note from the router: advice: the reference check failed (see rules_file.checks in the report).
- Note from the router: advice: the via stubs check failed (see rules_file.checks in the report).

The routed board is `routed/rp2040_4layer.kicad_pcb`.

## Notes on the result

All connections are routed and KiCad's DRC finds no error. pcbroute still ends with `RULES NOT MET` and exit code 2,
because the USB pair misses the rules file. A person must look at the pair:

- The pair is coupled on 27 % (U1 side) and 33 % (J1 side) of its length. Each half of the pair is short (about 10 mm and 14 mm) and has a
  resistor in the middle, so the pads take a large part of the length.
- Most of the pair has the width for 90 ohm. Short pieces beside the pads (0.6 to 2.2 mm on each net) are 0.2 mm wide,
  which gives 102 ohm on this stack. The pads of U1 are 0.2 mm wide on a 0.4 mm pitch, so a wider track does not fit
  there. The router already used the width for 90 ohm before we set the class `USB` to 0.28 mm: the new class width
  changes the number in the net class, not the result.
- The cause is the board and the router, not the rule: the series resistors R1 and R2 split each pair into two short
  parts, and the 80 % coupling limit is a limit of the router. We did not change the board or the rules file.
- As advice, the report also names vias on the pair, and places where no ground plane is below the pair.

The files and the scripts are described in the [list of example boards](../README.md).
