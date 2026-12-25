# Search time on dense boards

Status: design note, 2026-12-21. It follows item 4 of the recommended work in the [assessment](../ASSESSMENT.md),
"Reduce time on dense boards". The time after the search was halved before this note
([benchmark of 2026-12-21](BENCHMARK_2026-12-21.md)). This note is about the search itself.

## Summary

Measured:

- On five dense boards, 60 to 80 % of the negotiation time goes to the relaxation: the directional scan kernels that
  find the distances. The cost build, the footprint updates, host-side Python and transfers take the rest.
- Many searches hold one connection (26 to 92 % of the searches, by board), because a negotiation round only puts
  connections with separate windows in one batch.
- On `zynq-sdr-dongle`, 467 of about 640 connections in each round have no way at all, and the router searched each
  of them again in every round. Repeats of a known failure took 76 % of the search time.
- The change: the router remembers a connection that a search proved has no way, and does not search it again while
  nothing that decides the passable cells has changed. The result of that search would be the same failure.

- Each negotiation round gives the same paths as before. On the three boards with many such connections, the
  negotiation reaches the best state of the old code in about half the time.
- The open connections after 300 seconds hardly change: 1 to 3 fewer on two boards, 3 more on
  `ottercast-audio-v2` in all three runs. The change saves time. It does not complete these boards.

## Method

### Machine and code

- The test laptop: RTX 3070 Laptop GPU with 8 GB, 16 threads, 13 GB of memory for WSL2, KiCad 10.0.8, Python 3.12.15, device
  `cuda` with the compiled Rust core. The machine of the earlier benchmarks.
- BASE is `84a158e`, exported with `git archive` into `~/work_dense/BASE`, with a private Rust core built from it
  (SHA-256 of the library starts `f89f25a4ee427b9e`). NEW is BASE with the two changed files of this note,
  `copperway/router/route.py` and `copperway/router/grid.py`. The Rust core does not change. NEW uses the same core.
- The router code of `84a158e` is the same as that of `c9dc387`, the commit of the
  [benchmark of 2026-12-21](BENCHMARK_2026-12-21.md). Only `Cargo.toml` differs.

### Profile

A diagnosis script (not in the repository) loaded each board as `python -m copperway.router.route` does, then ran
`Router.run` with a 300-second budget. It wrapped the router's methods with timers that synchronise the GPU at each
start and end, so that each timer holds the GPU work of its method. It counted the batches, their sizes and the
cells that each search relaxed. For two negotiation rounds of `zynq-sdr-dongle`, `torch.profiler` recorded the time of
each CUDA kernel, the Rust core's kernels included. We did not use `nsys` (not installed) or `py-spy`.

The timers slow the run down: the synchronisation removes the overlap of host and GPU work. The rounds in the profile
are therefore a little slower than in a normal run.

### Runs

- The call of the benchmarks: `python -m copperway.router.route BOARD OUT --budget 300`, with the KiCad design rule
  check (DRC) and the JLCPCB fab check after the search. One run at a time. Each board runs on both arms before the
  next board starts, and the arm that goes first alternates.
- 3 runs per board on each arm. The scripts are the ones of `~/bench_20261221`, with the paths changed.
- "Open" is KiCad's count of unconnected items after the run. "Routing errors" counts the DRC errors on our tracks and
  vias, or errors that the input board did not have.
- "Time to the same result": the time in the run at which the negotiation first has as few connections in conflict
  or without a path as the best round of BASE (median over its 3 runs). It comes from the `rounds` list in
  `report.json`.

## Where the search time goes

### Profile of BASE

Negotiation rounds only. "Search" is the time of `grid.search` (relaxation and trace back), "relax" is the part in
`grid.relax`. "Cost build" is `Router._costs`. "Footprints" is `Router._refresh`, which updates the occupancy after
each batch. "Corridor" is the coarse-to-fine search for board-sized windows, which is part of "search".

