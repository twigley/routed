# Trial: a grid on which tracks pack tightly

Status: the third version passed and is in the router (2026-12-24). The first two failed on `cynthion`. For developers.

**The idea.** The grid cell was (track + clearance) / 8. With the safety margin, two tracks need 8.2 to 8.4 cells, so they get 9.
That loses 11 to 13 % of the room between tracks. The new cell is about a sixth, and two tracks need just under 6 whole cells.

## First version: only the cell size

Both arms had the same code. 26 development boards, three connection orders, 300 s. Each board ran on one laptop only, with
both arms. The rule, written before the first run:

1. The open connections of all boards together fall by 10 % or more (mean over the orders).
2. No board that connects in all orders with the old grid has open connections in two or more orders with the new one.
3. No board gets worse by more than the larger of 0.5 and the spread of the old arm. At most two boards rise within that limit.
   The same limit holds for the routing errors of each board.

**Result: point 3 failed.** The boards that are not in this table did not change.

| Board | Open, old | Open, new |
|---|---|---|
| `bm-badge-purplewizard-art-spells` | 8, 12, 12 | 2, 1, 0 |
| `controlpanelv3s` | 49, 44, 39 | 17, 17, 17 |
| **`cynthion`** | **14, 14, 15** | **21, 20, 16** |
| `ebaz4205` | 177, 177, 158 | 144, 141, 138 |
| `gekkio-gb-bench-g1` | 1, 0, 4 | 4, 0, 1 |
| `glasgow-revc3` | 43, 41, 42 | 41, 47, 40 |
| `hardware` | 0, 10, 0 | 0, 0, 0 |
| `healthypi-move-main` | 3, 3, 4 | 2, 3, 2 |
| `hw-pdnode-600-pro` | 197, 209, 223 | 124, 36, 171 |
| `kimchi-micro` | 141, 158, 144 | 94, 108, 104 |
| `olimex-gatemate-a1-evb` | 199, 234, 334 | 116, 108, 124 |
| `ottercast-audio-v2` | 39, 37, 35 | 44, 37, 39 |
| `pocketmage-v36-keyboard` | 14, 15, 13 | 12, 11, 11 |
| `twistedfields-rp2040-base` | 21, 24, 20 | 14, 12, 14 |
| **Mean of all 26 boards together** | **997.7** | **639.7 (-36 %)** |

- `cynthion` rose by 4.7, and its limit was 1.
- `glasgow-revc3` and `ottercast-audio-v2` rose within their limits.
- The routing errors fell from 28.0 to 24.0 in total. Three boards rose within their limits (`bm-badge-purplewizard-art-spells`,
  `pocketmage-v36-keyboard` and `tzarc-ghoul`). The rule did not say if two small rises are the limit for errors too. With that
  reading, this is a second failure.

## Second version: the grid meets the ball gaps (dropped)

`cynthion` has a ball grid array with 0.8 mm between the balls, and the room for a track between two balls is about 15 µm. We made the
cell divide the ball spacing, so that a row of cells lies in each gap. All 480 gaps then took a track (192 with the first
version, 0 with the old grid). But `cynthion` got worse: 23 open, against 14, in the first order. We stopped after 4 of 18 runs
and removed the change. `rows_2.jsonl` has the four runs.

## The cause

`cynthion` has a net class with tracks of 0.1 mm, and Default asks for 0.127 mm. The search uses the narrowest width for the
footprints of all tracks. It widens a track later, where there is room. But the first version fitted the cell to 0.127 mm.

| Grid on `cynthion` | Two tracks side by side take (0.238 mm needed) |
|---|---|
| Old cell, 0.032 mm | 8 cells = 0.256 mm |
| First version, 0.04447 mm | 6 cells = 0.267 mm |
| Fitted to 0.1 mm, 0.03992 mm | 6 cells = 0.240 mm |

