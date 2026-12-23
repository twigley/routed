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

**To measure again:** The board files changed on 2026-12-23 (two ferrite beads, new nets GND2C and VISOOUT, a notch in the GND2 pour). The result below is from the old files.

pcbroute at commit `78189e4`, on the CPU of a laptop with 8 threads, budget 5m:

- 50 connections, 41 open, 0 KiCad DRC errors, 697 s.
- Message: NOT READY TO ORDER: 41 connection(s) are missing. Open the board in KiCad and run Inspect > Design Rules Checker to see where. Open connections by reason: 28 no way past the fixed obstacles, 13 not finished in the time limit.
- Note from the router: rule 'isolation creepage': constraint type creepage is not used by the router; ignored.

## Known hard case: the isolation rule

The project has two custom rules in `rs485_isolated.kicad_dru`: 6 mm clearance and 6 mm creepage between the net
classes `Bus` and `Logic`. KiCad's DRC accepts the unrouted board with these rules.

pcbroute at commit `7f08f70` does not finish the board with them: see "Last result" above. It prints
`rule 'isolation gap' clearance approximated (scope: nets)` and `rule 'isolation creepage' creepage ignored`. The
router gives each net of the class `Bus` a clearance of 6.0 mm against all other nets (`rule_audit` in the report), also
against the other nets of the bus side. The parts of the bus side are closer than 6 mm, so most connections have no way.

`result_no_dru.json` and `routed_no_dru/` are from a run without the `.kicad_dru` file. In that run the rule area
(no copper from x = 27 mm to x = 33 mm) and the slot are the only things that keep the two sides apart.

## What the isolation gap means

The rules ask for 6 mm between the classes `Bus` and `Logic`. The pads of U1 are 7.25 mm apart. The data sheet of the
ADM2587E gives 7.7 mm of clearance and 7.6 mm of creepage for the package, with a rating of 2500 V rms. This board
does not reach the package rating, and it states no working voltage. Do not use it as an isolation design before you
check the distances for your voltage. The data sheet asks for ferrite beads of about 2 kohm at 100 MHz (FB1, FB2). We
named no part for them, because we did not confirm one.

The files and the scripts are described in the [list of example boards](../README.md).
