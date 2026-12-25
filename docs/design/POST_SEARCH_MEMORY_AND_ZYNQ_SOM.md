# Memory after the search, and the zynq-som-pinguz loss

Status: design note, 2026-12-21. It follows item 1 of the recommended work in the [assessment](../ASSESSMENT.md) and
the [benchmark of 2026-12-20](BENCHMARK_2026-12-20.md).

## Memory on quiver-main and zynq-sdr-dongle

### Cause

The fab check (`copperway/verify/fab.py`, `check`) measured the gap from each pour to the board edge with one
distance matrix: every sample point of the pour outline against every board edge segment. The samples are 0.02 mm
apart. A pour that follows a detailed outline (quiver-main has rounded corners made of many short segments) gives a
matrix of hundreds of millions of values, and `_pt_seg` makes several temporary arrays of that size.

We ran the stages after the search on the boards that the killed runs of 2026-12-20 left on the test machine. We
sampled the resident memory (RSS) every 0.5 to 2 seconds and recorded the line that ran:

| Stage | quiver-main, peak RSS | zynq-sdr-dongle, peak RSS |
|---|---|---|
| Geometry check, routed board | 0.6 GB | 0.6 GB |
| Geometry check, input board | 0.7 GB | 0.8 GB |
| Fab check, before the fix | more than 13.3 GB: killed in `_pt_seg`, pour to board edge | not measured |
| Fab check, after the fix | 1.1 GB | 1.1 GB |
| Scoring (`quality.score`, both boards) | 0.9 GB | 0.9 GB |

The scoring and the KiCad design rule check (DRC) come before the warning that the old logs end with, so the kill
came in the geometry or fab stage. The probe shows that it was the fab check.

### Fix

`_nearest_pair` takes the minimum block by block, with at most 2 000 000 point-to-segment distances in one block
(about 100 MB of temporary arrays). It returns the same distance and the same pair as one argmin over the full matrix,
including the first of equal minima. A unit test compares the two on random data with several block sizes.

The speed-up of the stages after the search (commit `baa5387`) already selects only the pour points near an edge.
That reduces the matrix, but a pour that runs along a long edge still selects most of its points, so the block
limit is still necessary.

### Runs with the memory fix

Three full runs each on the test machine (RTX 3070 Laptop GPU, 13 GB for WSL2), 300 seconds of search, with the
KiCad DRC and the JLCPCB fab check. The code is `14f896d` plus the two fixes in this note. "Peak" is the maximum
resident memory of the whole run (`/usr/bin/time -v`).

| Board | Open connections | Routing errors | Peak memory | Wall time (s) |
|---|---|---|---|---|
| `quiver-main` | 1, 4, 4 | 3, 3, 4 | 7.2 GB | 537, 536, 549 |
| `zynq-sdr-dongle` | 384, 382, 385 | 624, 622, 632 | 1.5 GB | 375, 376, 375 |

Both boards now give a report. On 2026-12-20 the kernel stopped both at about 13.6 GB. We did not locate the 7.2 GB
peak of `quiver-main`. The fab check alone stayed at 1.1 GB in the probe, so the peak is likely in an earlier stage. `zynq-sdr-dongle` finishes, but the routing
is poor: this is a search problem, not a memory problem, and this note does not address it.

The fix does not change the result of the fab check. The spot check below gives the same numbers as the benchmark on
every board whose grid did not change.

## The zynq-som-pinguz loss

### Cause

The cause is the grid pitch, not the class width in the cost kernel. `c7cd481` lowers the base track width
(`Rules.track`) to the narrowest user net class, so that the nets of that class can route at their own width. On
zynq-som-pinguz the class `Zynq_PL_DP` asks for 0.104 mm, and Default asks for 0.12 mm. The base track went from
0.12 to 0.104 mm. The grid pitch is about an eighth of the track and the clearance, so it went from 0.026 to
0.025 mm. That gives 8 % more cells on all 8 layers, and every other net searches and negotiates on the finer grid.

### Bisection

The numbers are the connections that the router left open at the end of the search (`unrouted` in the report). One
run each, 300 seconds of search. KiCad counts fewer open connections than the router (89 and 125 in the
benchmark), but the order is the same.

| Commit | Pitch (mm) | Open, router |
|---|---|---|
| `d386716` (before the net class changes) | 0.026 | 110 (benchmark run) |
| `c7cd481` class track width and via size | 0.025 | 127 |
| `6611095` class pair width and gap, rules in the Rust core | 0.025 | 122 |
| `223a23a` / `7f7de94` copied Default values, neck-downs | 0.025 | 134 (benchmark run) |

The loss comes with the first commit, which is also the commit that lowers the base track.

### Ablations

Each row changes one thing on the current code (`14f896d`). The runs used `--no-drc --fab none`, so only the
search and the writing ran. A diagnosis wrapper made the changes after the board loaded; it is not part of the
repository.

| Change | Open, pitch 0.025 mm | Open, pitch 0.026 mm |
|---|---|---|
| None (the current rules) | 134 | 94 |
| One via size for all nets (no 0.35 mm class via) | 142 | 125 |
| No class pair gap | 173 | 81 |
| No class width above Default (no 0.3 mm power width) | 148 | 94 |
| Base track kept at 0.12 mm; class nets written at their class width | not run | 110 |