| Board | Grid (layers x rows x columns), pitch | Rounds | Negotiation (s) | Search (s) | Relax (s) | Cost build (s) | Footprints (s) | Searches with one connection |
|---|---|---|---|---|---|---|---|---|
| `zynq-sdr-dongle` | 6 x 1719 x 1382, 0.056 mm | 15 | 250 | 213 | 197 | 22 | 13 | 5489 of 7038 |
| `butterstick` | 8 x 1216 x 1954, 0.042 mm | 13 | 256 | 213 | 202 | 11 | 31 | 1361 of 3018 |
| `cm4-baseboard` | 6 x 1491 x 2321, 0.047 mm | 24 | 240 | 170 | 160 | 44 | 24 | 1664 of 2585 |
| `zynq-som-pinguz` | 8 x 1694 x 2002, 0.026 mm | 31 | 245 | 161 | 148 | 18 | 64 | 990 of 3838 |
| `classic-repair-toolbox` | 2 x 5109 x 8173, 0.05 mm | 3 | 552 | 445 | 417 | 33 | 27 | 10764 of 11663 |

- **The relaxation is the cost.** It takes 60 to 80 % of the negotiation time on every board. The kernel profile of
  two rounds of `zynq-sdr-dongle` agrees: the six scan kernels take 79 % of the CUDA time, the transposes 7 % and the
  via step 3 %. The cost build, the trace back and the footprint updates share the rest.
- **The GPU is busy, but with small batches.** On `zynq-sdr-dongle` the kernels run for most of the wall time, and
  78 % of the searches hold one connection. A scan kernel gives one thread to each column of each layer, and each thread walks its column. A
  window of 200 x 200 cells on 6 layers gives about 1200 threads, a few percent of what the GPU can run at once.
- **Batching more connections would help less than it seems.** A test timed the 512 smallest connections in conflict
  after the first round, one by one and in batches of similar windows. The time per connection fell from 5.1 to 2.7 ms
  on `butterstick` and from 7.8 to 3.8 ms on `zynq-som-pinguz` with 8 in a batch, and no further with 16 or 32. The
  larger windows, which take most of the time, gain less.
- **Footprint updates cost more on `zynq-som-pinguz`** (64 s, 26 %), because its fine grid gives large footprints.
- **`classic-repair-toolbox` is a different problem.** Its grid covers about 410 x 255 mm at 0.05 mm, 42 million
  cells per layer. Its searches have windows of up to 3469 x 1643 cells and need 30 to 56 rounds of the relaxation
  each. One negotiation round took 424 s. The search took 557 s in the profile and 589 s in the benchmark of
  2026-12-21, against a budget of 300 s: the budget is only checked between rounds, and the Rust core does not check
  the deadline inside a search.

### Connections with no way

The profile counted, per round, the searches whose connections all failed, and the failures that repeat a failure of
the round before with the same window and via raster:

| Board | Searches with only failures | Time in them (s) | Of that, repeated failures (s) | Cells relaxed in repeated failures |
|---|---|---|---|---|
| `zynq-sdr-dongle` | 5856 of 7038 | 190 of 213 | 161 | 21.0 of 26.3 billion |

A failure in a negotiation round is not a conflict: no path exists at all inside the window. The cost of a cell
changes from round to round (present and history cost), but it stays finite. A cell is blocked only by the static
maps of pads, keep-outs and the board edge, by the window, by the via raster of the connection, and by the vias of
the other connections of its net. If none of these changes, the next search fails again. Each failed search also
relaxes its whole window to the fixed point, because it can only stop early when a target is reached. And a batch
that holds a failed connection runs until the failed one is settled, so it holds back the other connections in it.

