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

## Not done yet
- Reference text placement (silk overlaps), detailed placement (swaps / shifts after legalisation), a
  routability loop (spread or grow when routing fails), non-rectangular outlines (bounding box used),
  3D models of bottom parts are not flipped.
