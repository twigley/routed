# macropad_4x4

**Warning:** This board is an example, not a proven design. We checked the circuit against the data sheets by reading, see the [sample circuit check](../../../docs/release/SAMPLE_CIRCUIT_CHECK.md). Nobody built or tested it. Check the circuit again before you use any part of it.

Macro pad with 16 mechanical keys in a diode matrix, a rotary encoder, a display header and a Raspberry Pi Pico.

- Copper layers: 2 (1.6 mm FR4, 35 um copper)
- Rules file: none
- Time budget: 5m

## What it shows

- A repeated matrix, where rows and columns cross on two layers
- Parts on both sides (the diodes are on the bottom)
- Through-hole pads and large holes that block both layers
- A board outline with round corners

## What to check in the routed board

- `all_routed`: All connections are routed and KiCad DRC has no error
- `regular`: The four rows look alike and the four columns look alike. A row runs on one layer, a column on the other
- `short_links`: Each key connects to its diode with a track shorter than 15 mm
- `edge`: No copper is closer than 0.3 mm to the round corners

## Last result

**To measure again:** The board files were made again on 2026-12-23. The parts and their places did not change, only the note text. The result below is from the old files.

pcbroute at commit `78189e4`, on the CPU of a laptop with 8 threads, budget 5m:

- 65 connections, 0 open, 0 KiCad DRC errors, 193 s.
- Message: All connections routed, no design-rule errors from the routing.
- Note from the router: a keepout forbids pads; the router does not enforce that.

The routed board is `routed/macropad_4x4.kicad_pcb`.

The files and the scripts are described in the [list of example boards](../README.md).
