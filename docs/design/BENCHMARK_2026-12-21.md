# Benchmark of the kept copper, memory and grid pitch fixes, 2026-12-21

Status: design note, 2026-12-21. One run of one commit on the 43 boards of the check `s40l`, one run on the held-out set
of 25 boards, and a subset of the schematic-with-frame baseline.

## Question

The [benchmark of 2026-12-20](BENCHMARK_2026-12-20.md) found three limits: 8 boards that the router refused because of
locked copper, 2 boards that ran out of memory after the search, and one loss on `zynq-som-pinguz`. It also found a
slow stage after the search. This note measures the commit that fixes these four, and runs the two sets that did not
run on 2026-12-20.

| Name | Commit | Content |
|---|---|---|
| old | `7f7de94` | The "new" commit of 2026-12-20. Its results are the ones of that note |
| NEW | `c9dc387` | Keeps locked copper, bounds the memory of the pour to board edge check, keeps the grid pitch at the Default width, speeds up the stages after the search |

## Method

- **Boards.** The 43 boards of `s40l` (the same list as 2026-12-20), the 25 boards of the held-out list in the
  [M10 report](../history/M10_REPORT.md), and the 14 boards of the v5 baseline in the
  [M9 report](../history/M9_REPORT.md).
- **One arm.** Only NEW ran. The values of the old commit come from the files of 2026-12-20 on the same machine
  (`~/bench_20261220/runs/main`), which we read again with the same collector. They are not new runs.
- **Task for `s40l` and the held-out set.** `python -m copperway.router.route BOARD OUT --budget 300`, one run at a
  time, in the order of the list. This is the call that `copperway auto --rip-existing` makes for the GPU router
  (`_route_gpu` in `copperway/cli.py`, which passes `--keep-tracks locked`). The batch of 2026-12-20 used the same call.
  The router replaces all tracks and vias that are not locked. It keeps the locked ones. The run limit was 2400 seconds
  (900 on 2026-12-20).