- Each pair of runs that differs only in the pitch is better at 0.026 mm: by 17 to 92 connections, 50 on average.
- The class rules themselves do not explain the loss. Without the via size, the pair gap or the power width, the
  board at 0.025 mm is no better than with them.
- Any small change moves the result by tens of connections on this board. Repeats of one setup agree within a few
  connections (89, 88, 90 and 125, 123, 129 in the benchmark), but a different setup takes a different path through
  the negotiation. Single runs of different setups therefore show only large effects. The pitch effect is large and
  holds in all four pairs.

We did not find why 0.025 mm is worse here. A finer grid costs time in each round, and the footprint kernels in cells
round differently. Both can matter on a dense ball grid array (BGA) at the time limit.

(2026-12-24: the cause is the rounding. Two tracks need 8 cells of 0.026 mm but 9 cells of 0.025 mm, so they took 8 % more room. The cell
now follows the narrowest width again, on a size where this does not happen: see the [grid trial](trials/grid_cells/README.md).
`Rules.grid_track` is gone.)

### Fix

`Rules.pitch()` takes the grid pitch from the base track width before a narrower class lowers it
(`Rules.grid_track`). The class rules do not change:

- A net of the narrower class still routes at its class width, never narrower. `Rules.track` still drops to that
  width, so the search keeps room for it.
- Required widths, class via sizes and pair gaps work as before.
- Only boards with a class narrower than Default get a different grid. In the `s40l` list these are 5 of 43 boards:
  `antmicro-m2-pcie-adapter` (0.041 to 0.043 mm), `awg-dho8-900-awg` (0.038 to 0.05 mm),
  `hw-pdnode-600-pro-pdnode-mini-100` (0.032 to 0.038 mm), `oshw-recamera-series-recamera-2002-poe-board` (0.025 to
  0.032 mm) and `zynq-som-pinguz` (0.025 to 0.026 mm). These are the pitches of `d386716`.

The loss on `zynq-som-pinguz` is therefore not the true cost of following the class rules. With the rules on and
the old pitch, the board is better than before the net class changes.

### Runs with the pitch fix

Three full runs on each board whose grid changed, as in [Runs with the memory fix](#runs-with-the-memory-fix) above. The first two
columns are the three runs of the [benchmark](BENCHMARK_2026-12-20.md#repeats) where it has them, else its one run.

| Board | Open, `d386716` | Open, `7f7de94` | Open, with the fix | Vias, with the fix | Note |
|---|---|---|---|---|---|
| `zynq-som-pinguz` | 89, 88, 90 | 125, 123, 129 | 80, 83, 86 | 833, 814, 781 | 201 routing errors each (200 before) |
| `antmicro-m2-pcie-adapter` | 8, 10, 8 | 0, 1, 0 | 4, 5, 4 | 79, 77, 79 | Worse than `7f7de94`, better than `d386716` |
| `awg-dho8-900-awg` | 0, 0, 0 | 0, 0, 0 | 0, 0, 0 | 206 each | 191 and 203 vias before |
| `oshw-recamera-series-recamera-2002-poe-board` | 0 | 0 | 0, 0, 0 | 78 each | 79 vias, 464 mm before; now 474 mm |

`antmicro-m2-pcie-adapter` loses part of the gain that `7f7de94` gave it: 4 or 5 open connections instead of 0 or 1.
Its pitch goes back from 0.041 to 0.043 mm. So a finer grid helps this board and harms `zynq-som-pinguz`. We found
no rule that tells the two cases apart. The fix takes the old pitch for both, because the old pitch is the tested
default for every other board, and the gain on `zynq-som-pinguz` (about 42 connections) is much larger than the loss
here (about 4).

`hw-pdnode-600-pro-pdnode-mini-100` ran once with the fix, because one run takes 10 minutes. It gave 1 open
connection, 0 routing errors and 703 vias in 603 seconds, with a peak of 4.5 GB. On 2026-12-20 it gave no result in
900 seconds, and it took 1268 seconds with a 2400-second limit. The coarser grid and the faster stages after the
search (`baa5387`) both shorten it.

### Spot check

One full run each on 8 boards of the `s40l` list whose grid did not change. All 8 give the same open connections,
routing errors, vias and track length as the new commit in the benchmark:

| Board | Open | Routing errors | Vias | Length (mm) |
|---|---|---|---|---|
| `am32-esc-development-board` | 0 | 0 | 136 | 1041 |
| `bitaxe-ultra` | 0 | 0 | 186 | 1688 |
| `clearbell-clearbell-v0-2-innen` | 0 | 0 | 57 | 506 |
| `eurorack-pmod` | 0 | 0 | 259 | 3081 |
| `faderbuddy` | 0 | 0 | 29 | 535 |
| `mushak-micromouse` | 0 | 0 | 123 | 1304 |
| `pico-ice-rev3` | 17 | 0 | 215 | 2086 |
| `buspirate5-rev10` | 1 | 0 | 379 | 3173 |

With the 3 small boards whose grid changed, the check covers 11 boards.

### The buspirate5-rev10 loss

The grid of `buspirate5-rev10` does not change: its classes are all wider than Default. The fix therefore does not
touch its one open connection.

Its classes ask for 0.254 to 0.4064 mm, and `c7cd481` made these widths a limit. One run on the current code without
the class widths above Default gave 0 open connections (390 vias, 3193 mm). With them it gives 1 open connection in
all of 4 runs. So this loss is the cost of following the class widths. We do not change it: a track narrower than
its class asks for is not an acceptable fix.
