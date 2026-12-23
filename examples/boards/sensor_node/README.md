# sensor_node

**Warning:** This board is an example, not a proven design. We checked the circuit against the data sheets by reading, see the [sample circuit check](../../../docs/release/SAMPLE_CIRCUIT_CHECK.md). Nobody built or tested it. Check the circuit again before you use any part of it.

Battery sensor node. ATtiny1614, BME280 climate sensor on I2C, 3.3 V regulator, two headers.

- Copper layers: 2 (1.6 mm FR4, 35 um copper)
- Rules file: none
- Time budget: 3m

## What it shows

- A small board that routes completely in about one minute
- A wider net class for the supply nets
- A ground pour on the bottom layer

## What to check in the routed board

- `all_routed`: All connections are routed and KiCad DRC has no error
- `power_width`: VIN, VIN_P and +3V3 are 0.4 mm wide, except short necks at fine pads
- `pour_whole`: The ground pour on B.Cu is one piece. Long tracks on B.Cu do not cut it into islands
- `decoupling`: C3 connects to U1 pins 1 and 14 with short tracks. C4 and C5 are close to U3

## Last result

**To measure again:** The board files were made again on 2026-12-23. The parts and their places did not change, only the note text and the value text of the mounting holes. The result below is from the old files.

pcbroute at commit `7f08f70`, on the CPU of a laptop with 8 threads, budget 3m:

- 50 connections, 0 open, 0 KiCad DRC errors, 51 s.
- Message: All connections routed, no design-rule errors from the routing.
- Note from the router: narrower than the net class width: +3V3 3.43 mm.

The routed board is `routed/sensor_node.kicad_pcb`.

The files and the scripts are described in the [list of example boards](../README.md).