- **Verification.** `copperway verify --strict --fab jlcpcb` ran on every written board after the timed runs.
- **Baseline.** `python -m copperway.bench.paired` staged the 14 boards, and `python -m copperway.bench.suite` ran the
  `fixed` variant (frame with the designer's ICs, connectors and holes fixed, the placer places the rest) with
  `--budget 300s` and a timeout of 1500 s, as in the [protocol](BENCHMARK_PROTOCOL.md). Strict verification ran inside
  the suite. We ran seeds 0 and 1 only: 28 of the 56 runs (see [Baseline](#schematic-with-frame-baseline)).
- **Quiet machine.** No other work ran during the timed runs. The old-commit checks on four held-out boards ran after
  all of them.

### Machine

The test laptop: RTX 3070 Laptop GPU with 8 GB, 16 threads, 13 GB of memory for WSL2, KiCad 10.0.8, Python 3.12.15, device `cuda`
with the compiled Rust core. This is the machine of 2026-12-20.

### Source and core

NEW was exported with `git archive` into `~/bench_20261221/NEW`. We built a private Rust core from it with `maturin`
(core interface version 2) and installed it in `NEW/site`, apart from the shared environment. The SHA-256 of the
library starts `840cb0433a606dc0`. Before the runs we confirmed that `copperway` and `pcbroute_core` came from `NEW`.
The private copy of `rust/pcbroute-core/Cargo.toml` lost its `license-file` line, because maturin refuses a file
outside the crate. The shared tree is unchanged.

## Summary

Measured:

- **All 43 boards of `s40l` now give a result.** On 2026-12-20, 11 gave none: 8 locked-copper boards, 2 killed for
  memory and 1 that did not finish in 900 seconds.
- **Locked copper is kept.** On all 8 formerly locked boards, `kept_copper.changed` is empty: each locked track and
  via is at the same place after the run.
- **The stages after the search take half the time**: 694 s against 1376 s over the 32 boards that gave a result
  on both commits.
- **Completion on `s40l`:** 27 of 43 boards connected (26 on the old commit), 22 routing-clean (20), 5 strict passes
  (5).
- **The `zynq-som-pinguz` loss is gone:** 79 open connections (125 on the old commit, 89 on `d386716`). One
  board got worse: `antmicro-m2-pcie-adapter` went from 0 to 4 open connections.
- **Held-out set:** 24 of 25 boards gave a result and 1 crashed (`stm32-quadcopter`, a `ValueError`). 10 of 25 boards
  are fully connected and 7 are connected with no routing error, against 10 clean on 2026-11-30.
- **Baseline, seeds 0 and 1:** 8 of 28 runs fully connected. 7 of 28 gave no result, mostly because placement used the
  300-second budget.

## s40l: headline numbers

"Routing-clean" is as in the note of 2026-12-20: connected, no KiCad routing error, and no fab violation from the
routing. Faults of the input board do not count.

| Measure | old `7f7de94` | NEW `c9dc387` |
|---|---|---|
| Runs | 43 | 43 |
| Runs with a report | 32 | 43 |
| Refused: locked copper | 8 | 0 |
| Killed: out of memory | 2 | 0 |
| No result within the limit | 1 (900 s) | 0 (2400 s) |
| Fully connected | 26 | 27 |
| Routing-clean | 20 | 22 |
| Strict pass | 5 | 5 |
| Wall time, all 43 runs | 6186 s | 6981 s |
| Open connections, 32 boards with a report on both | 667 | 629 |
| Routing errors, same 32 boards | 292 | 293 |
| Vias, same 32 boards | 4286 | 4371 |
| Track length, same 32 boards | 60284 mm | 58878 mm |
| Wall time, same 32 boards | 4037 s | 3584 s |
| Time after the search, same 32 boards | 1376 s | 694 s |

The open connections of `classic-repair-toolbox` (499 on both commits) weigh on the sums of open connections. The wall
time for all 43 runs grows because the 11 boards that had no result now run to the end: the 8 formerly locked boards
(2 to 3 s then, 19 to 539 s now), `quiver-main`, `zynq-sdr-dongle` and `hw-pdnode-600-pro-pdnode-mini-100`.

"Time after the search" is `write` plus `verify_and_score` in `timing_s` of the report: the writing, the KiCad DRC, the
fab check and the scoring. The five strict passes are the same boards on both commits (`c5vrx-c5vrx-jack-diy`,
`clearbell-clearbell-v0-2-innen`, `fake-parallel-printer`, `hardware-gatedriver`, `pmw3360-breakout`). Most strict
failures come from the designer's own board.

## s40l: results for each board

Each cell shows `old / NEW`. A single value means the same value on both. Bold marks a change. "none" is a run that gave
no report: a refusal, a kill or a timeout. Open connections are KiCad's count. The wall time includes the DRC, the fab
check and the scoring after the 300-second search. The last column is the time after the search.

| Board | Layers | Open | Routing errors | Strict | Vias | Length (mm) | Wall (s) | After search (s) |
|---|---|---|---|---|---|---|---|---|
| am32-esc-development-board | 4 | 0 | 0 | fail | 136 | 1041 | 175 / 55 | 137 / 30 |
| anthracite-anthracite-top | 4 | 0 | 1 | fail | 111 | 2536 | 70 / 48 | 42 / 23 |
| antmicro-lpddr4-testbed | 6 | 0 | 0 | fail | 175 | 873 | 93 / 88 | 23 / 20 |
| antmicro-m2-pcie-adapter | 4 | 0 / **4** | 1 | fail | 84 / **79** | 909 / **828** | 261 / 262 | 9 / 8 |
| awg-dho8-900-awg | 4 | 0 | 0 | fail | 203 / **206** | 1799 / **1814** | 54 / 67 | 13 / 10 |
| bitaxe-ultra | 4 | 0 | 0 | fail | 186 | 1688 | 38 / 32 | 15 / 10 |
| bread-modular-4mix | 4 | none / **1** | none / **0** | none / **fail** | none / **123** | none / **2718** | refused / 32 | none / 9 |
| buspirate5-rev10 | 4 | 1 | 0 | fail | 379 | 3173 | 313 / 234 | 106 / 34 |
| butterstick | 8 | none / **298** | none / **0** | none / **fail** | none / **494** | none / **4149** | refused / 390 | none / 79 |
| c5vrx-c5vrx-jack-diy | 2 | 0 | 0 | pass | 4 | 255 | 9 / 8 | 3 / 2 |
| classic-repair-toolbox | 2 | 499 | 0 | fail | 11 / **8** | 8192 / **6659** | 770 / 797 | 424 / 183 |
| clearbell-clearbell-v0-2-innen | 4 | 0 | 0 | pass | 57 | 506 | 37 / 27 | 14 / 9 |
| cm4-baseboard | 6 | none / **43** | none / **0** | none / **fail** | none / **925** | none / **8268** | refused / 539 | none / 187 |
| ecu | 4 | 0 | 0 | fail | 40 | 574 | 13 / 12 | 4 / 4 |
| eurorack-pmod | 6 | 0 | 0 | fail | 259 | 3081 | 158 / 140 | 39 / 25 |
| faderbuddy | 2 | 0 | 0 | fail | 29 | 535 | 28 / 26 | 4 / 3 |
| fake-parallel-printer | 4 | 0 | 0 | pass | 46 | 1104 | 29 / 28 | 4 / 4 |
| funbox-v3 | 2 | 0 | 4 | fail | 14 | 1962 | 25 / 22 | 11 / 8 |
| hardware-gatedriver | 6 | 0 | 0 | pass | 178 | 3302 | 44 / 40 | 17 / 13 |
| hw-pdnode-600-pro-pdnode-mini-100 | 6 | none / **1** | none / **0** | none / **fail** | none / **713** | none / **8946** | 900 (limit) / 603 | none / 253 |
| i3cblaster | 2 | 0 | 0 | fail | 15 | 206 | 9 / 10 | 3 / 3 |
| imac-g3-ivad-board-init | 2 | none / **0** | none / **0** | none / **fail** | none / **50** | none / **1489** | refused / 19 | none / 6 |
| imu-array-sensor | 6 | 0 | 80 / **81** | fail | 403 | 1369 | 194 / 178 | 67 / 53 |
| kicad-keyboard-tutorial | 2 | none / **0** | none / **0** | none / **fail** | none / **69** | none / **4845** | refused / 56 | none / 19 |
| logicanalyzer-v1 | 2 | 0 | 0 | fail | 11 | 1176 | 15 / 15 | 5 / 5 |
| machdyne-werkzeug | 2 | 0 | 0 | fail | 57 | 1167 | 59 / 55 | 7 / 5 |
| mushak-micromouse | 2 | 0 | 0 | fail | 123 | 1304 | 91 / 73 | 25 / 12 |
| nodepilot | 2 | 0 | 0 | fail | 0 | 682 | 19 / 12 | 13 / 7 |
| oshw-recamera-series-recamera-2002-poe-board | 4 | 0 | 0 | fail | 79 / **78** | 464 / **474** | 29 / 28 | 15 / 10 |
| ottercast-audio-v2 | 4 | none / **35** | none / **12** | none / **fail** | none / **241** | none / **1916** | refused / 330 | none / 25 |
| pico-ice-rev3 | 4 | 17 / **15** | 0 | fail | 215 / **212** | 2086 / **2075** | 289 / 284 | 21 / 14 |
| pillzmod | 2 | 0 | 1 | fail | 52 | 3727 | 42 / 36 | 16 / 11 |
| pmw3360-breakout | 2 | 0 | 0 | pass | 11 | 263 | 8 / 8 | 3 / 2 |
| pocketmage-v36-keyboard | 4 | none / **43** | none / **17** | none / **fail** | none / **261** | none / **3661** | refused / 351 | none / 59 |
| quiver-main | 6 | none / **2** | none / **1** | none / **fail** | none / **412** | none / **13212** | killed 698 / 542 | none / 215 |
| sra-dev-board | 2 | 0 | 2 | fail | 140 | 4137 | 70 / 51 | 27 / 19 |
| stereo-hat | 2 | 0 | 0 | fail | 28 | 965 | 42 / 34 | 13 / 9 |
| tanen | 2 | 0 | 0 | fail | 3 | 333 | 11 / 9 | 5 / 4 |
| twistedfields-rp2040-base | 4 | 24 / **30** | 3 / **2** | fail | 437 / **429** | 5595 / **5326** | 348 / 331 | 40 / 23 |
| twistedfields-rp2040-debugger | 4 | 1 | 0 | fail | 72 | 914 | 127 / 122 | 14 / 10 |
| ukmarsbot-mainboard | 2 | none / **1** | none / **1** | none / **fail** | none / **15** | none / **1573** | refused / 158 | none / 12 |
| zynq-sdr-dongle | 6 | none / **381** | none / **622** | none / **fail** | none / **213** | none / **1479** | killed 529 / 376 | none / 69 |
| zynq-som-pinguz | 8 | 125 / **79** | 200 / **201** | fail | 728 / **830** | 4367 / **4831** | 566 / 448 | 237 / 121 |

### Differences

| Board | Change | Assessment |
|---|---|---|
| `zynq-som-pinguz` | 125 -> 79 open connections, 728 -> 830 vias, 566 -> 448 s | Better. The grid pitch is back at 0.026 mm. One run. Earlier repeats on this board vary by a few connections |
| `antmicro-m2-pcie-adapter` | 0 -> 4 open connections | Worse. The pitch changed from 0.041 to 0.043 mm (back to the pitch of `d386716`). That commit gave 8, 10 and 8 open connections. One run, no repeats |
| `twistedfields-rp2040-base` | 24 -> 30 open | The pitch did not change. A search that stops on time depends on the speed of the machine. We think this is noise, but we did not repeat it |
| `pico-ice-rev3` | 17 -> 15 open | Noise level, same cause |
| `awg-dho8-900-awg`, `oshw-recamera-series-recamera-2002-poe-board` | Pitch changed (0.038 -> 0.05 mm and 0.025 -> 0.032 mm), a few vias and tracks differ, both still connected | Small |
| `hw-pdnode-600-pro-pdnode-mini-100` | No result -> 1 open connection in 603 s | 253 s after the search. The old limit of 900 s was too short for it |
| `quiver-main` | Killed -> 2 open connections, 1 routing error | 215 s after the search |
| `zynq-sdr-dongle` | Killed -> 381 open connections, 622 routing errors | Gives a result, but the routing is poor: a search problem |
| `am32-esc-development-board` | 175 -> 55 s | The stages after the search took 30 s, not 137 s |
| `buspirate5-rev10` | 313 -> 234 s | The stages after the search took 34 s, not 106 s |

The pitch in the report is the same on both commits for every board except four: `antmicro-m2-pcie-adapter`,
`awg-dho8-900-awg`, the recamera board and `zynq-som-pinguz`. The fifth board that the
[pitch note](POST_SEARCH_MEMORY_AND_ZYNQ_SOM.md) names, `hw-pdnode-600-pro-pdnode-mini-100`, had no old report.

### Formerly locked boards

The router kept the locked tracks and vias and routed around them. `kept_copper.changed` in `report.json` is empty on
all 8 boards.

| Board | Kept tracks | Kept vias | Changed | Open connections | Routing errors | Wall (s) |
|---|---|---|---|---|---|---|
| bread-modular-4mix | 0 | 1 | none | 1 | 0 | 32 |
| butterstick | 0 | 102 | none | 298 | 0 | 390 |
| cm4-baseboard | 2 | 0 | none | 43 | 0 | 539 |
| imac-g3-ivad-board-init | 4 | 0 | none | 0 | 0 | 19 |
| kicad-keyboard-tutorial | 123 | 0 | none | 0 | 0 | 56 |
| ottercast-audio-v2 | 189 | 11 | none | 35 | 12 | 330 |
| pocketmage-v36-keyboard | 33 | 0 | none | 43 | 17 | 351 |
| ukmarsbot-mainboard | 7 | 6 | none | 1 | 1 | 158 |

The 2026-12-20 runs on unlocked copies of these boards gave, for the old and the new commit of that day,
`bread-modular-4mix` 1 / 1, `butterstick` 303 / 302, `cm4-baseboard` 54 / 12, `imac-g3-ivad-board-init` 0 / 0,
`ottercast-audio-v2` 39 / 39 and `ukmarsbot-mainboard` 0 / 1 open connections. This is not a like-for-like comparison:
the kept copper changes the problem. Five boards are close to their unlocked copies (`bread-modular-4mix`,
`butterstick`, `imac-g3-ivad-board-init`, `ukmarsbot-mainboard`, `ottercast-audio-v2`). `cm4-baseboard` has 43 open
connections with two kept tracks, against 12 on the unlocked copy. `ottercast-audio-v2` has 12 routing errors, against 2
on the unlocked copy. We did not look at why. `kicad-keyboard-tutorial` and `pocketmage-v36-keyboard` ran, which the
unlocked copies of 2026-12-20 could not do, because their tracks sit in a locked group.

## Held-out set

The set is the 25 boards that the M10 report names, scored once on 2026-11-30 (rt18 code, 300 seconds). We used the same
call and budget as for `s40l`. This is the second scoring of the set. **Four of its boards were used in the net class
comparison of 14 and 15 December and are no longer unseen:** `olimex-rp2350-pico2-xxl`, `piantor-left`,
`sparkfun-hstx-dvi` and `torvalds-1590a-compressor`. We report them apart. The counts without them are for the 21
boards that are still unseen.

The column "2026-11-30" is from the M10 report. Its "clean" means fully routed and DRC-clean, as the check was then. The
checks have changed since, so a change from "clean" is not always a change of the routing.

### Unseen boards (21)

| Board | Layers | 2026-11-30 | 2026-12-21 | Strict | Vias | Wall (s) |
|---|---|---|---|---|---|---|
| antmicro-poe-usbc-pd | 4 | 3 open | 2 open, 0 errors | fail | 237 | 230 |
| antmicro-sodimm-ddr5-tester | 12 | no result | 499 open, 0 errors | fail | 807 | 1591 |
| anyshake-explorer | 2 | 1 open | 1 open, 0 errors | fail | 285 | 108 |
| axxsolder | 2 | 4 open, 6 errors | 0 open, 0 errors | fail | 162 | 61 |
| corne-cherry-hotswap | 2 | 26 open | 34 open, 0 errors | fail | 364 | 354 |
| cynthion | 6 | 17 open | 18 open, 0 errors | fail | 604 | 383 |
| glasgow-revc3 | 4 | 499 open | 499 open, 0 errors | fail | 0 | 160 |
| libresolar-uext-esp32-c3 | 2 | clean | 0 open, 0 errors | fail | 14 | 15 |
| librevna | 6 | 7 open | 6 open, 0 errors | fail | 806 | 526 |
| machdyne-blaustahl | 2 | clean | 0 open, 0 errors | fail | 52 | 17 |
| machdyne-kolsch | 4 | 12 open | 22 open, 0 errors | fail | 511 | 327 |
| machdyne-sechzig-mx2 | 6 | 18 open | 12 open, 0 errors | fail | 342 | 316 |
| moteus-x1 | 6 | 16 open | 16 open, 12 errors, 1 fab | fail | 263 | 304 |
| olimex-gatemate-a1-evb | 4 | 182 open | 128 open, 1 errors | fail | 561 | 421 |
| opentendo-motherboard | 2 | clean | 1 open, 4 errors | fail | 248 | 138 |
| rootthecause-dcdc | 4 | 10 open | 4 open, 0 errors | fail | 130 | 196 |
| sparkfun-ideal-diode | 2 | clean | 0 open, 1 errors | fail | 3 | 8 |
| starlighteye | 4 | clean | 0 open, 0 errors | fail | 124 | 41 |
| stm32-quadcopter | 4 | clean | crash (ValueError) | - | - | 16 |
| tesla-m3du-logic | 4 | over budget (round 0 took 295 s) | 0 open, 0 errors | fail | 586 | 522 |
| twistedfields-driver-module | 4 | clean | 0 open, 3 errors | fail | 89 | 23 |

### Boards used in the 14 and 15 December comparison (4)

| Board | Layers | 2026-11-30 | 2026-12-21 | Strict | Vias | Wall (s) |
|---|---|---|---|---|---|---|
| olimex-rp2350-pico2-xxl | 4 | 38 open | 44 open, 0 errors | fail | 152 | 308 |
| piantor-left | 2 | clean | 0 open, 0 errors | fail | 20 | 39 |
| sparkfun-hstx-dvi | 4 | clean | 0 open, 48 errors | fail | 42 | 26 |
| torvalds-1590a-compressor | 2 | clean | 0 open, 0 errors | pass | 14 | 13 |

### Counts

| Measure | 2026-11-30 | 2026-12-21 |
|---|---|---|
| Boards with a result | 24 of 25 | 24 of 25 |
| Fully connected (no open connection), all 25 | not reported | 10 |
| Clean, all 25 | 10 | 7 (connected, no routing error, no fab violation from the routing) |
| Clean, 21 unseen boards | 7 | 5 |
| Clean, 4 used boards | 3 | 2 |
| Strict pass | not reported | 1 (`torvalds-1590a-compressor`) |

Measured changes:

- Better: `axxsolder` (4 open and 6 errors to clean), `tesla-m3du-logic` (no result in the budget to connected, 0 errors,
  522 s), `rootthecause-dcdc` 10 to 4, `olimex-gatemate-a1-evb` 182 to 128, `machdyne-sechzig-mx2` 18 to 12.
- Worse: `stm32-quadcopter` (crash), `sparkfun-hstx-dvi` (48 errors), `opentendo-motherboard` (1 open, 4 errors),
  `twistedfields-driver-module` (3 errors), `sparkfun-ideal-diode` (1 error), `machdyne-kolsch` 12 to 22,
  `corne-cherry-hotswap` 26 to 34.
- `antmicro-sodimm-ddr5-tester` (12 layers) now gives a result: 499 open connections after 1591 s (354 s after the
  search). It had none on 2026-11-30. `glasgow-revc3` is as before: 499 open, 0 vias.
- `stm32-quadcopter` stops in `thermal_spokes` (`copperway/router/route.py`, line 2054) with
  `ValueError: 'PWR.Cu' is not in list`: a copper layer name that the board stack lacks. We ran the board on
  `7f7de94` and on `d386716` as well. It stops the same way on both.
- `sparkfun-hstx-dvi`, `twistedfields-driver-module` and `opentendo-motherboard` gave the same routing errors on
  `7f7de94` and on `d386716` (48 `annular_width` and `via_diameter`, 3 and 4 `via_dangling`). So they do not come from
  the net class changes or from this commit.

Inferences: the routing errors of these three boards, which were "clean" on 2026-11-30, probably come from a check that
reports more than the one of that day (`via_dangling` and the via size checks). We did not test this. The value 499
appears on three boards (`antmicro-sodimm-ddr5-tester`, `glasgow-revc3` and, in `s40l`, `classic-repair-toolbox`). We
did not check whether it is a limit of the count.

## Schematic-with-frame baseline

The baseline of the [assessment](../ASSESSMENT.md) is the "v5 baseline" of 2026-12-06: 14 development boards, 4 seeds,
`fixed` variant (the frame holds the connectors, holes, LEDs and the designer's ICs; the placer places the rest), 300 s.
11 of the 56 runs came out fully connected.

We ran seeds 0 and 1: 28 of the 56 runs. The full set would take about 5 hours here (placement alone takes 100 to
415 s on the large boards). That is more than the 4 hours that the plan allowed. The 28 runs took 2.1 hours.

### Results

Unconnected items for seed 0 / seed 1. "2026-12-06" is the table of the M9 report. The right columns are the seconds of
placement and of the whole run. A placement time of 0 means that the run gave no result.

| Board | 2026-12-06 | 2026-12-21 | Placement (s) | Run (s) |
|---|---|---|---|---|
| machdyne-werkzeug | 0 / 0 | 0 / 1 | 25 / 25 | 247 / 292 |
| pmw3360-breakout | 0 / 0 | 0 / 0 | 20 / 20 | 28 / 28 |
| stereo-hat | 0 / 1 | 0 / 0 | 32 / 34 | 140 / 136 |
| antmicro-m2-pcie-adapter | 8 / 4 | 5 / 6 | 25 / 24 | 284 / 284 |
| eurorack-pmod | 4 / 5 | no result: missing footprints / no result: missing footprints | 0 / 0 | 141 / 140 |
| am32-esc-development-board | 9 / 5 | 0 / 0 | 105 / 92 | 309 / 288 |
| twistedfields-rp2040-debugger | 6 / 9 | 1 / 0 | 27 / 26 | 272 / 291 |
| bitaxe-ultra | 8 / 8 | no result: placement DRC / 4 | 0 / 273 | 299 / 315 |
| mushak-micromouse | 22 / 20 | 20 / 22 | 47 / 47 | 309 / 306 |
| twistedfields-rp2040-base | 40 / 57 | no result: budget used by placement / 351 | 0 / 275 | 418 / 324 |
| ottercast-audio-v2 | 49 / 59 | 180 / 199 | 141 / 143 | 333 / 334 |
| pico-ice-rev3 | 43 / 60 | 68 / 66 | 65 / 62 | 313 / 315 |
| pocketmage-v36-keyboard | 79 / 78 | no result: budget used by placement / 300 | 0 / 297 | 303 / 327 |
| cm4-baseboard | 136 / 121 | no result: budget used by placement / no result: budget used by placement | 0 / 0 | 357 / 397 |

| Measure (seeds 0 and 1) | 2026-12-06 | 2026-12-21 |
|---|---|---|
| Fully connected runs | 5 of 28 | 8 of 28 |
| Runs with no result | not reported | 7 of 28 |
| Router-clean runs | not reported for these seeds | 6 of 28 |
| Board-clean runs | not reported for these seeds | 5 of 28 |
| Strict pass | not run | 2 of 28 (`pmw3360-breakout`, both seeds) |

The count of 5 for 2026-12-06 comes from the table of that note: `machdyne-werkzeug` 2, `pmw3360-breakout` 2 and
`stereo-hat` 1 of seeds 0 and 1. The count for all 4 seeds is 11 of 56.

### What this shows

Measured:

- **7 of 28 runs have no result.** In 4 of them the placement used the budget before the routing started (the log says
  "The time budget expired before routing could start"): `twistedfields-rp2040-base` seed 0, `pocketmage-v36-keyboard`
  seed 0 and `cm4-baseboard` both seeds. `bitaxe-ultra` seed 0 stopped on a placement DRC error
  (`solder_mask_bridge`). `eurorack-pmod` fails in both seeds with "Missing footprints: H1, H2" (see [Placement follow-ups](#placement-follow-ups)).
- **The 300 seconds cover the placement and the routing.** On the large boards the placement takes 140 to 415 s, so the
  router gets little or no time. `ottercast-audio-v2`, `pocketmage-v36-keyboard` and `twistedfields-rp2040-base` end
  with 180 to 351 unconnected items, against 40 to 79 on 2026-12-06. We do not know the budget rule of the baseline of
  2026-12-06 (its router was frozen on another machine), so the two columns do not compare like with like on these
  boards.
- **Small boards got better.** `am32-esc-development-board` went from 9 / 5 to 0 / 0 unconnected, and
  `twistedfields-rp2040-debugger` from 6 / 9 to 1 / 0. `am32` has 3 routing errors in both seeds (16 to 26 on
  2026-12-06). The other small boards are as before.
- **The result still depends on the seed.** `machdyne-werkzeug` is connected for seed 0 and has 1 open connection for
  seed 1.

Inference: with the 300-second total, a fair comparison for the large boards needs a budget for the router apart from
the placement, or a longer total. We did not test this. These 28 runs do not change the "11 of 56" baseline: the runs
are fewer, and the budget is not the same as then.

## Placement follow-ups

We looked at the seven runs without a result, on the laptop (CPU), with the staged inputs of the baseline.

- **`eurorack-pmod`, "Missing footprints: H1, H2".** Measured: the symbols `H1` and `H2` have an empty Footprint field in
  the schematic. The frame board holds the two mounting holes (`MountingHole_2.2mm_M2_Pad_Via`) inside its outline. The
  placer already keeps such a frame part as drawn, and it blocks its courtyard. But `auto` still counted the symbol
  as a missing footprint and stopped. Fix: a symbol with an empty footprint field is no error when the frame holds a
  placed part with the same reference. The placer lists it as `frame_kept` in `placement.json`. A symbol with no part
  in the frame is still an error, and the message now says what to do (set the Footprint field, or place the part in
  the frame). We chose this over "use the library footprint" because the designer's own hole is the better source:
  its position, size and pad are already right. A placement run on the laptop with the fix gave no missing footprint
  and no blocking DRC error. The 2 runs still need a run on the test laptop to see the routing result.
- **`bitaxe-ultra`, placement DRC.** The two failed attempts of seed 0 have two different causes, both in frame
  items that the placer did not guard well. In `framed_s1`, the text "204" (2 mm, mirrored, on `B.Cu`) of the frame
  came within 0.134 mm of pad 2 of `C20` (rule 0.1524 mm): the placer reserved 2.0 mm of height for the text, but the ink
  reaches 2.5 mm. In `framed_s1.6`, a hidden `LOGO` value on `B.Mask` in the frame's logo footprint bridged pad 1 of
  `C21`: KiCad counts hidden text on a mask layer as an opening, and the placer ignored the text of frame footprints.
  Fix: text on copper or mask reserves 1.25 times its height, and text on a mask layer in a frame footprint (hidden or
  not) becomes a keep-out. Inferred, not run to the end: the new keep-outs cover both pad positions of the failed
  boards. A full placement of seed 0 on the laptop did not reproduce the error: it ended with no blocking error
  (the placement differs from the GPU host). We did not re-run the placement on the test laptop.
- **Where placement spends its time.** We profiled `twistedfields-rp2040-base` (321 parts, 75 in the frame) on the
  CPU with a limit of 240 s for the optional iterations. The limit does not help here: 97 % of the 2900 s of the
  profiled run (the laptop was busy with other jobs) went to one call of `Problem.legalize`, in the numpy screening of
  `_spots`, the spiral search for a free spot. The optional iterations stop at the limit, but legalisation always runs
  to the end. A part that fits nowhere scans the whole board several times (band, quarter turns, other side, each
  halving of the escape room), and `legalize` repeats the whole pass up to 4 times. Fix: the screening now tests only
  the ring points that are inside the outline, against the parts on the same side. The result is identical (checked
  on a synthetic board of 400 parts, and by a test). A full scan of the board is 3 to 3.6 times faster, and
  `legalize` is 1.75 times faster on the synthetic boards (4.2 s to 2.4 s for 400 parts). We did not measure the gain
  on the real boards: a full run on the laptop takes 45 minutes or more. The next step is to avoid the repeated full
  scans of a part that cannot fit (cache the failure per pose, or bound the search by the free area).
- **Legalisation speed, second step.** The search now does three things, and the result is the same. First, it tests
  the nearest parts first and drops each ring point as soon as one courtyard hits it. Second, from a radius of 2 mm it
  builds a grid of 0.5 mm cells over the allowed positions of the part. A cell is blocked when one courtyard of the
  same side covers it whole. A ring with no cell that can hold a passing point is skipped, and a point inside a
  blocked cell is dropped before the exact tests. A part that fits nowhere on a full board now ends at once. Third,
  the skipped rings keep their exact radius. The margins are 1e-6 mm and the snap of 0.05 mm, so no passing point is
  lost. `tests/test_legalize_pinned.py` pins the final positions of four synthetic boards (400 parts, parts that fit
  nowhere, both sides, cut-outs). The hashes come from the code before the change. We also compared 18 more random
  boards and the real captured state below: all results are identical. Times for `Problem.legalize` alone, on the laptop
  (CPU), which another agent was using at the same time, so read them as rough:

  | Board | Before | After |
  | --- | --- | --- |
  | 400 parts, 150 x 110 mm (synthetic) | 39 s | 1.2 s |
  | 800 parts, 210 x 150 mm (synthetic) | 311 s | 7.5 s |
  | `twistedfields-rp2040-base`, 321 parts (state at the start of the last `legalize`, 84 parts fit nowhere) | 295 s CPU (3270 s wall) | 37 s CPU (38 s wall) |

  The wall time of the "before" run on the real board was long because the laptop was busy: the CPU time is the
  better figure, and it may be too low for a loaded machine. The remaining time on that board goes to the exact tests
  of the candidate spots (`_free`, about half) and to the screening of ring points that lie in open areas. We did not
  run the whole placement again, so the effect on the total of a run is not measured.
- **Budget rule for `auto` on a schematic.** Before: the optional placement iterations stopped when a third of the time
  left (up to 30 s) remained. With 300 s this allowed about 270 s of placement. Now: they stop at 40 % of the time left
  at the start of an attempt, at most 600 s, and still keep a third of the time left (up to 30 s) for a route.
  For 300 s this is 120 s, for the default 30 minutes it is 600 s. If this limit stops the iterations
  (`placement_limited`), the router gets all the time that is left. The rule bounds the iterations only. Legalisation
  always finishes, so a board like `cm4-baseboard` can still use more than the share until the legalisation speed
  improves. We did not run the baseline again with this rule: the effect on the result is not measured.
  See [REFERENCE](../REFERENCE.md#commands) and the [user guide](../USER_GUIDE.md).

## What the data shows and does not show

The data shows:

- The three limits of 2026-12-20 are fixed on the boards that we tested: no refusal, no kill, and `zynq-som-pinguz`
  is back at its old level.
- The time after the search is half of what it was on the 32 common boards, and the slowest board
  (`hw-pdnode-600-pro-pdnode-mini-100`) now ends in 603 s.
- The router keeps the locked copper unchanged on all 8 boards that have it.

The data does not show:

- A general success rate. The `s40l` boards are development boards, and the held-out set has been scored twice.
- The peak memory. We did not measure it in this run. The earlier note measured 7.2 GB for `quiver-main`.
- Anything about the 2 seeds that we did not run, or about repeats. All the values above are single runs.
- A cause for the changes on `antmicro-m2-pcie-adapter`, `twistedfields-rp2040-base` and `pico-ice-rev3`. We think
  the pitch explains the first and the machine speed the other two.

## Follow-up fixes

We fixed three of the held-out problems after the runs. We checked each fix on the saved input board on a CPU, with a
40-second search budget, KiCad 10.0.6 and `--keep-tracks locked`. These are not GPU runs and not the 300-second
budget of the benchmark. The counts of the benchmark stay as measured.

- **`stm32-quadcopter` crash.** The board names its inner layers: `In1.Cu` is "GND.Cu" and `In2.Cu` is "PWR.Cu". KiCad
  writes these user names in its reports, and `thermal_spokes` looked them up in the list of canonical names. The board
  loader now keeps the map (`Board.layer_alias`) and `Board.copper_layer` translates a name from a report. The
  board now runs to the end and `thermal_spokes` adds 2 spokes. Test: `tests/test_layer_names.py`.
- **`sparkfun-hstx-dvi` via errors.** The router did not make the faulty vias. The input board has 58 vias of 0.45 mm,
  while its own minimum is 0.5 mm (ring minimum 0.1 mm). The router keeps the stitching vias of the input and wrote 24
  of them unchanged, so KiCad gave 2 errors each (`via_diameter`, `annular_width`). The router now writes a kept via
  at the board minimums (`_stitching_vias`, `write`), and treats it at that size in the grid. The run now gives 0
  routing errors. The input board still breaks its own rule: we only avoid copying that fault.
- **`via_dangling` on `opentendo-motherboard` and `twistedfields-driver-module`.** KiCad reported kept vias of the
  input as dangling. In `twistedfields-driver-module` they stand in the exposed pad of a power part, and a track of the
  input joined them to the other side. The router removes that track and kept the via. The DRC check after the write
  only removed vias that were open, not dangling. It now also removes a kept via that is dangling (`loose_kept_vias`).
  A dangling via joins nothing, so this cannot open a connection. Both boards now give 0 `via_dangling` and 0 routing
  errors on the CPU run. (`opentendo-motherboard` has 307 open connections there, because 40 seconds are too short to
  route it.)

What we did not verify: the effect on the 300-second GPU runs. To confirm, run the four boards again on the test laptop with the
call of this note and compare the `routing_by_type` of the reports.

### Common small faults (2026-12-22)

We looked for the cause of the faults that several boards share. The runs below are CPU runs on a laptop, not GPU
benchmark runs. The counts of the benchmark stay as measured.

- **`glasgow-revc3`: 784 of 798 connections had no way.** The board has a keep-out ring along its edge. KiCad writes the
  hole of a zone as a second `(polygon ...)` item after the outline. The board loader read only the outline, so the
  ring became a keep-out of the whole board on both outer layers. The loader now reads the holes of keep-outs and
  pours (`_zone_outline`). Before the fix, no cell of the outer layers was free. After it, 58 % of `F.Cu` and 74 % of
  `B.Cu` are free. A CPU run then settled 159 of 800 connections before its time limit, against 14. We have no
  complete route yet. In the corpus, 12 boards have a zone with a hole, and in 3 of them it is a keep-out. Test:
  `tests/test_zone_holes.py`.
- **Runs that stopped with time left** (`antmicro-poe-usbc-pd`, `rootthecause-dcdc`). More tries cannot help here: the
  open connections had no way past the fixed obstacles, even on an empty board. Two obstacles were larger than they are
  in KiCad:
  - `rootthecause-dcdc` has a custom rule of 0.6 mm for `-HV_in` on the inner layers. The router applied it to the pads
    on `B.Cu` too, which closed the pins of `U10` (0.65 mm pitch). A rule for inner layers only now leaves the
    clearance to SMD pads as it was (`Rules.net_smd_clr`). Tracks and vias keep the larger clearance on every layer.
  - `antmicro-poe-usbc-pd` has text on `F.Cu`. The router estimates the length of a text, and the estimate ran over both
    pads of `R74`. Where the wide estimate reaches a pad and the plain one does not, the router now takes the plain one.

  A CPU run of `rootthecause-dcdc` with the fixes has 0 open connections in KiCad and 0 routing errors (the benchmark had
  4 open). We have no complete run of `antmicro-poe-usbc-pd`.

  Test: `tests/test_rule_reach.py`.
- **`hole_clearance` errors** (`imu-array-sensor` 81, `zynq-som-pinguz` 199 or more, `ottercast-audio-v2` 11,
  `zynq-sdr-dongle` 9). They are the router's fault. The grid keeps other nets away from the design's vias in exposed
  pads, but it used only the copper clearance. With a small ring, the hole clearance reaches farther. On
  `imu-array-sensor` the vias are 0.35 / 0.2 mm, the clearance is 0.1 mm and the hole clearance 0.225 mm. A track could
  come 0.04 mm too near. The grid now keeps the larger of the two. All 106 such vias of `imu-array-sensor` had a legal
  cell inside the hole clearance, and all 163 of `zynq-som-pinguz`. Now none has. The designers' tracks also stand too
  near to vias on `ottercast-audio-v2` (121 places) and `zynq-sdr-dongle` (641), but on `imu-array-sensor` nowhere. We
  have no complete route of these boards with the fix yet. Test: `tests/test_kept_via_holes.py`.
- **`starved_thermal` errors.** KiCad wants two spokes from a pad to its pour. The repair (`thermal_spokes`) adds a
  track from the pad into the pour, and it ran once. It could not help a pad on a pocket: an island of the pour that
  holds no other pad, via or track. KiCad does not count spokes to a pocket. The router now joins a pocket to the other
  copper of the net, most often with one via (`rejoin.pocket_vias`). The two repairs run in turn until neither helps.
  The designer's own `funbox-v3` has 16 of these errors, and `pillzmod` has 2. An error that the input board has at the same
  pad and layer does not count as a routing error.
- **More open connections in KiCad than in the router.** The router counts a connection as done when it has a path.
  The net can still be in pieces on the written board: tracks cut its pour, or a copper shape of the net has no track
  to it (`V_MID` on `bread-modular-4mix`). The router now reads the filled board back, finds the pieces of such a net and
  routes a track between them (`rejoin.jobs`). `report.json` gives the number of new connections in `rejoined`.

  Each repair stays only if KiCad finds no more open connections and no more errors than before. A board without these
  faults gets the same tracks as before. Tests: `tests/test_rejoin.py`.

  We gave the same search result to the old and the new code, on CPU:

  | Board | Old code | New code |
  |---|---|---|
  | `anthracite-anthracite-top` | 1 `starved_thermal` | 0 |
  | `funbox-v3` | 4 `starved_thermal` | 0 |
  | `pillzmod` | 2 `starved_thermal` | 0 |
  | `sra-dev-board` | 2 `starved_thermal` | 0 |
  | `sparkfun-ideal-diode` | 1 `starved_thermal` | 0 |
  | `ukmarsbot-mainboard` | 2 `starved_thermal`, 1 open | 0, 1 open |
  | `bread-modular-4mix` | 1 open | 0 open |

  `pico-ice-rev3`, `machdyne-kolsch`, `machdyne-sechzig-mx2` and `opentendo-motherboard` are not tested with the repair.
  `anyshake-explorer` came out with 0 open connections in a CPU run, but the repair had nothing to do there.

## Next steps that the data supports

1. Done: see [Follow-up fixes](#follow-up-fixes) for the crash of `stm32-quadcopter`, the 48 errors of
   `sparkfun-hstx-dvi` and the `via_dangling` errors.
2. Run the four boards again on the test laptop to confirm the fixes with the 300-second search.
3. Decide the budget rule for the baseline before more placement work: the 300 seconds of `auto` cover the placement.
   Check the `eurorack-pmod` footprint error (H1, H2) and the placement DRC stop of `bitaxe-ultra` at the same time.
4. Repeat `antmicro-m2-pcie-adapter` and `cm4-baseboard` to separate the pitch effect from noise.
5. Run seeds 2 and 3 of the baseline (28 runs, about 2 hours).

## Files

The run folders stay on the test machine in `~/bench_20261221/`: `runs/main` (`s40l`), `runs/heldout`,
`trial-baseline` (the suite output, with `results.jsonl`), `stage-baseline`, `runs/diag_old` (the old commits on four
held-out boards), and the scripts `run_pairs.py`, `verify_all.py` and `collect.py` (copies of the scripts of
`~/bench_20261220`, with the commit names changed).
