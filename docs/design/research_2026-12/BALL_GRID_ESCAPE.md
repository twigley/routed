# Escape from ball grid arrays and fine-pitch parts

Status: design note (reference), 2026-12-24. For developers. This is a study of our code, our stored results and outside sources. We ran no
router for it. The [summary](README.md) has the corrections, the order of work and what we checked ourselves.

Line numbers are those of commit `558d84f`. The pass limits of the tests are proposals: fix them before the first run.

## Main points
- Signal balls get **no fan-out step** today.
- All 14 stable open connections on `cynthion` are proved `no_way` against fixed obstacles. Eight are sense pads inside shunt pads, not balls. **Escape work can win at most 6 there.**
- Those 6 depend on where the grid lies, not only on the rules. Our fixed 10 µm safety margin is the likely cause.
- A separate escape stage was already tested and rejected (`docs/design/trials/escape`). I do not propose one.

## 1. Diagnosis

**How it works now**
- `_fanout` (route.py:418) serves plane nets only: pad to a via inside the plane.
- Exact stubs (escape.py) serve elongated pins only. Line 72 excludes balls.
- Signal balls go straight into the main search. Layers and via places come from its costs.
- Fixed or held first: kept copper, exact stubs, then differential pairs (route.py:1575). A pair is released if another connection finds no way.
- Failed connections get a larger window twice, then a via nearer to pads (1609). A via in a pad comes only in legalisation (1651). Legalisation starts with the pads that have the fewest cells (1642).

**Measured: reasons for open connections, new grid** (`grid_cells/rows_3.jsonl`)

| Board | `no_way`, old → new grid | Congestion + ripped, new |
|---|---|---|
| `cynthion` | 14 → 14 | 0 to 1 |
| `ottercast-audio-v2` | 17 → 17 (15 at balls, 2 at a microphone ring) | 18 to 21 |
| `zynq-som-pinguz` | 3 → **9** | 51 to 55 |
| `olimex-gatemate-a1-evb` | 4 → **10** (old: the one run fully analysed) | the rest is `time` |
| `ebaz4205` | 38 → **42** | 92 to 98 |

- The adopted grid closed about 16 more connections on the last three boards. The trial note does not mention this. I do not know at which pads.
- On `cynthion`, `no_way` was 14 with cells of 0.032 and 0.03992 mm, 10 with 0.04447 mm, and 8 with the grid aligned to the balls. Class via and track width did not change. The 8 left match the 8 sense pads (`krt/RESULTS.md`).

**Cause (my calculation)**
- `margin()` (grid.py:198-201) adds 10 µm plus a term for diagonal steps, on each side.
- `cynthion` has 0.127 mm clearance and a 0.1 mm track. I assume 0.40 mm ball pads, which fits the measured 192 of 480 open gaps.
- The rules then leave 46 µm between two balls. After the margin, 21 µm remain for a 40 µm cell, so a gap is open or closed by luck.
- The same margin closes every via place between four balls: 10 µm free by the rules, -2 µm after the margin.
- KiCad tolerates 0.5 µm (escape.py:24), and we write coordinates to 0.1 µm. The 10 µm dates from the first router version. I found no trial of it.
- Between two 0.4572 mm vias at 0.8 mm, an inner track is 11 µm short by the rules. With 0.41 mm vias it has 36 µm. This may be part of why smaller vias helped.

**`zynq-som-pinguz` is mainly congestion**. The [dense board study](DENSE_BOARDS.md) covers it.

