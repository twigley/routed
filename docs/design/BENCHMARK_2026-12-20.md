# Benchmark of the net class changes, 2026-12-20

Status: design note, 2026-12-20. One run for each board and commit on the 43 boards of the check `s40l`, then repeats
and diagnostic runs.

## Question

The router changed on 14 and 15 December 2026 to follow net class track widths, via sizes and pair gaps. No corpus run
existed after that. This note compares the current commit with the last commit before those changes.

| Name | Commit | Content |
|---|---|---|
| old | `d386716` | The last commit before the net class changes |
| new | `7f7de94` | The current commit. It includes `c7cd481`, `6611095` and `223a23a` |

## Method

- **Boards.** The same 43 boards as the check `s40l` in the [M10 report](../history/M10_REPORT.md). We took the list
  from the result folder of that check. These are development boards: earlier work used them to tune the router.
- **Task.** The router keeps the designer's placement, removes the tracks and vias, and routes the board again.
- **Budget.** 300 seconds of search for each board. The design rule check (DRC) and the fab check come after the search
  and are part of the wall time.
- **Order.** One run at a time. Each board runs on both commits before the next board starts. The commit that goes
  first alternates from board to board, so that a slow drift of the machine affects both.
- **Quiet machine.** No other work ran on the machine during the timed runs, and we did not connect to it.
- **Verification.** `copperway verify --strict --fab jlcpcb` ran after all timed runs. The verifier of the new commit
  checked the boards of both commits.
- **Failures.** A run without a report counts as a failure. It stays in the total.

### Machine

- RTX 3070 Laptop GPU with 8 GB, 16 threads, 13 GB of memory for WSL2
- KiCad 10.0.8 on the Windows side, Python 3.12.15
- Device `cuda` with the compiled Rust core

### Rust core

The shared environment has a core built for the new commit. The old commit does not check the core version, and its
calls have different arguments. We therefore built one private core for each commit and did not change the environment.

| Commit | Core interface version | SHA-256 of the library (start) |
|---|---|---|
| `d386716` | 1 | `3dfd5c7dc1d0a41f` |
| `7f7de94` | 2 | `c7dfa3e9f72845e8` |

Before the runs, we confirmed that each commit imported its own router and its own core.

### Smoke test

We ran `pmw3360-breakout` and `anthracite-anthracite-top` first, on both commits. All four runs gave a report on
`cuda` with no fallback warning. These runs are not part of the results.

## Summary

- The net class changes did not change the number of complete boards. Both commits connected 26 of 43 boards.
- 22 boards gave the same vias and the same track length on both commits. The boards that changed are boards with net
  class rules, as expected.
