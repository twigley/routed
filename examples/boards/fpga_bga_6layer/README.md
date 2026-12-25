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

Copperway at commit `190a8f7`, on the CPU of a laptop with 4 threads, budget 20m:

- 221 connections, 20 open, 6 KiCad DRC errors, 1295 s.
- Message: NOT READY TO ORDER: 20 connection(s) are missing and KiCad found 6 design-rule error(s) from the routing. Open the board in KiCad and run Inspect > Design Rules Checker to see where. Open connections by reason: 20 not finished in the time limit. Also 7 of your own rules (rules file) are not met: pair /LVDS0_N and /LVDS0_P: the two tracks run at the 0.15 mm gap on 71% of their length, at least 80% is needed; pair /LVDS1_N and /LVDS1_P: the two tracks run at the 0.15 mm gap on 72% of their length, at least 80% is needed; pair /LVDS2_N and /LVDS2_P: the two tracks run at the 0.15 mm gap on 59% of their length, at least 80% is needed; pair /LVDS2_N and /LVDS2_P: the lengths differ by 5.34 mm, at most 0.5 mm is allowed; pair /LVDS3_N and /LVDS3_P: the two tracks run at the 0.15 mm gap on 70% of their length, at least 80% is needed; pair /LVDS_CLK_N and /LVDS_CLK_P: the two tracks run at the 0.15 mm gap on 65% of their length, at least 80% is needed; length group LVDS: the lengths differ by 12.34 mm, at most 2 mm is allowed.
- Note from the router: narrower than the net class width: +1V2 11.31 mm (down to 0.1194 mm wide), +2V5 1.84 mm (down to 0.1194 mm wide), +3V3 11.7 mm (down to 0.1194 mm wide), /VCCPLL0 2.45 mm (down to 0.1194 mm wide), /VCCPLL1 1.41 mm (down to 0.1194 mm wide).
- Note from the router: differential pair /LVDS0_P//LVDS0_N: the 0.15 mm gap holds on 77% of its length; 0.0 mm is closer.
- Note from the router: differential pair /LVDS1_P//LVDS1_N: the 0.15 mm gap holds on 73% of its length; 0.0 mm is closer.
- Note from the router: differential pair /LVDS2_P//LVDS2_N: the 0.15 mm gap holds on 81% of its length; 0.0 mm is closer.
- Note from the router: differential pair /LVDS3_P//LVDS3_N: the 0.15 mm gap holds on 66% of its length; 0.0 mm is closer.
- Note from the router: differential pair /LVDS_CLK_P//LVDS_CLK_N: the 0.15 mm gap holds on 63% of its length; 0.0 mm is closer.
- Note from the router: rule not met: pair /LVDS0_N and /LVDS0_P: the two tracks run at the 0.15 mm gap on 71% of their length, at least 80% is needed.
- Note from the router: rule not met: pair /LVDS1_N and /LVDS1_P: the two tracks run at the 0.15 mm gap on 72% of their length, at least 80% is needed.
- Note from the router: rule not met: pair /LVDS2_N and /LVDS2_P: the two tracks run at the 0.15 mm gap on 59% of their length, at least 80% is needed.
- Note from the router: rule not met: pair /LVDS2_N and /LVDS2_P: the lengths differ by 5.34 mm, at most 0.5 mm is allowed.
- Note from the router: rule not met: pair /LVDS3_N and /LVDS3_P: the two tracks run at the 0.15 mm gap on 70% of their length, at least 80% is needed.
- Note from the router: rule not met: pair /LVDS_CLK_N and /LVDS_CLK_P: the two tracks run at the 0.15 mm gap on 65% of their length, at least 80% is needed.
- Note from the router: rule not met: length group LVDS: the lengths differ by 12.34 mm, at most 2 mm is allowed.
- Note from the router: advice: the reference check failed (see rules_file.checks in the report).
- Note from the router: advice: the via stubs check failed (see rules_file.checks in the report).

## Known hard case: the BGA on a CPU

Copperway does not finish this board in 20 minutes on a laptop CPU. The folder has no routed copy for that reason. Try a
longer budget or a GPU. The number of open connections depends on what else the laptop does: the runs of 2026-12-23 ended with 9, 23 and 20 (the last on the corrected board, with four threads), and the run of 2026-12-22 with 40.

On the corrected board (2.5 V for bank 3, a filter on each PLL supply, CLK12 on another bank) the router ends as follows:
221 connections, 20 open (all 20 with the reason "not finished in the time limit"), 6 KiCad skew errors, 1295 s. The
board before the change had 209 connections, 23 open (3 congestion, 4 ripped, 16 time) and 7 skew errors. The new
connections are the second PLL filter, the 2.5 V supply and its capacitor. No new kind of fault appeared.

The five LVDS pairs in this partial result:

- **The two halves of four pairs have the same length** within 0.5 mm. The pair LVDS2 does not: its halves differ by
  5.34 mm in the run on the corrected board (the earlier run of the old board had no pair above 0.5 mm). On 2026-12-22 they
  differed by up to 11.6 mm: the length tuning came after the time limit and was skipped. We think that the time limit
  is the cause here too; we did not test it with a longer budget.
- **The group of ten nets is not equal in length:** 12.34 mm on the corrected board (6.69 mm on the old board). The check of the rules file and KiCad count the length of each via too
  (1.6 mm here). The router's length tuning counts tracks only, and the nets have different numbers of vias. This is a
  known gap.
- **The pairs are coupled on 59 % to 72 % of their length** (12 % to 59 % on the old board). The router routes them first and side by side. When other
  connections find no way, it takes such a pair apart to connect more nets. The pairs need work by hand even when the board
  is complete.

The files and the scripts are described in the [list of example boards](../README.md).
