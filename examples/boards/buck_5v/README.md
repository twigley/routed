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

**To measure again:** The board files were made again on 2026-12-23. The parts and their places did not change, only the note text. The result below is from the old files.

pcbroute at commit `78189e4`, on the CPU of a laptop with 8 threads, budget 5m:

- 29 connections, 0 open, 0 KiCad DRC errors, 41 s.
- Message: All connections routed, no design-rule errors from the routing.
- Note from the router: narrower than the net class width: /SW 0.95 mm, /VIN 0.45 mm.

The routed board is `routed/buck_5v.kicad_pcb`.

## Known hard case: the keep-away

`rules_with_keepaway.yaml` adds `keepaway: [{a: /FB, b: /SW, min_mm: 1.0}]`. With it, pcbroute at commit `7f08f70`
leaves two connections open: EN from R3 to U1 pin 2, and FB at U1 pin 1 (reason: "no way past the fixed obstacles").
The router gives FB a clearance of 1.0 mm against all nets, not only against SW. The pads of U1 are 0.95 mm apart, so
no track can leave pin 1 or pin 2. The result of that run is in `known_hard/result_with_keepaway.json`.
`rules.yaml` has no keep-away, so that the board routes. Check by eye that FB stays away from SW and L1.

The files and the scripts are described in the [list of example boards](../README.md).
