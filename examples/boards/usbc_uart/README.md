# usbc_uart

**Warning:** This board is an example, not a proven design. Nobody built or tested it. Check the circuit against the data sheets before you use any part of it.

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

pcbroute at commit `c6feec1`, on the CPU of a laptop with 8 threads, budget 5m:

- 55 connections, 0 open, 0 KiCad DRC errors, 55 s.
- Message: RULES NOT MET: all connections are routed, but 2 of your own rules (rules file) are not met: pair /USB_D+ and /USB_D-: the two tracks run at the 0.2 mm gap on 24% of their length, at least 80% is needed; pair /USB_D+ and /USB_D-: the lengths differ by 0.59 mm, at most 0.5 mm is allowed. KiCad's design rule check does not look at these rules. It found no error from the routing.
- Note from the router: narrower than the net class width: +3V3 3.07 mm (down to 0.25 mm wide), +5V 1.18 mm (down to 0.25 mm wide), /USB_D+ 0.45 mm (down to 0.15 mm wide), /USB_D- 2.13 mm (down to 0.15 mm wide), VBUS 1.27 mm (down to 0.25 mm wide).
- Note from the router: differential pair /USB_D+//USB_D-: the 0.2 mm gap holds on 37% of its length; 0.0 mm is closer.
- Note from the router: rule not met: pair /USB_D+ and /USB_D-: the two tracks run at the 0.2 mm gap on 24% of their length, at least 80% is needed.
- Note from the router: rule not met: pair /USB_D+ and /USB_D-: the lengths differ by 0.59 mm, at most 0.5 mm is allowed.

The routed board is `routed/usbc_uart.kicad_pcb`.

## Notes on the result

- The router reports that the 0.2 mm gap of the USB pair holds on 37 % of its length. The pair has five pads on each
  net (two at J1, two at U1, one at U2), and the pads of J1 for D+ and D- are interleaved. Look at the pair between
  J1 and U1.
- KiCad's ERC reports one error that we accept: U2 pin 4 (V3) and U3 pin 5 are both power outputs. At 3.3 V the
  data sheet of the CH340C connects V3 to VCC.

The files and the scripts are described in the [list of example boards](../README.md).
