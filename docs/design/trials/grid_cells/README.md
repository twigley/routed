# Trial: a grid on which tracks pack tightly

Status: the first version failed its rule on one board (2026-12-24). The second version waits for its runs. For developers.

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

## What `cynthion` showed

`cynthion` has a ball grid array with 256 balls, 0.8 mm apart. The middle of a track of 0.1 mm can move by only about 15 µm
between two balls. A row of cells must lie in that window, and that was chance:

| Grid | Gaps between balls that take a track |
|---|---:|
| Old cell, 0.032 mm | 0 of 480 |
| New cell, 0.04447 mm | 192 of 480 |
| 0.04444 mm (0.8 / 18), and the grid starts where its rows meet the gaps | 480 of 480 |

With the new cell, fewer connections had no way at all (10, not 14). But about 160 connections still competed for space when the time
ended. We think that they compete for the 192 gaps. That is not proved, and the second trial tests it.

## Second version: the grid meets the ball gaps

Where a track only just fits between the balls, the cell divides the ball spacing and the grid starts where its rows meet the
gaps (`pcbroute/router/cell.py`). On the development boards this changes `cynthion`, `machdyne-kolsch` and `machdyne-sechzig-mx2`
only. On `machdyne-kolsch` the room is under 1 µm, and the gaps stay closed.

**The arms.** "Old" is commit `459af31`. "New" is the same commit with the new grid.

**The runs.** First the three boards above. If they pass point 3, the 26 boards of the first trial follow. Three orders, 300 s, each
board on one laptop with both arms.

**The rule, written before the first run.** Points 1 and 2 as above, over all boards. Point 3:

- Open connections: no board rises by more than the larger of 0.5 and the spread of the old arm, and at most two boards
  rise within that limit.
- Routing errors: the same limit for each board, and the total of all boards does not rise. This replaces the unclear sentence. It is
  easier to pass than two small rises, because one error more in one of three orders is chance. We know the first
  results, so this is a choice made after them.

- Differential pairs: the share of their length at the gap (`pair_gap` in the report), as a mean over the boards with pairs, does not
  fall by more than 0.05.

**A fault that the tests found before the trial.** On the fixture `si`, the USB pair ran at its gap on 4 % of its length (old grid:
91 %). Its tracks are wider than the default, and the larger cell rounded the extra width up twice: the gap was 0.34 mm, and the
check allows 0.30 mm. The pair change on the branch `pair-samples-and-width` removes the double widening. With
it, the new grid gives 95 %. So the new grid needs that change first.

```bash
python docs/design/trials/grid_cells/trial.py run OLD NEW CORPUS OUT --boards cynthion,machdyne-kolsch,machdyne-sechzig-mx2
python docs/design/trials/grid_cells/trial.py table OUT/rows.jsonl
```

`rows_1.jsonl` has the runs of the first version. Its own `trial.py` replaced `Rules.pitch` in the "new" arm.