## 2. What others do
- **Capacity by max-flow.** [Wang, Shi, Cheng, ICCAD 2006](https://www.cecs.uci.edu/~papers/iccad06/papers/10C_3.pdf) (opened): tracks between adjacent balls = floor((p − d − s)/(w + s)), diagonal = floor((√2·p − d − s)/(w + s)). Max-flow gives an upper bound for one layer. It assumes blind vias; ours go through all layers.
- **Diagonal capacity.** [Yan and Wong, DAC 2009](https://www.doi.org/10.1145/1629911.1630001) (abstract only): earlier flow models get it wrong.
- **Hand estimate.** [AMD UG1099](https://docs.amd.com/r/en-US/ug1099-bga-device-design-rules/Layer-Count-Estimation-and-Optimization) (opened): channels = (balls per side − 1) × 4. For 256 balls: 60 channels, 3 signal layers at one track per channel.
- **Ordered escape.** [MC-MCF, ISQED 2023](https://isqed.org/English/Archives/2023/Technical_Sessions/103.html) (abstract): 100 % on arrays up to 308 pins.
- **Two parts at once.** [B-Escape](https://scholars.hkbu.edu.hk/en/publications/a-new-strategy-for-simultaneous-escape-based-on-boundary-routing/) (search summary only): solved all its industrial cases, a commercial router half. A [flow model](https://pmc.ncbi.nlm.nih.gov/articles/PMC8056246/) (opened) has one layer and no vias in the array.
- **Uniform grid with exact pin access.** [Kahng, Wang, Xu](https://vlsicad.ucsd.edu/Publications/Conferences/377/c377.pdf) (opened): off-grid access points, checked exactly, added to a track-based chip router. Pins without a legal access point fell from up to 7,816 of 790,550 to 0. **This fits our design best.**
- **Altium** ([manual](https://altium.com/documentation/altium-designer/pcb-fanout-escape-routes?version=22), partly read): dog-bone fan-out, layers used in turn, a report of pads that fail.

## 3. Proposals, in order

### 1. Judge round ball pads by their exact shape
- **Change, step A:** in `Grid._raster`, reduce the constant from 10 to 1 µm for round pads only. Keep the diagonal term and the track-to-track margin.
- **Change, step B, only if needed:** let `escape.plan` make exact stubs for balls that stay shut, with an optional via at the exact middle of four balls.
- **Why it should work:** the 21 µm band becomes about 39 µm for a 40 µm cell. The tight grid stays. The aligned grid opened the balls but packed tracks loosely.
- **Effort:** A small, B medium.
- **Main danger:** opened balls can add congestion. Both earlier runs that opened them ended worse (23 and 24 open), though with other grids. Clearances also sit closer to the limit.
- **Cheap test:** `escape/static.py` on the CPU, no routing, on `cynthion`, `ottercast-audio-v2`, `zynq-som-pinguz`, `olimex-gatemate-a1-evb`, `ebaz4205`, `kimchi-micro`, `machdyne-kolsch` (98 `no_way` in total now).
- **Pass limit:** `cynthion` at 10 or fewer, **and** at least 10 fewer in total. If A fails, count which balls have an exact stub before building B. Then three orders on the GPU with the grid trial's rule and no new clearance errors.

### 2. Let the neck go down to the project's own minimum
- **Change:** board.py:740 never lets the neck go below 0.127 mm unless a net class is narrower, even if the project and the fab allow less. Use the larger of the project minimum (if set) and the fab minimum.
- **Why it should work:** a narrower track opens 15 of the 17 closed connections on `ottercast-audio-v2`. That test halved the width, so it proves less than this change needs.
- **Effort:** small.
- **Main danger:** thinner tracks elsewhere. The neck already costs double; limit it to ball arrays if it spreads.
- **Cheap test:** read the project minimum first. If it is 0.127 mm or more, this does nothing there. Else run the same static count.
- **Pass limit:** at least 5 of the 15 open, or 10 over the seven boards beyond proposal 1.

### 3. A limit on how many balls can escape
This answers "is the board routable at all?". It closes no connection.
- **Method:** for each array, one node per space between balls and per layer. Edges carry the formulas above. Solve with SciPy's max-flow.
- **Demand:** nets with a ball inside and a pad outside, without plane nets.
- **Two capacities:** by the exact rules, and by the cells our grid really opens.
- **Reading:**
  - Demand above the rule capacity: impossible with these rules. Name the rule.
  - Demand between the two: our grid is at fault.
  - Demand below both: congestion or order.
- **Validity:** leave out unknown vias and the diagonal limit. That only raises the bound, so "impossible" stays a proof. "Possible" is not one.
- **Effort:** medium. **Main danger:** a bound too loose to say anything.
- **Cheap test and pass limit:** the same boards on the CPU. No "impossible" where the designer's copper keeps the rules, under 5 s per board, and at least two boards where grid capacity is below demand. Else drop it.

**Free first step:** in the saved `report.json` files, count `opens_with` = "finer grid" and `where` = "pad escape" against "channel".

## 4. Rejected
- **Escape stage, ordered escape, two parts at once:** the designer's own escapes closed half on only 2 of 6 boards (KiCad count) and 0 of 6 (router count).
- **Layer by ball row:** those escapes already held the designer's layers. Vias alone closed half on 0 of 4 boards.
- **Grid aligned to the balls:** tried, worse.
- **Non-uniform or locally finer grid:** our footprints are fixed kernels in cells (route.py:272-284), so changing cell sizes breaks them.
- **Swapping vias between nets:** rip-up can already do this. I found no evidence for more.
- **Neck zone deeper than 1 mm for wide classes:** removing the class widths gave no gain on `zynq-som-pinguz` (94 and 94 open).
- **Smaller vias:** trial pending. It excludes `cynthion`, so proposal 1 does not overlap there.

## 5. Not found out
- Ball pad sizes and project minimums: the board files were not at hand. The 0.40 mm pad is inferred.
- Which pads the new grid closed on the three boards.
- Whether 10 µm also covers KiCad's rounding of non-round pads. Hence round pads only.
- Full texts of Yan and Wong and of B-Escape (sites refused access). I found no results for the SAT-based multi-layer escape paper (ICCAD 2016).
