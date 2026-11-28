# M9 — Schematic in: function-aware placement (2026-11-27)

`pcbroute place schematic.kicad_sch` (or `pcbroute auto schematic.kicad_sch`, which then routes) builds a placed
KiCad 10 board from a schematic with no hand layout:

1. **Netlist** from KiCad's own `kicad-cli sch export netlist` (parts, footprints, fields, per-pin nets + pin types).
2. **Footprints** through the project + global fp-lib-table (KiCad 10 nested tables, `${VAR}` / `$(VAR)`).
3. **Roles** (`place/function.py`, rules): decoupling caps -> the least-served IC power pin on their rail,
   pull-ups / series parts -> their IC pin, crystals (+ load caps) -> the MCU pins, connectors -> board edge,
   mounting holes -> corners; big ground / power nets barely pull (pours / planes). Optional Claude pass
   (`place/agent.py`, skill `pcbroute-place`, Haiku, ~$0.005): functional blocks, edge corrections, keep-apart
   pairs. `--rules-only` skips it.
4. **Placement** (`place/placer.py`): smooth wirelength (LSE) + pairwise courtyard overlap + outline / edge /
   corner / keep-apart terms, Adam (CPU torch); rotations (connector mating face toward its edge, others by
   wirelength); short re-solve; greedy spiral legalisation. Auto-sized outline grows until everything fits, or
   `--frame board.kicad_pcb` gives the outline and pinned parts. `--both-sides` lets SMD parts go underneath.
5. **Board** (`place/board.py`): footprints from the libraries, pads on the schematic nets, symbol links
   (path / sheetname / sheetfile + fields) so Update PCB keeps working; a ground pour (B.Cu on 2 layers, In1 on
   4+). KiCad 10 fills the pour, re-saves the board and reports placement issues + schematic parity.

## Validation of the writer

Each demo rebuilt from its schematic at the hand layout's positions, then KiCad 10 DRC with schematic parity:
ecc83 and stickhub (57 bottom-side parts) clean; pic_programmer clean except a solder-jumper clearance that comes
from KiCad's current library version of that footprint. The rotation / flip convention, checked against the hand
layouts' wirelength: correct convention 477 mm on stickhub, the wrong ones 710-750 mm.

## Placement vs the hand layout, same router (6 min, no agent, own netclasses)

| board | hand layout | pcbroute placement |
|---|---|---|
| ecc83 (15 parts, THT) | 52 x 46 mm, wl est. 243, routed clean | 63 x 47 mm, 270, routed clean |
| pic_programmer (63) | 160 x 99 mm, 1489, 3 unrouted | 145 x 109 mm, 1775, 2 unrouted |
| stickhub (94, two-sided, 45 deg parts) | 16.5 x 40 mm, 477, 26 unrouted | two-sided 38 x 28 mm, 638, 20 unrouted; top only 49 x 37 mm, 2 unrouted |

KiCad 10 after refill: the only errors on the placed boards are silkscreen (reference text over other text / pads;
reference labels are not moved yet) and the solder-jumper library clearance above.

## Update 2026-11-27: the gaps

- **Tightening** (`Problem.refine`): after legalisation each free part moves toward its optimal spot (weighted
  median of what it connects to) when a legal spot there lowers its cost; same-size parts swap. Wirelength:
  ecc83 270 -> 259, pic_programmer 1913 -> 1351, stickhub two-sided 542 -> 471 (hand 477).
- **Restarts**: 4 seeds, shortest weighted wirelength kept (single runs vary ~20 %).
- **Routability loop** (`auto` on a schematic, auto outline): place at 65 % part coverage and route; if
  incomplete, re-place at 55 %, then 45 %; best = fully routed, fewest unrouted, fewest DRVs, smallest board.
- **Reference labels**: horizontal, beside their part, clear of courtyards / other labels / edge (library size,
  then 0.8 mm, else hidden); silkscreen values hidden (values belong on Fab); library silk text outside the
  courtyard (diode "K" marks) counted in the keep-clear box. KiCad placement checks: clean on all demos.
- **Frames**: any outline (lines / arcs / rects / polygons / circles chained into loops, cut-outs kept clear),
  older KiCad formats upgraded on a copy (`kicad-cli pcb upgrade`), ground pour added if the frame has none.
  Legalisation retries with parts that found no room placed first (a big socket boxed in by edge parts).
- Ground pour: thermal reliefs on THT pads only; SMD pads solid (routing starved some thermals on two-sided boards).
- 3D models of bottom parts: left as in the library, which is what KiCad does (the library comparison passes).

## Schematic -> routed board (`pcbroute auto <sch> -c none --budget 15m`, laptop, Claude on)

| board | hand layout (same router) | pcbroute, schematic only |
|---|---|---|
| ecc83 | 52 x 46 mm, routed clean | **55 x 41 mm, routed clean** (65 % attempt), KiCad 10: 0 errors, 0 unconnected |
| pic_programmer | 160 x 99 mm, 3 unrouted | **128 x 96 mm (22 % smaller), 1 unrouted**; the one error is the library solder-jumper gap |
| stickhub, two-sided | 16.5 x 40 mm, 26 unrouted | 36 x 28 mm, 34 unrouted (each of 3 attempts had 5 min) |

Two-sided 2-layer at stickhub's density is the open case: tighter placements leave 75+ unrouted, so more
board area or more routing time per attempt is needed there.

## Update 2026-11-28: a real design with a frame, congestion

**OpenESC dual_smd from its schematic** (129 parts, 6 layers, 31 x 21 mm, both sides). Frame = the finished
board's outline, power pours, bus keep-outs and power vias, with 30 parts pinned (6 FETs, 2 shunts, all wiring
pads); the placer places the other 99 (drivers, MCUs, amps, regulators, passives) on both sides. Same router,
30 min, bus via rule:

| | connections | unrouted | routed |
|---|---|---|---|
| hand placement (tracks stripped) | 227 | 55 | 76 % |
| placed from the schematic, first try | 257 | 154 (+ 47 DRVs) | 40 % |
| + frame copper as placement obstacles | 266 | 101 | 62 % |
| + frame nets renamed to the schematic's | 242 | 76 (KiCad 10: 0 errors) | 69 % |

Fixes this needed, all general:
- **Frame obstacles**: frame vias (both sides), outer-layer tracks and non-ground pours, and keep-outs that
  forbid footprints block placement on their side (the ground pour refills around parts and does not).
- **Frame net names follow the schematic**, mapped through the pinned parts' pads, like KiCad's Update PCB
  (the board was script-built: `M1_LS` / `M2_C` there, `Net-(U103-IN+)` / `/M2_C` in KiCad's netlist).
- Parts marked "not on board" in the schematic are left out by KiCad's netlist (the 4 off-board bulk caps).

Placement wirelength estimate 946 mm vs the hand placement's 1033 mm; routing is still behind the hand
placement (69 % vs 76 %): the designer put each driver under its FET row with matched escape space.

**Congestion-aware placement** (`Problem.inflate`): a RUDY estimate (each net's wire spread over its pin bbox
vs routing layers / track pitch) inflates parts in over-subscribed areas before legalising. It is a no-op on
boards that are not congested (ecc83, pic_programmer). stickhub two-sided, single 5-min runs: 65 % coverage
75 -> 54 unrouted, 55 % 77 -> 58, 45 % 34 -> 89, so not yet conclusive (run-to-run variance; benchmarking parked).

