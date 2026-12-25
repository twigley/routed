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

Copperway at commit `da2d1db`, on the CPU of a laptop with 4 threads, budget 5m:

- 47 connections, 0 open, 0 KiCad DRC errors, 20 s.
- Message: All connections routed, no design-rule errors from the routing.
- Note from the router: narrower than the net class width: /VREF 0.79 mm (down to 0.25 mm wide).

The routed board is `routed/adc_frontend.kicad_pcb`.

## Notes on the result

- The keep-away holds between SCK and the three analogue nets only: tracks, vias and pads. KiCad's DRC checks it with
  the rules in the output project (`routed/adc_frontend.kicad_dru`).
- Until 2026-12-23 the router counted the 1.0 mm against all nets. The pads of U2 are 1.27 mm apart, so SCK stayed
  open.

The files and the scripts are described in the [list of example boards](../README.md).
