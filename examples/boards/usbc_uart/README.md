# usbc_uart

**Warning:** This board is an example, not a proven design. We checked the circuit against the data sheets by reading, see the [sample circuit check](../../../docs/release/SAMPLE_CIRCUIT_CHECK.md). Nobody built or tested it. Check the circuit again before you use any part of it.

USB-C to 3.3 V UART adapter. CH340C, ESD protection on the data pair, polyfuse, 3.3 V regulator.

- Copper layers: 2 (1.6 mm FR4, 35 um copper)
- Rules file: `rules.yaml`, give it with `-c`
- Time budget: 5m

## What it shows

- A USB 2.0 differential pair that passes through the pads of an ESD part
- A USB-C connector with 0.5 mm pad pitch and two pads for each data line

## What to check in the routed board

- `all_routed`: All connections are routed and KiCad DRC has no error
- `pair_coupled`: USB_D+ and USB_D- run side by side with a 0.2 mm gap from U1 to U2, with equal length within 1 mm
- `pair_through_esd`: The pair enters U1 at pins 1 and 3 and leaves at pins 6 and 4. There is no stub to U1
- `pair_reference`: The ground pour on B.Cu is whole under the pair
- `power_width`: VBUS, +5V and +3V3 are 0.4 mm wide

## Last result

Copperway at commit `f466a19`, on the CPU of a laptop with 3 threads, budget 5m:

- 55 connections, 0 open, 0 KiCad DRC errors, 77 s.
- Message: RULES NOT MET: all connections are routed, but 1 of your own rules (rules file) are not met: pair /USB_D+ and /USB_D-: the two tracks run at the 0.2 mm gap on 31% of their length, at least 80% is needed. KiCad's design rule check does not look at these rules. It found no error from the routing.
- Note from the router: narrower than the net class width: +3V3 2.5 mm (down to 0.25 mm wide), +5V 2.04 mm (down to 0.25 mm wide), /USB_D+ 1.0 mm (down to 0.15 mm wide), /USB_D- 0.28 mm (down to 0.15 mm wide), VBUS 1.24 mm (down to 0.25 mm wide).
- Note from the router: differential pair /USB_D+//USB_D-: the 0.2 mm gap holds on 35% of its length; 0.0 mm is closer.
- Note from the router: rule not met: pair /USB_D+ and /USB_D-: the two tracks run at the 0.2 mm gap on 31% of their length, at least 80% is needed.

The routed board is `routed/usbc_uart.kicad_pcb`.

## Notes on the result

- The board misses one rule: the USB pair runs at its 0.2 mm gap on 31 % of its length, and 80 % is needed. The lengths agree
  (0.05 mm apart, 0.5 mm is allowed). The 80 % is a limit of the router, not of the CH340C data sheet. The rules file
  of this board gives only the gap.
- D+ and D- do not have to cross since 2026-12-23: D+ uses channel 1 of the ESD part U1 (pins 1 and 6), D- uses channel 2
  (pins 3 and 4). The channels are equal, see T1 in the [sample circuit check](../../../docs/release/SAMPLE_CIRCUIT_CHECK.md).
- The pair cannot be coupled at U1, because its pads are about 2 mm apart. D+ still changes the layer between U1 and U2,
  although the circuit does not need it: the track of +5V to pin 5 of U1 stands in its way. This is the choice of the
  router. A person would lead +5V away with a via.
- KiCad's ERC reports one error that we accept: U2 pin 4 (V3) and U3 pin 5 are both power outputs. At 3.3 V the
  data sheet of the CH340C connects V3 to VCC.

The files and the scripts are described in the [list of example boards](../README.md).