So the first version packed tracks less tightly than the old grid. This is true for 13 development boards, all with a narrower
class. The same count explains an old result that we had not understood: `zynq-som-pinguz` lost about 40 connections when its cell
went from 0.026 to 0.025 mm ([note](../../POST_SEARCH_MEMORY_AND_ZYNQ_SOM.md)). Two tracks need 0.205 mm there. That is 8 cells
of 0.026 mm (0.208 mm), but 9 cells of 0.025 mm (0.225 mm).

## Third version: the cell follows the width that the search uses

`Rules.pitch()` uses `track`, also where a narrower class lowered it. On boards without a narrower class it is the same as the first version.

**The arms.** "Old" is commit `1389062`. "New" is the same commit with this one formula.

**The runs.** First the boards where the third version differs from the first and that a trial has used before, and one that does not
differ (`machdyne-kolsch`): `cynthion`, `machdyne-sechzig-mx2`, `luxdmx`, `hw-pdnode-600-pro`, `zynq-som-pinguz`. If they pass
points 2 and 3, the other boards of the first trial follow. Three orders, 300 s, each board on one laptop with both arms.

**The rule, written before the first run of this version.** Points 1 and 2 as above, over all boards. Point 3:

- Open connections: no board rises by more than the larger of 0.5 and the spread of the old arm, and at most two boards
  rise within that limit.
- Routing errors: the same limit for each board, and the total of all boards does not rise. This replaces the unclear sentence. It is
  easier to pass than two small rises, because one error more in one of three orders is chance. We know the first
  results, so this is a choice made after them.
- Differential pairs: the share of their length at the gap (`pair_gap` in the report), as a mean over the boards with pairs, does not
  fall by more than 0.05.

**A fault that the tests found before the second trial.** On the fixture `si`, the USB pair ran at its gap on 4 % of its length (old
grid: 91 %). Its tracks are wider than the default, and the larger cell rounded the extra width up twice: the gap was 0.34 mm, and the
check allows 0.30 mm. The [pair change](../pair_width/README.md) removes the double widening. With it, the new grid gives 95 %.
So the pair change went into both arms first.

## Result of the third version: passed, and kept

29 boards, three orders, on 2026-12-24. Each point of the rule holds:

| Point | Old | New |
|---|---|---|
| 1. Open connections of all boards (mean over the orders) | 744.8 | 585.3 (21 % fewer) |
| 2. Boards that lose a complete route in two or more orders | - | none |
| 3. Boards that get worse | - | none; one rise within the limit (`ottercast-audio-v2`, mean 35 to 38, old spread 10) |
| 3. Routing errors of all boards | 36.7 | 24.3 |
| 3. Share of the pair length at the gap (7 boards) | 0.24 | 0.30 |

