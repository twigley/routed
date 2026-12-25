# Trial: less margin beside pads, a finer cell near pads, and round room for wide tracks

Status: ended, 2026-12-25. A passed its count, but **failed the trial of its routes**, so the router keeps its margin. B failed. C failed as a disc, but passed with an
exact map. For developers.

**The question.** About 30 % of the open connections are `no_way`: the fixed parts of the board close every path on the grid. Nearly all of
them stop at a pad ([research summary](../../research_2026-12/README.md#where-the-open-connections-stop)). Three changes could open some of them:

- **A.** The router adds a margin to each clearance: a term for diagonal steps, and a fixed 0.01 mm. Beside pads, the fixed part becomes 0.001 mm:
  (1) for round pads only, (2) for all pads. The margin between tracks and the margin at keep-outs, mask openings, holes and drawn copper stay.
- **B.** A cell of 1/2 or 1/4, with the real rules, only within 2 mm of the ends of a `no_way` connection.
- **C.** The room for a wide track is a square of cells now. It becomes a disc.

**The limits, fixed before the counts:**

- A passes if `cynthion` falls to 10 or fewer, and the total of the first seven boards falls by 10 or more.
- B is worth building if at least 20 % of all `no_way` connections open at half the cell.
- C passes if at least 2 of the 6 connections open that [the study of power nets](../../research_2026-12/POWER_AND_POURS.md) names.
- A variant that breaks a clearance fails, whatever it opens.

## Counts

The number of `no_way` connections at commit `50370c1`. "Now" is the same as in the [grid trial](../grid_cells/README.md) on all ten of its boards.

| Board | Now | A1: round pads | A2: all pads | B: 1/2 cell | B: 1/4 cell | C: disc | C: exact map |
|---|---|---|---|---|---|---|---|
| `cynthion` | 14 | **8** | 8 | 12 | 11 | 14 | 14 |
| `ottercast-audio-v2` | 17 | 17 | 17 | 17 | 17 | 17 | 17 |
| `zynq-som-pinguz` | 9 | **0** | 0 | 5 | 0 | 9 | 9 |
| `olimex-gatemate-a1-evb` | 10 | **4** | 4 | 5 | 5 | 10 | 10 |
| `ebaz4205` | 42 | **37** | 37 | 38 | 37 | 42 | 42 |
| `kimchi-micro` | 5 | 5 | 5 | 5 | 5 | 5 | 5 |
| `machdyne-kolsch` | 1 | 1 | 1 | 0 | 0 | 1 | 1 |
| **First seven boards** | **98** | **72** | **72** | **82** | **75** | **98** | **98** |
| `hw-pdnode-600-pro` | 25 | 25 | **16** | 20 | 14 | 25 | 25 |
| `luxdmx` | 23 | 23 | 23 | 23 | 23 | 23 | 23 |
| `glasgow-revc3` | 29 | 29 | 29 | 29 | 29 | 29 | 29 |
| **Ten boards** | **175** | **149** | **140** | **154** | **141** | **175** | **175** |
| `ukmarsbot-mainboard` | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| `espion` | 10 | 10 | not counted | 10 | 10 | 10 | 10 |
| `olimex-rp2350-pico2-xxl` | 4 | 4 | 4 | 4 | 3 | 3 | **0** |

No variant closes a connection that is open to a path now. A2 on `espion` is not counted: that run needed too much memory.

## Results

**A passes, with both versions.** `cynthion` falls to 8. The first seven boards fall by 26. The 8 that stay on `cynthion` match the 8 sense pads inside
shunt pads that the [study of ball grids](../../research_2026-12/BALL_GRID_ESCAPE.md) names, but we compared only the number.

The trial of the routes used A1. A2 opens 9 more, all on `hw-pdnode-600-pro`, and it also kept every clearance here. But the router reads some shapes only
approximately: it draws arcs in custom pads as short lines, and trapezoids as rectangles. The 0.01 mm covers a part of that. A2 needs a list of the exact shapes first.

**B fails.** Half the cell opens 21 of 175 (12 %). A quarter opens 34 (19 %). On `zynq-som-pinguz` and `ebaz4205`, A1 does the same without a finer cell.

**C fails as a disc.** A disc must reach at least 0.75 cell farther than the extra width (see below). It then opens 1 connection, and the
limit is 2. With 0.7 cell, as the study proposed, it can break a clearance by 0.25 cell.

An **exact map** for each class width opens all 4 on `olimex-rp2350-pico2-xxl`: two on `+3.3V`, one on `VBUS` and one on `VSYS`. The study names 3 on this board
without their nets. At least 2 of its 6 connections therefore open, so this form meets the limit.
The exact map costs one more owner map for each class and width. It also needs a change in the graphics kernel, which tests a square. The connection of
`ukmarsbot-mainboard` stays closed. No `no_way` connection of `espion` depends on a class width any more.

## Proof of the clearances

**By calculation.** Let R be the clearance plus half the track, p the cell and s the fixed margin. Both ends of a step keep D = R + p²/(4R) + s from
each point of a pad. A diagonal step is √2 · p long. Its middle keeps at least √(D² - p²/2) from that point. This is at least R + s,
because D² - p²/2 is at least (R + s)². So s covers only the rounding of the written coordinates, which is below 0.0001 mm. This holds while R
is at least p. The router's cell is about a sixth of a track and its clearance.

**By measurement.** `geometry.py` takes every accepted step and via cell beside every pad of the ten boards and compares the true distance with the
clearance. The coordinates are rounded as the router writes them.

| Margin at pads | Steps and via cells | Smallest excess at round pads | Smallest excess at other pads |
|---|---|---|---|
| Now (2 boards) | 53 million | 11.36 µm | 10.21 µm |
| A1 (10 boards) | 292 million | 1.14 µm | 10.14 µm |
| A2 (10 boards) | 296 million | 1.14 µm | 1.09 µm |
| Control: -2 µm at round pads (2 boards) | 54 million | **-0.70 µm** | 10.21 µm |

KiCad accepts 0.5 µm less than the rule (`EPS` in `escape.py` notes it). A1 and A2 do not use that.

**By KiCad.** The same script writes the tightest steps and vias of each pad as copper and runs KiCad's design rule check (DRC), once for each net class:

| Margin at pads | Tracks | Vias | Clearance errors at a pad | Mask bridges |
|---|---|---|---|---|
| A1 (10 boards) | 70,872 | 4,576 | **0** | 0 |
| A2 (10 boards) | 85,247 | 5,625 | **0** | 0 |
| Control (2 boards) | 23,289 | 1,134 | **19** | 0 |

The control shows that the check sees an error of 0.6 µm. KiCad also lists clearance errors between two test tracks of different nets, and between two
pads of a board. The test puts the tracks there without regard to each other, so these do not count.

**Wide tracks.** They use the same maps, so A changes their room too. `lattice.py` finds the worst case without a fixed margin:

| Room | Smallest excess, in cells |
|---|---|
| Square (now) | +0.025 |
| Disc, 0.7 cell more than the extra width | **-0.250** |
| Disc, 0.75 cell more | +0.016 |

On the ten boards, wide tracks keep at least 4.5 µm more than the rule with A1 and with A2. The exact map of C keeps at least 10.2 µm on `olimex-rp2350-pico2-xxl` and
`ukmarsbot-mainboard`, with no error at a pad in KiCad.

## What is not proved

- **Pads with another size on inner layers.** The router reads one size for each pad. This was so before.
- **Pads of `espion`:** its geometry was not measured. It has 23 net classes, and the run took too long.
- **B with less margin.** The finer cell was counted with the margin of now.

## The change in the code

The change is not in the router. [`pad_margin.patch`](pad_margin.patch) keeps it with its tests, for commit `9f79eb9`. `pad_slack` in `grid.py` gives the fixed
margin of a pad, and `Grid._raster` uses it for the pad's copper. The smaller vias (`small_via.py`) draw their maps with the same function, so they follow.

## How to run it

The scripts need the patch: `git apply docs/design/trials/pad_margin/pad_margin.patch`. Each board needs a folder with its `.kicad_pcb`, `.kicad_pro` and `.kicad_dru`.

```bash
python docs/design/trials/pad_margin/count.py CORPUS/cynthion
python docs/design/trials/pad_margin/geometry.py CORPUS/cynthion --slack round --kicad WORK
python docs/design/trials/pad_margin/lattice.py
```

`counts.jsonl` names the connections that each variant opens. Its `ideal` is a disc with no extra reach: it breaks clearances and shows only the most
that a disc could open. `geometry.jsonl` has the distances and the results of KiCad.

## Trial of the routes

The counts say that pads open. They do not say that the board gets better: opened pads can also add congestion.

**The arms.** "Old" is commit `9f79eb9`. "New" is `12a96c6`, the same with A1. Three orders, 300 s, two laptops with cards of 8 GB, each board on one
laptop with both arms.

**The boards.** `cynthion`, `zynq-som-pinguz`, `ottercast-audio-v2`, `machdyne-kolsch`, `machdyne-sechzig-mx2`, `hw-pdnode-600-pro`, `glasgow-revc3`,
`twistedfields-rp2040-base`, `olimex-gatemate-a1-evb`, `ebaz4205`, `kimchi-micro`, `pocketmage-v36-keyboard`, and three that are complete or almost:
`controlpanelv3s`, `open-can-keypad` and `tzarc-ghoul`.

**The rule, written before the first run.** Keep the change only if all of these hold:

1. The open connections of all boards together fall (mean over the orders), and those of `cynthion` and `zynq-som-pinguz` together fall by 5 or more.
2. No board gets worse by more than the larger of 0.5 and the spread of the old arm, in open connections and in routing errors. At most two boards
   rise in open connections within that limit.
3. No board that connects in all orders with the old version has open connections in two or more orders with the new one.
4. The total of the routing errors does not rise by more than 1, and no run has a new clearance error at a round pad.

## Result of the trial of the routes

**A1 fails rules 1, 2 and 3.** The total of the open connections rises from 617.3 to 656.0 (6 %). [`rows.jsonl`](rows.jsonl) has all 90 runs.

| Board | Open, old | Open, new | |
|---|---|---|---|
| `zynq-som-pinguz` | 57, 56, 56 | 71, 78, 89 | **worse** |
| `controlpanelv3s` | 0, 0, 0 | 1, 1, 0 | **worse**, no longer complete |
| `pocketmage-v36-keyboard` | 11, 11, 11 | 12, 12, 18 | **worse** |
| `cynthion` | 14, 14, 14 | 12, 15, 15 | same |
| `olimex-gatemate-a1-evb` | 150, 109, 111 | 132, 142, 127 | rise within the limit |
| `ebaz4205` | 167, 175, 162 | 169, 188, 157 | rise within the limit |
| `kimchi-micro` | 121, 128, 139 | 115, 145, 133 | rise within the limit |
| `twistedfields-rp2040-base` | 13, 8, 9 | 12, 12, 17 | rise within the limit |
| `glasgow-revc3` | 34, 30, 33 | 34, 31, 33 | rise within the limit |
| `machdyne-sechzig-mx2` | 11, 10, 13 | 6, 8, 8 | better |
| `machdyne-kolsch` | 5, 3, 6 | 1, 4, 2 | better |
| `ottercast-audio-v2` | 31, 35, 30 | 31, 34, 28 | same |
| `hw-pdnode-600-pro` | 25, 25, 25 | 25, 25, 25 | same |
| `open-can-keypad`, `tzarc-ghoul` | 0, 0, 0 | 0, 0, 0 | same |

Rule 4 holds: the routing errors go from 25.7 to 24.3, and the number of clearance errors does not rise.

**The pads do open, but the connections do not close.** On `cynthion`, `no_way` falls from 14 to 8 in each order, but 4 to 7 connections are now open because of
congestion, where there were none. On `zynq-som-pinguz`, `no_way` falls from 9 to 0, and the connections open because of congestion or removed by
another net rise from about 51 to 74.

**A possible next step, not tested.** The smaller margin applied to all nets from the start. The router could use it only for the connections that are still open at
the end, as it does with the [smaller via](../small_via/README.md). Then it cannot disturb the rest of the board.
