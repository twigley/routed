# fpga_bga_6layer

**Warning:** This board is an example, not a proven design. We checked the circuit against the data sheets by reading, see the [sample circuit check](../../../docs/release/SAMPLE_CIRCUIT_CHECK.md). Nobody built or tested it. Check the circuit again before you use any part of it.

FPGA board. iCE40HX4K in a 121-ball BGA (0.8 mm pitch), SPI flash, oscillator, three regulators, 64 I/O on headers, five LVDS inputs.

- Copper layers: 6 (1.6 mm: F.Cu, In1 ground, In2 signal, In3 power, In4 ground, B.Cu. 0.1 mm prepreg below each outer layer)
- Rules file: `rules.yaml`, give it with `-c`
- Time budget: 20m

## What it shows

- The escape of a BGA with 0.8 mm pitch (0.127 mm tracks, 0.45 / 0.2 mm vias between the balls)
- Ground and power planes that the escape vias must not cut into pieces
- Five differential pairs with an impedance (100 ohm) and a length rule (2 mm)
- Decoupling capacitors on the bottom side under the BGA

## What to check in the routed board

- `all_routed`: All connections are routed and KiCad DRC has no error
- `escape`: Each used ball of U1 leaves the BGA. Outer rows leave on F.Cu, inner rows through a via to In2.Cu or B.Cu
- `planes_whole`: In1.Cu and In4.Cu have no track. The via holes under U1 do not make a slot longer than 3 mm
- `pairs`: Each LVDS pair runs coupled from J4 to its resistor (R20 to R24) and to U1, over a ground plane, with at most one layer change
- `pair_length`: The ten LVDS nets are equal in length within 2 mm
- `decoupling`: Each of C1 to C12 connects to a power ball and a ground ball of U1 through vias inside the BGA area

## Last result

**To measure again:** The board files changed on 2026-12-23 (a 2.5 V supply for bank 3, a PLL filter on each PLL ground ball, CLK12 on another bank). The result below is from the old files.

pcbroute at commit `b3aaf65`, on the CPU of a laptop with 8 threads, budget 20m:

- 209 connections, 40 open, 8 KiCad DRC errors, 1291 s.
- Message: NOT READY TO ORDER: 40 connection(s) are missing and KiCad found 8 design-rule error(s) from the routing. Open the board in KiCad and run Inspect > Design Rules Checker to see where. Open connections by reason: 39 not finished in the time limit, 1 a way is left.
- Note from the router: narrower than the net class width: +1V2 6.23 mm, +3V3 1.8 mm, /VCCPLL 0.51 mm.
- Note from the router: differential pair /LVDS0_P//LVDS0_N: the 0.15 mm gap holds on 79% of its length; 0.0 mm is closer.
- Note from the router: differential pair /LVDS1_P//LVDS1_N: the 0.15 mm gap holds on 73% of its length; 0.0 mm is closer.
- Note from the router: differential pair /LVDS2_P//LVDS2_N: the 0.15 mm gap holds on 61% of its length; 0.0 mm is closer.
- Note from the router: differential pair /LVDS3_P//LVDS3_N: the 0.15 mm gap holds on 83% of its length; 0.0 mm is closer.
- Note from the router: differential pair /LVDS_CLK_P//LVDS_CLK_N: the 0.15 mm gap holds on 60% of its length; 0.0 mm is closer.
- Note from the router: rules file: the diff pairs check failed (see rules_file.checks in the report).
- Note from the router: rules file: the length groups check failed (see rules_file.checks in the report).
- Note from the router: rules file: the reference check failed (see rules_file.checks in the report).
- Note from the router: rules file: the via stubs check failed (see rules_file.checks in the report).

## Known hard case: the BGA on a CPU

pcbroute at commit `7f08f70` does not finish this board in 20 minutes on a laptop CPU: see "Last result" above. 39 of
the 40 open connections have the reason "not finished in the time limit". The folder has no routed copy for that
reason. Try a longer budget or a GPU.

In the partial result, the five LVDS pairs are routed with the width for 100 ohm (0.119 mm). They are coupled on
53 % to 89 % of their length. The two tracks of a pair differ by up to 11.6 mm in length, and KiCad reports 8 skew
errors. So the pairs need work by hand even when the board is complete.

The files and the scripts are described in the [list of example boards](../README.md).
