# rs485_isolated

**Warning:** This board is an example, not a proven design. We checked the circuit against the data sheets by reading, see the [sample circuit check](../../../docs/release/SAMPLE_CIRCUIT_CHECK.md). Nobody built or tested it. Check the circuit again before you use any part of it.

Isolated RS-485 interface, half duplex. ADM2587E with its own isolated supply, two ferrite beads as the data sheet asks, surge diodes, termination.

- Copper layers: 2 (1.6 mm FR4, 35 um copper)
- Rules file: none
- Time budget: 5m

## What it shows

- An isolation gap of 6 mm between two groups of nets (custom rules in the .kicad_dru file)
- A slot in the board under the isolator
- A rule area without copper, and one ground pour on each side of it

## What to check in the routed board

- `all_routed`: All connections are routed and KiCad DRC has no error
- `gap_empty`: No track, via or pour is between x = 27 mm and x = 33 mm (board coordinates), on both layers
- `clearance_6mm`: KiCad DRC reports no error for the rules 'isolation gap' and 'isolation creepage'
- `no_cross`: No net of the class Bus has copper on the left of the slot. No net of the class Logic has copper on the right

## Last result

Copperway at commit `da2d1db`, on the CPU of a laptop with 4 threads, budget 5m:

- 52 connections, 0 open, 0 KiCad DRC errors, 65 s.
- Message: All connections routed, no design-rule errors from the routing.
- Note from the router: rule 'isolation creepage': constraint type creepage is not used by the router; ignored.
- Note from the router: narrower than the net class width: GND2 0.55 mm (down to 0.25 mm wide).

The routed board is `routed/rs485_isolated.kicad_pcb`.

## Notes on the result

- The project has two custom rules in `rs485_isolated.kicad_dru`: 6 mm clearance and 6 mm creepage between the net
  classes `Bus` and `Logic`. Copperway keeps the clearance between these two groups only, so the parts of one side can
  be close together. It does not use the creepage rule and says so. KiCad's DRC checks both rules on the routed board.
- We checked that the rule is active in that check: with 6.6 mm in the rule file, KiCad reports errors on the
  same tracks.
- Until 2026-12-23 the router counted the 6 mm against all nets, and 41 of 50 connections stayed open.

## What the isolation gap means

The rules ask for 6 mm between the classes `Bus` and `Logic`. The pads of U1 are 7.25 mm apart. The data sheet of the
ADM2587E gives 7.7 mm of clearance and 7.6 mm of creepage for the package, with a rating of 2500 V rms. This board
does not reach the package rating, and it states no working voltage. Do not use it as an isolation design before you
check the distances for your voltage. The data sheet asks for ferrite beads of about 2 kohm at 100 MHz (FB1, FB2). We
named no part for them, because we did not confirm one.

The files and the scripts are described in the [list of example boards](../README.md).