- Two boards became worse on the new commit and one became better. Three runs of each confirm all three changes
  (see [Repeats](#repeats)). The loss on `zynq-som-pinguz` (about 36 more open connections) is the largest.
- 11 of 43 boards gave no result on either commit, and none of these failures comes from the net class changes. 8
  boards have locked copper, which the router refuses. 2 boards ran out of memory. 1 board did not finish in 900
  seconds.
- Strict verification passed on 5 boards on each commit. Most strict failures come from the designer's own board,
  not from the routing.

## Headline numbers

"Routing-clean" means that the board is connected, KiCad DRC finds no error from the routing, and the fab check finds
no violation from the routing. Faults that the input board already had do not count against it.

| Measure | `d386716` (old) | `7f7de94` (new) |
|---|---|---|
| Runs | 43 | 43 |
| Runs with a report | 31 | 32 |
| Refused: locked copper | 8 | 8 |
| Killed: out of memory | 2 | 2 |
| No result within 900 seconds | 2 | 1 |
| Fully connected | 26 | 26 |
| Routing-clean | 21 | 20 |
| Strict pass (`verify --strict --fab jlcpcb`) | 5 | 5 |
| KiCad DRC failed in strict verification | 23 | 24 |
| Fab check failed in strict verification | 20 | 21 |
| Fab violations caused by the routing | 2 boards | 2 boards |
| Open connections, 30 boards with a report on both | 139 | 168 |
| Routing errors, same 30 boards | 293 | 292 |
| Vias, same 30 boards | 4335 | 4275 |
| Track length, same 30 boards | 52052 mm | 52092 mm |
| Wall time, all 43 runs | 6397 s | 6186 s |
| Wall time, same 30 boards | 3247 s | 3267 s |

The 86 runs gave 63 verification files: one for each run with a report (31 + 32). The 23 runs without a report have
no board to verify, and they count as failures above.

The old commit does not measure the track width against the net class, so the count of nets below their class width
(39 nets on 8 boards for the new commit) has no comparison.

## Results for each board

Each cell shows `old / new`. A single value means that both commits gave the same value. Bold marks a change. The
wall time includes the DRC, the fab check and the scoring after the 300-second search.

| Board | Layers | Open connections | Routing errors | Strict | Vias | Length (mm) | Wall (s) |
|---|---|---|---|---|---|---|---|
| am32-esc-development-board | 4 | 0 | 0 | fail | 136 | 1041 | 216 / 175 |
| anthracite-anthracite-top | 4 | 0 | 1 | fail | 108 / **111** | 2491 / **2536** | 62 / 70 |
| antmicro-lpddr4-testbed | 6 | 0 | 0 | fail | 175 | 873 | 93 / 93 |
| antmicro-m2-pcie-adapter | 4 | 8 / **0** | 1 | fail | 67 / **84** | 707 / **909** | 268 / 261 |
| awg-dho8-900-awg | 4 | 0 | 0 | fail | 191 / **203** | 1785 / **1799** | 36 / 54 |
| bitaxe-ultra | 4 | 0 | 0 | fail | 186 | 1688 | 38 / 38 |
| bread-modular-4mix | 4 | refused: locked copper | | | | | 2 / 2 |
| buspirate5-rev10 | 4 | 0 / **1** | 0 | fail | 387 / **379** | 3163 / **3173** | 234 / 313 |
| butterstick | 8 | refused: locked copper | | | | | 3 / 3 |
| c5vrx-c5vrx-jack-diy | 2 | 0 | 0 | pass | 4 | 255 | 9 / 9 |
| classic-repair-toolbox | 2 | old: no result in 900 s; new: 499 open, 0 routing errors | | | | | 902 / 770 |
| clearbell-clearbell-v0-2-innen | 4 | 0 | 0 | pass | 54 / **57** | 511 / **506** | 30 / 37 |
| cm4-baseboard | 6 | refused: locked copper | | | | | 5 / 5 |
| ecu | 4 | 0 | 0 | fail | 40 | 574 | 12 / 13 |
| eurorack-pmod | 6 | 0 | 0 | fail | 259 | 3081 | 157 / 158 |
| faderbuddy | 2 | 0 | 0 | fail | 29 | 535 | 26 / 28 |
| fake-parallel-printer | 4 | 0 | 0 | pass | 45 / **46** | 1092 / **1104** | 25 / 29 |
| funbox-v3 | 2 | 0 | 4 | fail | 14 | 1962 | 25 / 25 |
| hardware-gatedriver | 6 | 0 | 0 | pass | 178 | 3302 | 44 / 44 |
| hw-pdnode-600-pro-pdnode-mini-100 | 6 | no result in 900 s | | | | | 903 / 901 |
| i3cblaster | 2 | 0 | 0 | fail | 15 | 206 | 20 / 9 |
| imac-g3-ivad-board-init | 2 | refused: locked copper | | | | | 2 / 2 |
| imu-array-sensor | 6 | 0 | 81 / **80** | fail | 403 | 1369 | 195 / 194 |
| kicad-keyboard-tutorial | 2 | refused: locked copper | | | | | 2 / 2 |
| logicanalyzer-v1 | 2 | 0 | 0 | fail | 11 | 1176 | 15 / 15 |
| machdyne-werkzeug | 2 | 0 | 0 | fail | 57 | 1167 | 58 / 59 |
| mushak-micromouse | 2 | 0 | 0 | fail | 123 | 1304 | 86 / 91 |
| nodepilot | 2 | 0 | 0 | fail | 0 | 682 | 20 / 19 |
| oshw-recamera-series-recamera-2002-poe-board | 4 | 0 | 0 | fail | 79 | 476 / **464** | 31 / 29 |
| ottercast-audio-v2 | 4 | refused: locked copper | | | | | 2 / 2 |
| pico-ice-rev3 | 4 | 17 | 0 | fail | 215 | 2086 | 290 / 289 |
| pillzmod | 2 | 0 | 1 | fail | 48 / **52** | 3701 / **3727** | 41 / 42 |
| pmw3360-breakout | 2 | 0 | 0 | pass | 11 | 263 | 9 / 8 |
| pocketmage-v36-keyboard | 4 | refused: locked copper | | | | | 2 / 2 |
| quiver-main | 6 | killed: out of memory | | | | | 770 / 698 |
| sra-dev-board | 2 | 0 | 2 | fail | 140 | 4137 | 58 / 70 |
| stereo-hat | 2 | 0 | 0 | fail | 28 | 965 | 39 / 42 |
| tanen | 2 | 0 | 0 | fail | 3 | 333 | 10 / 11 |
| twistedfields-rp2040-base | 4 | 24 | 3 | fail | 437 | 5595 | 346 / 348 |
| twistedfields-rp2040-debugger | 4 | 1 | 0 | fail | 72 | 914 | 126 / 127 |
| ukmarsbot-mainboard | 2 | refused: locked copper | | | | | 2 / 2 |
| zynq-sdr-dongle | 6 | killed: out of memory | | | | | 554 / 529 |
| zynq-som-pinguz | 8 | 89 / **125** | 200 | fail | 820 / **728** | 4617 / **4367** | 628 / 566 |

### Differences

| Board | Change | Assessment |
|---|---|---|
| `zynq-som-pinguz` | 89 -> 125 open connections, 92 fewer vias | Worse, confirmed by repeats. An 8-layer board that stops on time. The new commit reports 14 nets below their class width |
| `buspirate5-rev10` | 0 -> 1 open connection, 234 -> 313 s | Worse by one connection, confirmed by repeats |
| `antmicro-m2-pcie-adapter` | 8 -> 0 open connections, 17 more vias, 202 mm more track | Better, confirmed by repeats |
| `awg-dho8-900-awg` | 12 more vias | Small, both connected |
| `anthracite`, `clearbell`, `fake-parallel-printer`, `pillzmod`, `oshw-recamera` | 1 to 4 vias, under 2 % length | Noise level |
| `classic-repair-toolbox` | Old: no result in 900 s. New: 499 open connections in 770 s | Both slow after the search. The checks took 417 s on the new commit |

For the `zynq-som-pinguz` loss, the likely cause is the required track width in `223a23a` and `6611095`. A net
class width now holds everywhere except beside narrow pads (`m` and `room()` in the cost kernel,
`rust/pcbroute-core/src/kernels.cu`). Wider tracks use more of the routing channels on a dense board. This is an
inference: we did not trace it.

## Failures that limit the incomplete boards

| Board | Commits | Stage that limits it |
|---|---|---|
| 8 boards: `bread-modular-4mix`, `butterstick`, `cm4-baseboard`, `imac-g3-ivad-board-init`, `kicad-keyboard-tutorial`, `ottercast-audio-v2`, `pocketmage-v36-keyboard`, `ukmarsbot-mainboard` | both | Input check. The board has locked tracks or vias, so the router stops before it starts. The check `s40l` was run before this refusal existed |
| `quiver-main`, `zynq-sdr-dongle` | both | After the search. The kernel stopped the process at about 13.6 GB, the memory limit of WSL on this machine |
| `hw-pdnode-600-pro-pdnode-mini-100` | both | After the search. With a 2400-second limit the new commit finished in 1268 s: 349 s of search, 441 s of writing, 445 s of checks. See [Time after the search](#time-after-the-search) |
| `classic-repair-toolbox` | both | Search, then the checks. With a 2400-second limit: old 426 open in 1420 s (976 s of checks), new 499 open in 796 s (448 s of checks) |
| `zynq-som-pinguz` | both | Search: time. 1058 connections on 8 layers in 300 s |
| `pico-ice-rev3` (17 open) | both | Search: 5 connections left, and the pours split. `s40l` had 10 open |
| `twistedfields-rp2040-base` (24 open) | both | Search: time, 23 connections left |
| `twistedfields-rp2040-debugger` (1 open) | both | Search: a congestion cycle, as in `s40l` |
| `buspirate5-rev10` (1 open) | new | Search: one connection |
| `imu-array-sensor` (80 hole clearance errors) | both | Routing errors: tracks too near to drilled holes, also found by the fab check |
| `funbox-v3`, `sra-dev-board`, `anthracite`, `pillzmod` | both | Routing errors: a pad with too few pour spokes (`starved_thermal`) |

## What the data shows and does not show

The data shows:

- The net class changes did not cost completion in total. On the boards without net class rules, the router is
  deterministic: both commits gave identical results.
- The time that the checks and the writing take after the search is now a real limit on large boards. Three boards had
  no result for reasons after the search.
- The locked-copper refusal removes 8 of the 43 benchmark boards. With designer placements, locked copper is common.

The data does not show:

- A general success rate. These are development boards that tuned the router.
- Anything about placement from a schematic. That stage did not run.
- A fair comparison with `s40l`. That check ran commit `c1c046a`, before the locked-copper refusal, so 8 of its
  boards gave results that this run cannot give.

## Next step that the data supports

Fix the stages after the search before more work on placement or search speed:

1. **Memory and time after the search.** Make `stitching_that_fits` and the point-to-track distance in
   `quality._pt_seg` use a spatial index or vector code (see [Time after the search](#time-after-the-search)). Then
   find what holds 13.6 GB on `quiver-main` and `zynq-sdr-dongle`. These failures exist on both commits, so they came
   before the net class changes.
2. **The `zynq-som-pinguz` loss.** Check whether the required class width on a dense board should give way, as the
   policy allows for `Default` values, before it costs connections.
3. **Locked copper.** Keep locked tracks and vias as fixed copper instead of refusing the board. This returns 8 boards to
   the benchmark and helps real users with designer placements.
4. **Dense-board speed.** After these, measure `zynq-som-pinguz`, `twistedfields-rp2040-base` and `classic-repair`
   with long runs, as the [M10 report](../history/M10_REPORT.md) recommends.

The data gives no basis for a placement decision. Run the schematic-with-frame baseline of the
[benchmark protocol](BENCHMARK_PROTOCOL.md) after these fixes.

## Second batch

The second batch ran on the same machine after the main batch, with the same order rules.

### Repeats

Open connections in three runs (the main run and two repeats):

| Board | `d386716` (old) | `7f7de94` (new) |
|---|---|---|
| `zynq-som-pinguz` | 89, 88, 90 | 125, 123, 129 |
| `buspirate5-rev10` | 0, 0, 0 | 1, 1, 1 |
| `antmicro-m2-pcie-adapter` | 8, 10, 8 | 0, 1, 0 |
| `awg-dho8-900-awg` | 0, 0, 0 (191 vias each) | 0, 0, 0 (203 vias each) |
| `anthracite-anthracite-top` | 0, 0, 0 (108 vias each) | 0, 0, 0 (111 vias each) |

Small boards give the same result each time. The variation on the large boards is a few connections, much less than
the differences between the commits.

### Boards with locked copper

We copied the 8 boards and removed the locked flag from their tracks, arcs and vias, because the router replaces all
tracks and vias anyway. This is what the router of `s40l` did in effect. `kicad-keyboard-tutorial` and
`pocketmage-v36-keyboard` still refused, because their tracks are in a locked group. A 2400-second limit applied.

| Board | Open connections, old / new | Wall time (s), old / new | Note |
|---|---|---|---|
| `bread-modular-4mix` | 1 / 1 | 35 / 34 | |
| `butterstick` | 303 / 302 | 421 / 421 | 8 layers, stops on time |
| `cm4-baseboard` | 54 / **12** | 858 / 1046 | More than 600 s of writing and checks on each commit |
| `imac-g3-ivad-board-init` | 0 / 0 | 21 / 23 | |
| `ottercast-audio-v2` | 39 / 39 | 362 / 357 | 2 routing errors on each |
| `ukmarsbot-mainboard` | 0 / **1** | 34 / 214 | The new commit adds 1 routing error and searches 192 s instead of 11 s |

These are single runs. The `cm4-baseboard` gain and the `ukmarsbot-mainboard` loss need repeats before a decision.

### Time after the search

`hw-pdnode-600-pro-pdnode-mini-100` ran on the new commit with a stack dump every 120 seconds. The dumps show:

| Time | Stage | Innermost project frames (line numbers of `7f7de94`) |
|---|---|---|
| 120 s | Search | `route.py:631 _foot_group` <- `:627 _prefetch_foot` <- `:669 _refresh_nets` <- `:824 route_batch` |
| 240 s | Search | `grid.py:457 relax` <- `:563 search` <- `route.py:868 _corridor` <- `:808 route_batch` |
| 360 s | Search, last refresh | `route.py:662 _foot_group` in `torch.unique` |
| 480 to 720 s | Writing | `quality.py:88-89 _pt_seg` <- `route.py:1850 clear` <- `:1865` (lambda) <- `:1921 _stitch_spot` <- `:1865 stitching_that_fits` |
| 840 s | KiCad DRC | `verify/drc_kicad.py:124 run_drc`, waiting for `kicad-cli` |
| 960 s | Scoring | `quality.py:163 score`, in matplotlib `Path.contains_points` |
| 1080 to 1200 s | Fab check | `verify/fab.py:254 check`, and `fab.py:231` in `quality.py:88 _pt_seg` |

`stitching_that_fits` tests each kept stitching via against the tracks with `_pt_seg`, a distance test in Python
that takes one via and one track at a time. This takes about 4 to 6 minutes of the writing stage.

The fab check runs the same test again, so one faster distance function shortens both stages.

#### Speed-up of the three stages

The three stages now skip the items that are too far to matter before they run the exact distance test. They also
use arrays in place of loops over one via, net or track at a time. The changes are in `stitching_that_fits` and
`_stitch_spot` (`route.py`), `score` and `_via_counts` (`quality.py`) and `check` (`verify/fab.py`). The results do
not change. `tests/test_post_search_pins.py` pins the stitching vias, the score and the fab findings on a generated
board. On `hw-pdnode`, the stitching vias (621), the score and the fab findings are identical before and after.

The times are for one CPU-only laptop (8 threads, shared with other work). The input is the `hw-pdnode` board and the
routed board that the diagnostic run of `7f7de94` wrote. Each stage is called directly on these files, with no
route. Stitching includes a router grid on the CPU (setup 11 s, not counted).

| Stage | Before | After |
|---|---|---|
| Stitching vias (`stitching_that_fits`, 1735 kept vias, 51 moved) | 749 s | 12 s |
| Score (`quality.score`, includes 8 s to load the board) | 18 s | 8 s |
| Fab check (`fab.check`, includes 14 s to load the board) | 126 s | 38 s |

The test machine took 441 s for the writing stage and 445 s for the checks in the earlier run. The laptop is slower,
so the ratios are the better guide. The score took less time here than the stack dump suggests. The dump at 960 s
may have caught a slow moment, or the score may take longer on the test machine. A run on the test machine gives the
true gain. What is left in the fab check and in the score is mostly reading the board file (`sexpr.parse`,
`board.load`) and the checks in `board._stitching_vias`.

The memory use is not located. `quiver-main` ran with a stack dump every 20 seconds and crashed (signal 11) at
140 seconds, inside a dump in `torch/cuda/__init__.py`, while it was still in the search. Its 7 dumps cover only the
search. In the main batch, both commits were stopped by the kernel at about 13.6 GB after the search: the new commit's
log ends after the warning about narrow class widths, which `route.py` prints after `r.quality()`. So the memory peak
comes in the DRC, scoring, geometry or fab stages. A run with `tracemalloc`, or a memory sample for each stage, is the
next measurement.

The stack dumps and run folders stay on the test machine in `~/bench_20261220/runs/diag_pdnode/` and
`~/bench_20261220/runs/diag_quiver/`.

### Not run

The held-out set and the schematic-with-frame baseline did not run. Note for the held-out set: it was scored once on
2026-11-30. Also, 4 of its 25 boards (`olimex-rp2350-pico2-xxl`, `piantor-left`, `sparkfun-hstx-dvi` and
`torvalds-1590a-compressor`) were in the net class comparison of 14 and 15 December, so they are no longer unseen.

The result files are on the test machine in `~/bench_20261220/runs/`.