| Board | Open, old | Open, new | Errors, old | Errors, new |
|---|---|---|---|---|
| `bm-badge-purplewizard-art-spells` | 8, 13, 13 | 3, 1, 0 | 1, 1, 1 | 1, 1, 1 |
| `controlpanelv3s` | 9, 7, 7 | 0, 0, 0 | 0, 0, 0 | 0, 0, 0 |
| `cynthion` | 14, 15, 15 | 14, 14, 15 | 2, 5, 2 | 2, 3, 0 |
| `ebaz4205` | 173, 176, 158 | 132, 145, 136 | 1, 2, 1 | 0, 0, 0 |
| `gekkio-gb-bench-g1` | 1, 4, 2 | 0, 0, 1 | 2, 6, 3 | 2, 0, 0 |
| `glasgow-revc3` | 42, 38, 42 | 42, 36, 39 | 0, 3, 1 | 0, 0, 0 |
| `hardware` | 0, 10, 0 | 0, 0, 0 | 0, 0, 0 | 0, 0, 0 |
| `healthypi-move-main` | 3, 3, 4 | 2, 3, 4 | 0, 0, 0 | 0, 0, 0 |
| `hw-pdnode-600-pro` | 27, 28 | 25, 25 | 0, 0 | 0, 0 |
| `kimchi-micro` | 153, 146, 145 | 94, 115, 87 | 0, 0, 0 | 0, 0, 0 |
| `machdyne-kolsch` | 11, 5, 6 | 5, 3, 5 | 0, 0, 0 | 1, 0, 0 |
| `machdyne-sechzig-mx2` | 12, 17, 11 | 11, 7, 10 | 4, 0, 0 | 0, 0, 0 |
| `olimex-gatemate-a1-evb` | 133, 143, 147 | 127, 101, 106 | 1, 1, 1 | 1, 1, 1 |
| `open-can-keypad` | 0, 2, 0 | 0, 0, 0 | 0, 2, 0 | 0, 0, 0 |
| `otter-iron` | 0, 0, 0 | 0, 0, 0 | 2, 2, 2 | 0, 0, 0 |
| `ottercast-audio-v2` | 30, 40, 35 | 37, 44, 33 | 1, 1, 1 | 0, 0, 1 |
| `pocketmage-v36-keyboard` | 14, 16, 12 | 11, 11, 11 | 18, 18, 19 | 18, 18, 18 |
| `twistedfields-rp2040-base` | 16, 21, 22 | 14, 13, 14 | 0, 4, 1 | 0, 1, 1 |
| `tzarc-ghoul` | 0, 0, 0 | 0, 0, 0 | 1, 0, 0 | 0, 2, 0 |
| `zynq-som-pinguz` | 60, 67, 65 | 61, 52, 56 | 0, 0, 0 | 0, 0, 0 |

These 9 boards gave the same counts with both grids: `anyshake-explorer`, `c5vrx`, `esp32-c3-iot-sensor-board`, `espuino-mini4l`, `luxdmx`, `machdyne-blaustahl`, `mushak-micromouse`, `sra-dev-board`, `twistedfields-rp2040-debugger`.

`hw-pdnode-600-pro` has two orders. In the third, the old arm stopped twice with a full graphics memory. The new arm also stopped once
there, and the second attempt ended with 25 open connections. `rows_3.jsonl` has all runs, with the failed ones.

**A cost of the new grid.** The report gives a reason for each open connection. `no_way` means that the fixed parts of the board alone close
every path on the grid, so more time or another order cannot help. This count is the same in each order. It rose on five
boards, while their total of open connections fell:

| Board | `no_way`, old | `no_way`, new |
|---|---|---|
| `ebaz4205` | 38 | 42 |
| `hw-pdnode-600-pro` | 24 | 25 |
| `olimex-gatemate-a1-evb` | 2 to 4 | 10 |
| `pocketmage-v36-keyboard` | 5 | 9 |
| `zynq-som-pinguz` | 3 | 9 |

It fell on no board. The likely cause is that the larger cells miss narrow gaps at pads, but nobody has checked that at the pads.

**The pairs did not get better.** `pair_gap` accepts a gap up to two grid cells too wide (`PAIR_BAND`). The new cells are larger, so
the same copper scores higher. We measured the saved boards again, with one tolerance for both grids (mean of the 7 boards):

| Tolerance above the gap | Old | New |
|---|---|---|
| Two cells (the report) | 0.24 | 0.30 |
| 0.05 mm | 0.21 | 0.18 |
| 0.08 mm | 0.25 | 0.25 |
| 0.10 mm | 0.28 | 0.29 |

The rise in the first line comes from the measure. No line falls by more than 0.05, so point 3 of the rule holds.

## How to run it

```bash
python docs/design/trials/grid_cells/trial.py run OLD NEW CORPUS OUT --boards cynthion,luxdmx
python docs/design/trials/grid_cells/trial.py table OUT/rows.jsonl
```

`rows_1.jsonl` has the runs of the first version and `rows_3.jsonl` those of the third. Its own `trial.py` replaced `Rules.pitch` in the "new" arm.
