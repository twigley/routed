# buck_5v

**Warning:** This board is an example, not a proven design. We checked the circuit against the data sheets by reading, see the [sample circuit check](../../../docs/release/SAMPLE_CIRCUIT_CHECK.md). Nobody built or tested it. Check the circuit again before you use any part of it.

Step-down converter, 7 V to 30 V in, 5 V and 2 A out. AP63200, input fuse and a TVS diode for small transients only.

- Copper layers: 2 (1.6 mm FR4, 35 um copper)
- Rules file: `rules.yaml`, give it with `-c`
- Time budget: 5m

## What it shows

- Wide tracks from a current in the rules file
- A hot loop that must stay short and on one layer
- Ground pours on both layers
- A keep-away between the feedback node and the switch node

## What to check in the routed board

- `all_routed`: All connections are routed and KiCad DRC has no error
- `hot_loop`: C3, C1 and U1 pins 3 (IN) and 4 (GND) connect on F.Cu without a via. The loop is shorter than 15 mm
- `power_width`: VIN_RAW, VIN, SW and +5V are 1.0 mm wide or wider, except necks at the pads of U1
- `sw_small`: SW goes from U1 pin 5 to L1 pad 1 and C4 only, on F.Cu, with no via
- `fb_away`: FB stays 1 mm away from SW and does not run under L1
- `pour_whole`: The ground pour on B.Cu is not cut under U1 and L1

## Last result

Copperway at commit `da2d1db`, on the CPU of a laptop with 4 threads, budget 5m:

- 29 connections, 0 open, 0 KiCad DRC errors, 19 s.
- Message: All connections routed, no design-rule errors from the routing.
- Note from the router: narrower than the net class width: /SW 0.95 mm (down to 0.586 mm wide), /VIN 0.45 mm (down to 0.586 mm wide).

The routed board is `routed/buck_5v.kicad_pcb`.

## Notes on the result

- The keep-away holds between FB and SW only, so FB and EN can leave the pins of U1 (0.95 mm apart). Until 2026-12-23
  the router counted the 1.0 mm against all nets, and both stayed open.
- Check by eye that FB also stays away from the inductor L1. The keep-away knows nets, not parts.

The files and the scripts are described in the [list of example boards](../README.md).