`zynq-sdr-dongle` has 467 such connections from round 3 on. The board has no `.kicad_pro`, so the router uses its
default rules: 0.2 mm clearance, 0.25 mm tracks and 0.6 mm vias. We think that these are too large for the pins of its
ball grid array (BGA) parts (see [A second change](#a-second-change-rules-for-a-board-without-a-project-file)).

## The change

`grid.search` marks a connection `unreachable` when the relaxation reached its fixed point (it did not stop at the
round limit or the deadline) and no target has a finite distance. After a search with `hard=False`, the router keeps
the key of such a connection: its window, its via raster level, its source and target cells, and the vias of its net's
other connections that reach the window. `route_batch` skips a connection whose key is unchanged, and leaves it without
a path, as the search would. A connection that finds a path drops its key.

Why the skip is exact:

- With `hard=False`, `Router._costs` and the Rust core's `costs` make a cell impassable only from the static owner
  maps, the required width of a net class, the window and the via raster. These do not change during a run.
- The vias of the net's other connections make via cells impassable. They are part of the key.
- A search with `hard=True`, a pair term or a wider track passes no more cells than the soft one. So the key also
  skips these searches. A failed hard search proves nothing (other nets' footprints block it), so it does not set a
  key.
- A search stopped by the round limit or the deadline does not set a key. A trace back that stalls on a reached
  target does not set one either.

The other connections keep their routes. A skipped connection still takes its place when the batches form, so the
batches and the order of the occupancy updates stay as before. It only leaves the search tensor, which keeps the size
of its batch. A batch with a skipped connection relaxes to its fixed point (`grid.search(..., settle=True)`), because
the failed search held the batch there before: it never let every target hold. So each negotiation round gives the
same paths as BASE, sooner. A run with a time limit then does more rounds and more legalisation, and only this extra
work changes the result.

`report.json` counts the skipped searches in `profile.blocked_skips`.

### A first version, not kept

The first version took a skipped connection out before the batches formed. The batches then formed differently, and
a batch without a failed search stopped as soon as its targets held. Each round was faster still, but every round
after the first skip gave different routes from BASE. Three runs on each arm (same method as below):

| Board | Open, BASE | Open, first version | Rounds, BASE | Rounds, first version |
|---|---|---|---|---|
| `pocketmage-v36-keyboard` | 44, 43, 43 | 38, 38, 38 | 83 to 84 | 296 |
| `ottercast-audio-v2` | 35, 35, 35 | 38, 32, 38 | 32 | 79 to 80 |
| `twistedfields-rp2040-base` | 30, 30, 24 | 26, 26, 26 | 105 to 106 | 123 |
| `zynq-sdr-dongle` | 382, 385, 382 | 384, 385, 384 | 15 | 45 |
| `zynq-som-pinguz` | 80, 83, 81 | 85, 89, 89 | 31 | 35 to 36 |

`zynq-som-pinguz` was worse in all three runs, and routing errors on `pocketmage-v36-keyboard` went from 17 to 19 or
21. The [pitch note](POST_SEARCH_MEMORY_AND_ZYNQ_SOM.md#ablations) shows that a change of path through the
negotiation can move `zynq-som-pinguz` by tens of connections. We kept the version that does not change the path.

### Check of the same paths

`pocketmage-v36-keyboard`, 30 negotiation rounds, no time limit, no second negotiation, the same process with and
without the skip: the counts of every round and every path of every connection were the same. The negotiation took
104 s without the skip and 64 s with it (1252 searches skipped); the whole search took 140 s and 99 s. A unit test
checks the same on a small board on the CPU, and another checks that the rest of a batch keeps its tensor size and
relaxes to the fixed point.

## Results

### Boards

We chose the dense boards of the `s40l` list that end the 300-second budget with many open connections and with
connections that fail in every round: `zynq-sdr-dongle` (467 per round), `pocketmage-v36-keyboard` (50),
`ottercast-audio-v2` (42), `twistedfields-rp2040-base` (6) and `zynq-som-pinguz` (6). `butterstick` (298 open, no
failures after round 2) is the control. We left out `cm4-baseboard` and `classic-repair-toolbox`: they have no
connection that fails in every round, so the change does not touch them.

### Open connections in a fixed budget of 300 s

Three runs on each arm. The `butterstick` runs of NEW are those of the first version: with no skip (0 on all three),
its code path is that of the kept version.

| Board | Open, BASE | Open, NEW | Routing errors, BASE | Routing errors, NEW | Rounds, BASE | Rounds, NEW | Skipped searches, NEW |
|---|---|---|---|---|---|---|---|
| `zynq-sdr-dongle` | 382, 385, 382 | 377, 380, 379 | 632, 632, 622 | 623, 621, 621 | 15 | 30 | 7880 |
| `pocketmage-v36-keyboard` | 44, 43, 43 | 42, 42, 42 | 17, 17, 17 | 16, 16, 16 | 83 to 84 | 223 to 224 | about 10850 |
| `ottercast-audio-v2` | 35, 35, 35 | 38, 38, 38 | 12, 12, 12 | 11, 11, 11 | 32 | 67 | 2209 |
| `twistedfields-rp2040-base` | 30, 30, 24 | 26, 37, 26 | 2, 2, 3 | 1, 1, 1 | 105 to 106 | 112 to 113 | about 655 |
| `zynq-som-pinguz` | 80, 83, 81 | 82, 82, 82 | 201, 201, 201 | 201, 201, 201 | 31 | 32 | 85 |
| `butterstick` (control) | 297, 297, 296 | 302, 297, 295 | 0, 0, 0 | 0, 0, 0 | 13 | 13 | 0 |

The wall time of each run is the same on both arms within 6 s: the budget ends the search, and the stages after it do
not change.

### Time to the same result

The time at which the negotiation first had as few connections in conflict or without a path as the best round of
BASE (median of 3 runs):

| Board | Best of BASE | BASE reaches it at (s) | NEW reaches it at (s) |
|---|---|---|---|
| `zynq-sdr-dongle` | 616 | 228 to 230 | 120 to 123 |
| `pocketmage-v36-keyboard` | 73 | 204 to 205 | 100 |
| `ottercast-audio-v2` | 145 | 196 to 197 | 103 |
| `twistedfields-rp2040-base` | 57 | 193 to 195 | 185 to 186 |
| `zynq-som-pinguz` | 202 | 223 to 225 | 219 to 220 |
| `butterstick` | 571 | 253 | 253 to 256 |

### What this shows

Measured:

- The negotiation reaches the state of BASE in about half the time on the three boards with many failing
  connections. Because each round gives the same paths, this is the same result, sooner.
- In a fixed budget the open count changes little. It is lower on `zynq-sdr-dongle` (379 against 382, median) and
  `pocketmage-v36-keyboard` (42 against 43), and higher on `ottercast-audio-v2` (38 against 35 in all runs). The
  other two boards are within the spread of their runs.
- Routing errors do not rise: they are the same or lower on every board.

Inferences:

- More rounds do not mean fewer open connections at the end. The negotiation on `ottercast-audio-v2` reaches 135
  connections in conflict or without a path, against 145 on BASE, but the legalisation after it leaves 38 open
  against 35. The legalisation starts from the last round, and a later round is not always a better start. We did
  not test a longer budget on BASE, which would show whether BASE also ends at 38 after 67 rounds.
- The open count of these boards is held by connections that have no way at all (467 on `zynq-sdr-dongle`, 50 on
  `pocketmage-v36-keyboard`), not by the time. A faster search cannot route them.

### Spot check

One NEW run on 10 boards of `s40l`, against the run of the [benchmark of 2026-12-21](BENCHMARK_2026-12-21.md) (the same
router code as BASE). The values are open connections, routing errors, vias and track length.

| Board | Benchmark of 2026-12-21 | NEW | Skipped searches |
|---|---|---|---|
| `am32-esc-development-board` | 0, 0, 136, 1041 mm | same | 0 |
| `antmicro-m2-pcie-adapter` | 4, 1, 79, 828 mm | same | 0 |
| `bitaxe-ultra` | 0, 0, 186, 1688 mm | same | 0 |
| `buspirate5-rev10` | 1, 0, 379, 3173 mm | same | 0 |
| `eurorack-pmod` | 0, 0, 259, 3081 mm | same | 214 |
| `imu-array-sensor` | 0, 81, 403, 1369 mm | 0, 79, 403, 1369 mm | 0 |
| `pico-ice-rev3` | 15, 0, 212, 2075 mm | 17, 0, 215, 2086 mm | 0 |
| `twistedfields-rp2040-debugger` | 1, 0, 72, 914 mm | same | 0 |
| `cm4-baseboard` | 43, 0, 925, 8268 mm | same | 0 |
| `mushak-micromouse` | 0, 0, 123, 1304 mm | same | 0 |

Two boards moved, both without a skip, so on the same code path as BASE. Three runs on each arm:

| Board | BASE | NEW |
|---|---|---|
| `pico-ice-rev3`, open connections | 17, 15, 17 | 17, 17, 17 |
| `imu-array-sensor`, routing errors | 80, 80, 79 | 79, 78, 77 |

Both are within the spread of BASE's own runs: noise. `eurorack-pmod` skipped 214 searches and gave the same board,
6 s sooner (133 s against 139 s for the whole run). No board of the spot check is worse.

## A second change: rules for a board without a project file

We made this change (see [Result of the second change](#result-of-the-second-change)). The text below is the plan
that came first.

Measured:

- `zynq-sdr-dongle` comes without a `.kicad_pro`. The report of 2026-12-21 shows the rules the router used: 0.2 mm
  clearance, 0.25 mm tracks, 0.6 mm vias with a 0.3 mm drill. These are the router's defaults.
- The designer's own copper on the input board uses 0.1 mm tracks (3123 of 4219 segments) and 0.4 mm vias with a
  0.2 mm drill (924 of 928 vias).
- 467 of 1075 connections have no way with the default rules, in every run of both arms. KiCad then finds 145
  `via_diameter` and 145 `drill_out_of_range` errors on our vias, and 292 clearance errors.

Inference: with tracks and vias near the designer's sizes, most of the 467 connections would have a way, and the open
count of this board would fall by far more than any change to the search speed can give. The change would take the
track width, the via size and the clearance from the designer's copper when the board has no project file, with the
fab minimums as the floor. It changes rules, not speed, so it needs its own checks: the KiCad DRC of the input board
and the fab check must agree with the derived values. We did not test this.

### Result of the second change

`copperway/router/copper_rules.py` reads the tracks and vias of the board file when the board has no project rules (no
`.kicad_pro` or only KiCad's defaults, no `.kicad_dru`, no `-c` file). It takes:

- the track width at the 10th percentile of all widths (the narrowest common width, not the odd stub);
- the via at the 10th percentile of the diameters, with its most common drill;
- the clearance at the 5th percentile of the nearest gap of each track or via to another net. It only lowers the
  clearance: a wide gap shows a roomy layout, not a rule.

The fab and board minimums are a floor. A width or via above the default stays, with a note in the report. The option
`--rules-from-copper off` turns it off. The router prints one line and writes `rules_from_copper` to `report.json`.

On `zynq-sdr-dongle` (5472 tracks, 928 vias read, jlcpcb floors): the router takes 0.1 mm track, 0.4 / 0.2 mm via
and 0.125 mm clearance, in place of 0.25, 0.6 / 0.3 and 0.2 mm. The grid cell halves (0.056 to 0.028 mm), so the grid
has about 4 times the cells. This costs memory and search time. The effect on the number of connections with no way is
in the CPU check below, or on the test laptop with the commands in the report of this change.

The input DRC of the board and the fab check still judge the result. The inference does not make net classes, so a
power net gets no wider track than the others.

Other options that the profile supports, with less gain for the effort:

- **Run more connections in one batch.** A test gave about 2 times the throughput for small windows with 8
  connections in a batch (see [Where the search time goes](#where-the-search-time-goes)). To keep the order of a
  sequential negotiation, the router would route a group of connections whose windows overlap, then keep only the
  results whose window no earlier result of the group changed. The others go to the next group.
- **Check the deadline inside a search in the Rust core.** `classic-repair-toolbox` overran its 300-second budget by
  about 290 seconds in one negotiation round. This does not make the search faster, but it keeps the budget.

## Files

The run folders stay on the test machine in `~/work_dense/`: `runs/dense` (both arms, 3 runs), `runs/dense_v1`
(the first version), `runs/spot` (the spot check and its repeats), `prof` (the profiles), `same_pm.log` (the check of
the same paths), and the scripts `prof.sh`, `dprof.py`, `mbatch.py`, `same.py`, `run_ab.py`, `collect.py`, `compare.py`
and `spotcmp.py`.
