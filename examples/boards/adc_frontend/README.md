# adc_frontend

**Warning:** This board is an example, not a proven design. We checked the circuit against the data sheets by reading, see the [sample circuit check](../../../docs/release/SAMPLE_CIRCUIT_CHECK.md). Nobody built or tested it. Check the circuit again before you use any part of it.

Two analogue inputs with filter and buffer, a 12-bit SPI converter (MCP3204), a 2.5 V reference, a filtered analogue supply.

- Copper layers: 2 (1.6 mm FR4, 35 um copper)
- Rules file: `rules.yaml`, give it with `-c`
- Time budget: 5m

## What it shows

- Analogue and digital signals on one board with one ground pour
- A keep-away between the SPI clock and the analogue nets (rules file)
- A net class with a larger clearance
- A board outline that is not a rectangle (one cut corner)

## What to check in the routed board

- `all_routed`: All connections are routed and KiCad DRC has no error
- `keepaway`: SCK stays 1 mm away from ADC_A, ADC_B and VREF
- `sides`: The SPI tracks stay on the right of U2 (x > 35 mm). No SPI track runs under U1 or between U1 and U2
- `pour_whole`: The ground pour on B.Cu is whole under U1, U2 and the analogue tracks
- `outline`: No copper is closer than 0.3 mm to the cut corner

## Last result

**To measure again:** The board files were made again on 2026-12-23. The parts and their places did not change, only the note text and the value text of the mounting holes. The result below is from the old files.

pcbroute at commit `78189e4`, on the CPU of a laptop with 8 threads, budget 5m:

- 47 connections, 1 open, 0 KiCad DRC errors, 181 s.
- Message: NOT READY TO ORDER: 1 connection(s) are missing. Open the board in KiCad and run Inspect > Design Rules Checker to see where. Open connections by reason: 1 no way past the fixed obstacles.
- Note from the router: narrower than the net class width: +3.3VA 0.88 mm.

## Known hard case: the keep-away

With `rules.yaml`, pcbroute at commit `7f08f70` leaves SCK open between U2 pin 11 and J1 pin 3 (reason: "no way past
the fixed obstacles"). The keep-away gives SCK a clearance of 1.0 mm against all nets, not only against the three
analogue nets. The pads of U2 are 1.27 mm apart, so no track can leave pin 11.

`result_no_rules.json` and `routed_no_rules/` are from a run without the rules file.

The files and the scripts are described in the [list of example boards](../README.md).
