# rs485_isolated

**Warning:** This board is an example, not a proven design. Nobody built or tested it. Check the circuit against the data sheets before you use any part of it.

Isolated RS-485 interface, half duplex. ADM2587E with its own isolated supply, surge diodes, termination.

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

pcbroute at commit `c6feec1`, on the CPU of a laptop with 8 threads, budget 5m:

- 50 connections, 0 open, 0 KiCad DRC errors, 88 s.
- Message: All connections routed, no design-rule errors from the routing.
- Note from the router: rule 'isolation creepage': constraint type creepage is not used by the router; ignored.
- Note from the router: narrower than the net class width: /DE 0.56 mm (down to 0.25 mm wide), /RS485_A 0.3 mm (down to 0.25 mm wide), /~{RE} 0.27 mm (down to 0.25 mm wide), GND 0.61 mm (down to 0.25 mm wide).

The routed board is `routed/rs485_isolated.kicad_pcb`.

## Notes on the result

- The project has two custom rules in `rs485_isolated.kicad_dru`: 6 mm clearance and 6 mm creepage between the net
  classes `Bus` and `Logic`. pcbroute keeps the clearance between these two groups only, so the parts of one side can
  be close together. It does not use the creepage rule and says so. KiCad's DRC checks both rules on the routed board.
- We checked that the rule is active in that check: with 6.6 mm in the rule file, KiCad reports errors on the
  same tracks.
- Until 2026-12-23 the router counted the 6 mm against all nets, and 41 of 50 connections stayed open.

The files and the scripts are described in the [list of example boards](../README.md).
