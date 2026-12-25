# Placement and routability: what the failed runs have in common

Status: design note, 2026-12-21. Work on [research target 1](RESEARCH_TARGETS.md#1-placement-from-a-schematic),
"Placement from a schematic". The two switches of this note, the feedback and one route, did not show value in the
[trial on the GPU test machine](#trial-on-the-gpu-test-machine-2026-12-22). They are removed from the code. The last
main development commit with them is `c931508`. A
[follow-up of 2026-12-22](#follow-up-of-2026-12-22-pair-assignment-and-board-regions) adds two experiments. The
board regions are [on by default](#on-by-default-2026-12-22) since then. The routing
measurements in this note come from a laptop, not from the GPU test machine. Read
[What the data does not show](#what-the-data-does-not-show) before you use a number from this note.

## Question

From a schematic and a frame, 8 of 28 runs of the baseline subset end fully connected
([benchmark of 2026-12-21](BENCHMARK_2026-12-21.md)). The placer does not know if the router can route its layout.
This note asks three questions:

1. What separates a run that fails from a run that connects?
2. Can a measure of the placement, without a route, tell the two apart?
3. Which change gives more connected runs, and does not change the runs on placed boards?

## Summary

Measured:

- **Time, not only placement quality, decides many runs.** In the 28 baseline runs, 7 gave no result and 9 more
  got a route of 131 s or less of the 300 s, because the placement or an unused second attempt took the rest
  ([Where the time goes](#where-the-time-goes)).
- **The second attempt of `auto` is the only feedback from the router today, and it works on small boards.** It
  places again with more room round fine-pitch ICs (`spread` 1.6) and the next seed. It was better than the first
  attempt in 5 of the 6 runs where the first attempt left connections open and the second attempt ended in time
  ([The second attempt](#the-second-attempt)).
- **The failures are of two kinds.** On `machdyne-werkzeug` and `twistedfields-rp2040-debugger`, the open
  connections end on the pins of one fine-pitch IC. On `mushak-micromouse`, they are short local nets between
  small parts that the placer put far apart ([What stays open](#what-stays-open)).
- **No measure of the whole placement separates the boards that fail.** Our placements have more crossings (7 of 8
  boards) and more wire (6 of 8) than the designer's, but the board with the largest difference routes fully and
  the board with a small difference fails. A track demand estimate does not separate them at all
  ([Measures of a placement](#measures-of-a-placement)).
- **The placer reaches its own objective.** On 6 of 7 boards our placement scores better than the designer's on the
  placer's objective, with more signal wire. The objective and the result of the router do not agree
  ([Objective or search](#objective-or-search)).
- **A crash stopped every placement of `bitaxe-ultra`** on the working branch. It is fixed
  ([Fixes](#fixes-that-are-not-experiments)).

Built (the two switches are removed now, see the [trial](#trial-on-the-gpu-test-machine-2026-12-22)):

- `COPPERWAY_PLACE_FEEDBACK=1` (removed): the next placement attempt of `auto` gets the open connections of the best
  route. The value `room` uses only the half that gave a gain.
- `COPPERWAY_PLACE_ONE_ROUTE=1` (removed): after a slow placement, one route gets all the time that is left.
- `python -m copperway.place.routability`: the measures of this note for any placed board.

Measured on the laptop (120-second routes, 5 development boards, one run each):

- More room for the IC with open pins helps where the open connections end on one IC:
  `twistedfields-rp2040-debugger` 12 open to 2, and to 0 together with the second attempt of today (5 without the
  feedback).
- The higher net weight does not help: `mushak-micromouse`, the board it was made for, gets worse (23 to 28).
- The feedback as built is better on 2 boards and worse on 2. It has not won, and it stays off.
- We did not measure the feedback on held-out boards, and no option on the GPU test machine
  ([Runs for the GPU test machine](#runs-for-the-gpu-test-machine)).

## Method

- **Existing run outputs.** The 28 baseline runs of 2026-12-21 on the GPU test machine (RTX 3070 Laptop GPU), from
  the `results.jsonl` of the suite. Each row holds the first attempt and the selected attempt, with the placement
  time and the route time of each.
- **New placements.** The 14 development boards, staged with `python -m copperway.bench.paired` as in the
  [protocol](BENCHMARK_PROTOCOL.md): the `fixed` arm (the frame holds the designer's ICs, connectors and holes, the
  placer places the rest) and the `replay` arm (all parts at the designer's poses, written by our writer with our
  ground pour). Commit `12283c1` plus the commits of this note.
- **New routes.** `python -m copperway.router.route BOARD OUT --budget 120 --no-drc --fab jlcpcb`, one at a time, on a
  laptop: WSL2, Intel GPU (`xpu` device, no compiled core), KiCad 10.0.6. The count is the router's own count of
  connections without a path, not KiCad's count. 11 small held-out boards got the same treatment.
- **Tools.** [`probe.py`](trials/routability/probe.py) routes a board in memory and lists the connections that stay
  open. [`place_variant.py`](trials/routability/place_variant.py) places one staged board with changed options.
  `python -m copperway.place.routability` prints the measures.

### Is a 120-second route on the laptop a usable measure?

The laptop is much slower than the test machine. We compared the laptop count at 120 s with the first attempt of
the same board on the test machine, which routed for 83 to 134 s. The placements are not identical: the machines
give placements that differ a little.

| Board | Test machine, first attempt (seed 0 / seed 1) | Laptop, 120 s (seed 0) |
|---|---|---|
| pmw3360-breakout | 0 / 0 | 0 |
| am32-esc-development-board | 0 / 0 | 0 |
| machdyne-werkzeug | 10 / 3 | 11 |
| twistedfields-rp2040-debugger | 11 / 4 | 12 |
| mushak-micromouse | 20 / 22 | 23 |
| antmicro-m2-pcie-adapter | 5 / 8 | 9 |
| stereo-hat | 0 / 0 | 7 |
| bitaxe-ultra | no result / 4 (40 s of route) | 2 |
| pico-ice-rev3 | 68 / 66 | 91 |

The counts agree in size for the boards up to about 260 connections, except `stereo-hat`. So we use the laptop to
compare two placements of one board, and we do not use it for a larger board or to say that a board connects.

## Where the time goes

The table is from the saved baseline rows. "First" is the first attempt, "selected" is the attempt that `auto`
kept. Times are seconds.

| Board, seed | Attempts | First: open, placement, route | Selected: open, placement, route | Run |
|---|---|---|---|---|
| machdyne-werkzeug, 0 | 2 | 10, 26, 129 | 0, 25, 64 | 247 |
| machdyne-werkzeug, 1 | 2 | 3, 27, 125 | 1, 25, 113 | 292 |
| twistedfields-rp2040-debugger, 0 | 2 | 11, 28, 125 | 1, 27, 90 | 272 |
| twistedfields-rp2040-debugger, 1 | 2 | 4, 28, 122 | 0, 26, 112 | 291 |
| antmicro-m2-pcie-adapter, 0 | 2 | 5, 25, 133 | first | 284 |
| antmicro-m2-pcie-adapter, 1 | 2 | 8, 25, 134 | 6, 24, 98 | 284 |
| stereo-hat, 0 and 1 | 2 | 0, 32 to 34, 30 | first | 136 to 140 |
| am32-esc-development-board, 0 | 2 | 0, 105, 83 | first | 309 |
| am32-esc-development-board, 1 | 2 | 0, 92, 43 | first | 288 |
| mushak-micromouse, 0 | 2 | 20, 47, 120 | first | 309 |
| mushak-micromouse, 1 | 2 | 22, 47, 125 | first | 306 |
| pico-ice-rev3, 0 | 2 | 68, 65, 131 | first | 313 |
| pico-ice-rev3, 1 | 2 | 66, 62, 131 | first | 315 |
| ottercast-audio-v2, 0 | 2 | 180, 141, 92 | first | 333 |
| ottercast-audio-v2, 1 | 2 | 199, 143, 90 | first | 334 |
| bitaxe-ultra, 1 | 1 | 4, 273, 40 | first | 315 |
| twistedfields-rp2040-base, 1 | 1 | 351, 275, 46 | first | 324 |
| pocketmage-v36-keyboard, 1 | 1 | 300, 297, 28 | first | 327 |

The other 7 runs gave no result (see the [benchmark note](BENCHMARK_2026-12-21.md#schematic-with-frame-baseline)),
and the two runs of `pmw3360-breakout` connected in 28 s.

Measured:

- With a frame, `auto` plans two attempts and gives each route half of the time that is left
  (`FRAME_SPREADS` and `allowance` in `copperway/cli.py`). The first route of a 300-second run gets 83 to 134 s.
- On `mushak-micromouse`, `pico-ice-rev3` and `ottercast-audio-v2`, the selected attempt is the first one. The
  100 to 140 s after it gave nothing. On the designer's own board, the router needs 284 s to bring
  `pico-ice-rev3` to 15 open connections ([s40l table](BENCHMARK_2026-12-21.md#s40l-results-for-each-board)).
- `stereo-hat` and `am32-esc-development-board` were connected after the first attempt. `auto` started a second
  attempt because the fab check of the result failed. That attempt cannot change a fault of the frame.
- The two seeds of a board are not independent. The placer tries the seeds `s` to `s + 3` and keeps the shortest,
  so seeds 0 and 1 share three of their four candidates. On the laptop, 4 of 9 boards got the identical placement
  for seed 0 and seed 1 (`stereo-hat`, `antmicro-m2-pcie-adapter`, `am32-esc-development-board`,
  `eurorack-pmod`).

Inference: a slow placement costs twice. It takes time from the first route, and it makes a second attempt
useless, because the second placement takes as long as the first. `COPPERWAY_PLACE_ONE_ROUTE=1` was the test of this
inference (see [One route after a slow placement](#one-route-after-a-slow-placement)). The trial did not test it,
because the option never acted.

## The second attempt

The second attempt of `auto` places again with `spread` 1.6 and the next seed. `spread` multiplies the fan-out
margin round each fine-pitch IC (one via ring, 0.8 mm for the default rules) and the limit of the congestion
spacing. Nothing from the first route goes into it.

In the baseline rows, 6 runs left connections open after the first attempt and had a second attempt that ended
before the budget. The second attempt was better in 5 of them (10 to 0, 3 to 1, 11 to 1, 4 to 0, 8 to 6) and not
better in 1 (`antmicro-m2-pcie-adapter`, seed 0). In 6 more runs (`mushak-micromouse`, `pico-ice-rev3`,
`ottercast-audio-v2`) the budget ended during the second attempt and `auto` kept the first. The clear gains are on
the two boards with an RP2040 in a QFN-56 package.

On the laptop we separated the two changes of the second attempt for seed 0. Open connections after 120 s:

| Board | First attempt (`spread` 1.0, seed 0) | `spread` 1.6, seed 0 | `spread` 1.6, seed 1 (the second attempt) |
|---|---|---|---|
| twistedfields-rp2040-debugger | 12 | 0 | 5 |
| machdyne-werkzeug | 11 | 7 | not measured |
| antmicro-m2-pcie-adapter | 9 | 11 | 9 |
| stereo-hat | 7 | 6 | 7 |
| mushak-micromouse | 23 | 25 | not measured |

Measured: more room alone, with the same seed, helps the two RP2040 boards and not the other three. So the gain of
the second attempt on these boards comes from the room, not from the new seed. A wider first attempt for every
board is not supported: 2 of 5 boards get worse.

## What stays open

We routed the first placement (seed 0) for 100 s with `probe.py` and listed the open connections.

| Board | Open | What the open connections have in common |
|---|---|---|
| machdyne-werkzeug | 10 | All 10 end on a pin of `U1` (RP2040, 0.4 mm pitch). The other end is a connector or the crystal |
| twistedfields-rp2040-debugger | 12 | 14 of the 24 ends are pins of `U3` (RP2040). The other ends are connectors and series resistors |
| mushak-micromouse | 24 | 14 are named nets of the sensor sheet (`/IR_sensor/+3V3_1`, `/IR_sensor/GND_1`, `/IR_sensor/IR_REC_1` and others) and 4 are unnamed nets between its parts: 4 to 23 mm between two small parts. Only 4 ends are pins of the MCU |

Measured for `mushak-micromouse`: the local supply nets of the sensor sheet have 3 or 4 pads and no pour. The placer
gives a small ground net the weight 0.3 and a small supply net 0.5 (`net_weight`), so it trades their length for
other nets. In our placement these nets are 2 to 4 times as long as in the designer's
(`/IR_sensor/+3V3_2`: 7.8 mm by the designer, 32.5 mm by the placer).

Inference: there are two different kinds of failure, and one rule for all boards does not fit both. More room
round an IC helps the first kind. For the second kind we expected that a higher weight for the open nets helps.
The measurement says no (see [Feedback from the open connections](#feedback-from-the-open-connections)), so the
cause of the second kind is still open. The earlier rule that gave every small supply net the
weight of a signal net helped some boards and hurt others
([M9 report](../history/M9_REPORT.md), "the poured rule, reverted"). The route itself shows which case a board is.

## Measures of a placement

`python -m copperway.place.routability` reads the pads and nets of a placed board. It leaves out each net that has a
pour. For each other net it builds a spanning tree over the pad centres. It reports:

- the total length of the trees and the half-perimeter wirelength (HPWL, the sum of the box sizes of the nets),
- the count of tree edges of different nets that cross,
- the demand: each tree edge spreads its length over its box, in cells of 1 mm. The capacity of a cell is the count
  of free routing layers divided by the track pitch. A pad with its clearance blocks its layer.

The table compares the designer's placement (`replay`) with our placement (`fixed`, seed 0), both written by our
writer. "p95" is the 95th percentile of demand divided by capacity over the cells with demand.

| Board | Tree length (mm), designer / ours | Crossings, designer / ours | Demand p95, designer / ours | Open at 120 s on the laptop, ours |
|---|---|---|---|---|
| pmw3360-breakout | 189 / 198 (+4 %) | 7 / 13 | 2.36 / 2.07 | 0 |
| machdyne-werkzeug | 965 / 982 (+2 %) | 121 / 147 | 1.58 / 1.63 | 11 |
| stereo-hat | 764 / 873 (+14 %) | 17 / 40 | 0.86 / 0.67 | 7 |
| antmicro-m2-pcie-adapter | 989 / 983 (-1 %) | 228 / 237 | 1.60 / 1.75 | 9 |
| twistedfields-rp2040-debugger | 990 / 1099 (+11 %) | 93 / 133 | 1.51 / 1.54 | 12 |
| am32-esc-development-board | 1271 / 1801 (+42 %) | 256 / 473 | 0.52 / 0.55 | 0 |
| mushak-micromouse | 1377 / 1545 (+12 %) | 264 / 312 | 1.88 / 2.37 | 23 |
| bitaxe-ultra | 1782 / 1607 (-10 %) | 185 / 158 | 0.98 / 1.36 | 2 |

Measured:

- Crossings: the designer has fewer on 7 of 8 boards. Tree length: the designer has less on 6 of 8.
- Demand: no pattern. The designer's value is lower on 6 boards and higher on 2, and the differences are small.
- `am32-esc-development-board` has the largest differences (+42 % wire, +85 % crossings) and routes fully.
  `machdyne-werkzeug` has +2 % wire and leaves 11 connections open at 120 s.

Inference: these measures describe how tidy a placement is. They do not say if the router can finish it, because
the failures are local (the pins of one IC, a few short nets). A cost term for the whole board, RUDY-style or
crossings, therefore has no support in this data. We did not build one. This agrees with the earlier result that
the RUDY estimate is "a coarse sanity check, not a target" ([M9 review](../history/M9_REVIEW.md)).

## Objective or search

The placer minimises a weighted wirelength: signal nets weigh 1, supply and ground nets less, and "affinity pairs"
(a decoupling capacitor to its IC pin, a series resistor to its pin) weigh 0.9 to 3.6 for each mm. We put the
designer's poses into the placer's own objective.

| Board | Objective: designer | Objective: ours | Objective: designer, then our refine step | Signal HPWL (mm): designer / ours |
|---|---|---|---|---|
| pmw3360-breakout | 214 | 209 | 211 | 73 / 62 |
| machdyne-werkzeug | 1428 | 1140 | 1266 | 757 / 777 |
| stereo-hat | 1073 | 1384 | 877 | 236 / 393 |
| antmicro-m2-pcie-adapter | 1495 | 1056 | 1014 | 829 / 828 |
| twistedfields-rp2040-debugger | 1314 | 1248 | 1195 | 702 / 795 |
| am32-esc-development-board | 2202 | 2116 | 2292 | 777 / 1042 |
| mushak-micromouse | 1840 | 1283 | 1743 | 812 / 831 |

Measured:

- On 6 of 7 boards, our placement has a lower (better) objective than the designer's placement. The difference is
  in the pair term (`machdyne-werkzeug`: 322 for ours, 628 for the designer's), because the placer's guess of
  which capacitor serves which pin is often not the designer's choice. A
  decoupling capacitor of the designer is a median of 2.8 to 3.7 mm from the nearest IC pin of its net on 4 of 5
  boards, but 7.7 to 17.6 mm from the pin that the placer assigned.
- On 5 of 7 boards, our placement has more signal wire than the designer's, up to 66 % more (`stereo-hat`).
- On 3 boards (`stereo-hat`, `antmicro-m2-pcie-adapter`, `twistedfields-rp2040-debugger`), the designer's layout
  after our refine step has a lower objective than our own result. On `stereo-hat` it is 37 % lower. There the
  search does not find a layout that is known to exist.

Inference: both problems exist. The objective does not rank placements as the router does, and on some boards the
search stops in a worse layout. Neither explains which boards fail (see the table of measures), so we did not
tune weights. We tested the pair assignment later: a capacitor takes the nearest free pin of its net, not a pin chosen
before placement. It does not help
([follow-up](#follow-up-of-2026-12-22-pair-assignment-and-board-regions)).

## Experiments

### Feedback from the open connections

Removed on 2026-12-22. The [trial on the GPU test machine](#trial-on-the-gpu-test-machine-2026-12-22) did not show a
gain. The last main development commit with the code is `c931508`. This section stays as the record.

`COPPERWAY_PLACE_FEEDBACK=1`. After a route that leaves connections open, `auto` gives the list of the best route so
far to the next placement attempt (`placer.feedback_from_opens`, `place(feedback=...)`):

- A net with an open connection weighs twice `max(its weight, 1)`. A ground or supply net with more than 6 pads is
  left out: a pour carries it.
- An IC with 2 or more open pads gets 1.6 times its fan-out margin, on top of the `spread` of the attempt.

The rest of the second attempt stays as it is (`spread` 1.6, next seed). `report.json` shows the nets and the ICs in
the `feedback` field of the attempt.

Open connections after 120 s on the laptop. The feedback comes from a 100-second route of the first attempt. "Room
only" and "weights only" use one half of the feedback each. One run for each cell.

| Board | First attempt | Second attempt of today | Feedback, same seed, `spread` 1.0 | Room only | Weights only | Second attempt with feedback (the switch) |
|---|---|---|---|---|---|---|
| twistedfields-rp2040-debugger | 12 | 5 | 3 | 2 | 9 | 0 |
| machdyne-werkzeug | 11 | not measured | 4 | 11 | 6 | 5 |
| antmicro-m2-pcie-adapter | 9 | 9 | 11 | 6 | 14 | 11 |
| mushak-micromouse | 23 | not measured | 31 | 26 | 28 | 27 |
| stereo-hat | 7 | 7 | 7 | not run | not run | 7 |

Measured:

- `twistedfields-rp2040-debugger`: each variant with more room is better than the first attempt, and the switch
  gives 0 against 5 for the second attempt of today.
- `machdyne-werkzeug`: the feedback gives 4 and 5 against 11. Here the weights help (6) and the room alone does not
  (11). We have no value for the second attempt of today on the laptop: on the test machine it was 0 and 1.
- `mushak-micromouse`: every variant is worse than the first attempt. The higher weights for its open local nets
  give 28, not fewer. The hypothesis that the low weight of these nets is the cause of its failures has no support.
- `antmicro-m2-pcie-adapter`: the room alone gives 6, the weights give 14, both together 11.
- `stereo-hat`: no change in any variant. The laptop router stops at 7 after 64 to 112 s, and the test machine
  connects this board, so this board says nothing here.

Inference: the room for an IC with open pins is the useful half, and the net weights are not. One run for each
cell cannot separate a difference of 2 or 3 connections from noise: the two seeds of the baseline differ by up to
7 on one board. The switch keeps both halves, as built and measured. `COPPERWAY_PLACE_FEEDBACK=room` gives the room only. We added
it after these runs and did not route it as a second attempt.

Not measured: 11 small held-out boards were staged for the same comparison. 9 gave a first attempt, and 5 of them
left connections open after 120 s (`sparkfun-ideal-diode` 3, `starlighteye` 1, `twistedfields-driver-module` 6,
`opentendo-motherboard` 26, `rootthecause-dcdc` 75). The second attempts for them did not run: the queue stopped. The
other 2 (`axxsolder`, `piantor-left`) stopped in placement with "footprint library ... is not in any fp-lib-table",
although the run names the designer's board with `--fp-board`. We did not look at why.

We ran `copperway auto` with both switches on `machdyne-werkzeug` on the laptop, 300 s. The placement took 117 s
there, so the one-route rule applied and the run made one attempt (14 open). The path from KiCad's list of open
connections into the placer therefore ran only in the tests, with made-up rows, and not in a real run.

### One route after a slow placement

Removed on 2026-12-22. In the [trial](#trial-on-the-gpu-test-machine-2026-12-22), the option never acted. The last
main development commit with the code is `c931508`. This section stays as the record.

`COPPERWAY_PLACE_ONE_ROUTE=1`. When the placement of an attempt took more than half of the route share of that
attempt, a second placement of the same length leaves the next route less than half of the share. `auto` then
gives all the time that is left to the first route. For a 300-second run with a frame this applies when the
placement takes more than about 60 s.

We did not measure this option: it needs the 300-second runs on the test machine. From the saved rows it changes
these runs: `pico-ice-rev3` (the route gets about 235 s, not 131 s), `ottercast-audio-v2` (about 159 s, not 92 s) and
`am32-esc-development-board` (connected after the first attempt, so no change of the result). It does not change
`machdyne-werkzeug`, `twistedfields-rp2040-debugger`, `antmicro-m2-pcie-adapter` and `mushak-micromouse`, which place
in less than 60 s.

### The three earlier experiments

Not ranked. The runs for capacity, pad alignment and power anchors were in the queue after the runs above and did
not start. The [placement trials](PLACEMENT_TRIALS.md) stay the only data for them. The arms exist in the paired
benchmark, so the test machine can rank them with the commands below.

## Fixes that are not experiments

- **Crash on `bitaxe-ultra`.** Commit `f85eaf1` made a keep-out from text on a mask layer in a frame footprint, and
  gave it to the placer in the wrong shape. `Problem` stopped with `TypeError: object of type 'bool' has no len()`.
  Every placement of `bitaxe-ultra` on `integrate-2026-12-21` stopped that way. Fixed, with a test of the whole path
  (`tests/test_place_kept_frame_part.py`).
- **Placement time on boards with holes.** A profile of `am32-esc-development-board` showed that 32 % of the
  placement time (86 of 270 s under the profiler) went to one line: each candidate box asked each outline loop if
  an edge runs through it. A loop whose own box does not meet the candidate cannot do that, so the placer now skips
  it. The placement of that board is identical before and after.
- **Placement time of the refine step.** A profile of `bitaxe-ultra` had 126 million calls that computed the
  courtyard boxes of two parts again, for the spacing check of each spot that `refine` tries. The boxes now stay
  until a part moves. The placements of `bitaxe-ultra`, `mushak-micromouse`, `machdyne-werkzeug` and
  `am32-esc-development-board` are identical, footprint by footprint. `bitaxe-ultra` placed in 291 s after the change
  and in 447 s before it, both on a busy laptop, so read that as rough. On the test machine its placement took
  273 s of the 300 s.

## Things that did not work or were not kept

- **A congestion (RUDY) term.** Not built. The demand estimate with pad blockage does not separate the designer's
  placements from ours, and the open connections are local.
- **Crossings as a selector.** Not built. The crossing count separates designer from placer, but not the boards
  that fail from the boards that connect.
- **A fixed escape margin from the designers' boards.** The designers of the two RP2040 boards keep the ring round
  the IC free (2 and 6 pads of other parts within 2.5 mm of the pad ring; we put 15 and 13 there). The designer of
  `mushak-micromouse` does the opposite (29 pads within 2.5 mm of the MCU, the nearest at 0.16 mm). No single margin
  follows from that.
- **The raw replay frame as a reference.** The first comparison used the staged replay board directly. It has no
  ground pour, so the ground net counts as tracks and the route is much worse (52 open on `machdyne-werkzeug`). The
  replay must go through the writer (`auto` with the replay frame), as in the protocol.
- **Pair weights at 0.3.** Placement only, 7 boards. The signal wirelength changes by -7 % to +3 % and the
  crossings by -46 % to +38 %. No clear direction, and the M9 report already tested the routed result of this
  change. Not routed.
- **Higher weights for the nets that stayed open.** Built as half of the feedback switch, and measured: worse on
  3 of 4 boards when used alone (see the feedback table).
- **A wider fan-out margin for every board in the first attempt.** Measured: better on 2 of 5 boards, worse on 2.

## What the data does not show

- **No run on the GPU test machine.** Every routed number of this note that is new is a 120-second route on a
  laptop, one run, router count. The 300-second result with KiCad's count can differ.
- **No effect on the count of fully connected runs.** The laptop cannot bring most of these boards to zero in
  120 s, so "fewer open connections" is the only measure here.
- **Nothing about the large boards** (`cm4-baseboard`, `twistedfields-rp2040-base`, `pocketmage-v36-keyboard`,
  `ottercast-audio-v2`). They did not run.
- **No effect of the three fixes of the benchmark note** (`eurorack-pmod` holes, `bitaxe-ultra` text, the budget
  rule) on the baseline. They need the same runs.

## Runs for the GPU test machine

Run these in an export of this branch, with the private core of that export, one run at a time on a quiet machine,
as in the [benchmark note](BENCHMARK_2026-12-21.md#source-and-core). Use seeds 0 and 4: seeds 0 and 1 share three
of their four candidates.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
HELD="antmicro-poe-usbc-pd anyshake-explorer axxsolder corne-cherry-hotswap cynthion libresolar-uext-esp32-c3 \
librevna machdyne-blaustahl machdyne-kolsch machdyne-sechzig-mx2 moteus-x1 olimex-gatemate-a1-evb \
opentendo-motherboard rootthecause-dcdc sparkfun-ideal-diode starlighteye stm32-quadcopter tesla-m3du-logic \
twistedfields-driver-module olimex-rp2350-pico2-xxl piantor-left sparkfun-hstx-dvi torvalds-1590a-compressor"
python -m copperway.bench.paired ~/routed/.work/corpus ~/bench_place/stage-dev --budget 300s --timeout 1500
python -m copperway.bench.paired ~/routed/.work/corpus ~/bench_place/stage-held --budget 300s --timeout 1500 \
    --boards $HELD
# 1. the baseline again and the regions (now on in `fixed`), development boards: 14 boards x 2 arms x 2 seeds = 56 runs
python -m copperway.bench.suite ~/bench_place/stage-dev/paired.yaml ~/bench_place/trial-dev \
    --variants fixed noregions --seeds 0 4
# 2. the same on the held-out boards, seed 0 first: 23 boards x 2 arms = 46 runs
python -m copperway.bench.suite ~/bench_place/stage-held/paired.yaml ~/bench_place/trial-held \
    --variants fixed noregions --seeds 0
# 3. only if time is left: the three earlier experiments on the development boards
python -m copperway.bench.suite ~/bench_place/stage-dev/paired.yaml ~/bench_place/trial-dev \
    --variants capacity align power --seeds 0 4
```

- The held-out list leaves out `antmicro-sodimm-ddr5-tester` and `glasgow-revc3` (499 open on the designer's own
  board). The held-out boards go in with `--boards`, because `--holdout` refuses the names of the historical list.
  Their rows then say `development`: the folder name is the split.
- A shorter first run: step 1 with `--cases machdyne-werkzeug twistedfields-rp2040-debugger antmicro-m2-pcie-adapter
  mushak-micromouse bitaxe-ultra eurorack-pmod pico-ice-rev3 am32-esc-development-board`, 48 runs, about 4 h.
- The arms `feedback`, `feedbackroom` and `oneroute` ran in the [trial of 2026-12-22](#trial-on-the-gpu-test-machine-2026-12-22)
  and are removed. They are not in the paired benchmark any more.
- Read `first` and the selected result apart in `results.jsonl`. The second attempt can change the result.

## Review at the merge (2026-12-22)

Read these three limits before you use the recommendation below.

- **The time figures are from older code.** The saved baseline rows are from commit `c9dc387`. The placement cutoff
  (40 % of the time left, commit `f85eaf1`), the deadline checks in the refine step and the faster legalisation came
  after that. Thus the "13 of 28 runs" that lost time to placement can be fewer now.
- **The room half is not a clear winner.** Alone, it helped `twistedfields-rp2040-debugger` (12 to 2) and
  `antmicro-m2-pcie-adapter` (9 to 6). It did nothing on `machdyne-werkzeug` (11 to 11), where the weights helped (11
  to 6). Each value is one run.
- **`COPPERWAY_PLACE_FEEDBACK` had not run from start to end** with a real list of open connections. The trial of
  2026-12-22 ran it, and found no gain.

## Trial on the GPU test machine (2026-12-22)

The run of step 1 of [Runs for the GPU test machine](#runs-for-the-gpu-test-machine), on 8 development boards. Commit
`c931508`, budget 300 s, `copperway.bench.suite`, arms `fixed`, `feedback`, `feedbackroom` and `oneroute`, seeds 0 and 4.
That is 8 boards x 4 arms x 2 seeds = 64 runs.

- The trial was stopped after 38 of the 64 runs.
- All 8 boards have seed 0 (32 runs). Seed 4 has 6 runs, on 2 boards (`antmicro-m2-pcie-adapter`, 2 arms;
  `machdyne-werkzeug`, 4 arms).
- The held-out runs did not start.
- Every one of the 38 runs made 2 attempts.

The table shows the open connections of the result, and in brackets the open connections after the first attempt
(`first` in `results.jsonl`). One run for each cell.

| Board | Seed | `fixed` | `feedback` | `feedbackroom` | `oneroute` |
|---|---|---|---|---|---|
| am32-esc-development-board | 0 | 0 (0) | 0 (0) | 0 (0) | 0 (0) |
| antmicro-m2-pcie-adapter | 0 | 5 (5) | 8 (8) | 8 (8) | 6 (8) |
| antmicro-m2-pcie-adapter | 4 | 9 (9) | 8 (9) | not run | not run |
| bitaxe-ultra | 0 | 1 (1) | 1 (3) | 1 (2) | 1 (2) |
| eurorack-pmod | 0 | 0 (0) | 2 (2) | 0 (0) | 0 (0) |
| machdyne-werkzeug | 0 | 1 (1) | 1 (6) | 0 (7) | 0 (4) |
| machdyne-werkzeug | 4 | 0 (8) | 0 (8) | 0 (5) | 2 (11) |
| mushak-micromouse | 0 | 20 (20) | 20 (20) | 20 (20) | 20 (20) |
| pico-ice-rev3 | 0 | 69 (69) | 58 (58) | 61 (61) | 64 (64) |
| twistedfields-rp2040-debugger | 0 | 0 (13) | 1 (8) | 0 (12) | 0 (11) |
| Sum of the 8 boards, seed 0 | 0 | 96 (109) | 91 (105) | 90 (110) | 91 (109) |

What the rows show:

- **The feedback acts only on the second attempt, but the first attempts already differ.** In the first attempt, the
  configuration of all four arms is the same. Still, the first attempts of one board and seed differ by several
  connections: `machdyne-werkzeug` seed 0 has 1, 6, 7 and 4 open connections. `twistedfields-rp2040-debugger` has 13, 8,
  12 and 11. `machdyne-werkzeug` seed 4 has 8, 8, 5 and 11. `antmicro-m2-pcie-adapter` seed 0 has 5, 8, 8 and 8. The
  rows do not say why. This spread is the noise of the trial.
- **The arms are within this noise.** The sums over the 8 boards of seed 0 are 96, 91, 90 and 91 open connections for
  the result. The differences between an arm and `fixed` in the result are of the same size as the differences between the
  first attempts of the same board and seed. The trial does not rank the arms.
- **`oneroute` never acted.** The rule gives all the remaining time to the first route. Each run made 2 attempts,
  and the first routes of the arm took 50 to 146 s, as the first routes of the other arms. The
  rows have no field for the rule. The attempt entries of `report.json` would show `one_route`, and we did not read
  them.
- **The feedback did not clearly help.** On `pico-ice-rev3`, `feedback` and `feedbackroom` end with 58 and 61 open
  connections against 69, but their first attempts are 58 and 61 too, so the second attempt did not change the
  result. On `antmicro-m2-pcie-adapter` seed 0 and `eurorack-pmod`, `feedback` ends worse than `fixed` (8 against 5,
  2 against 0), again with the same first attempt.
- **`mushak-micromouse` gives 20 in every arm.** The first attempt is the best, so no second attempt improved it.

Not shown by the rows: any effect on the number of connected boards, any result on the held-out boards, any result
for seed 4 beyond 2 boards.

Decision: the owner keeps only features that have shown value. Neither switch has. We removed both
(`COPPERWAY_PLACE_FEEDBACK` and `COPPERWAY_PLACE_ONE_ROUTE`). The last commit of the main development branch with the
code is `c931508`.

## Recommendation

1. **Merge the two fixes and the two speed-ups.** They change no placement (checked footprint by footprint on four
   boards) except that `bitaxe-ultra` can be placed again.
2. **Placement speed matters more than placement quality on some boards.** 13 of the 28 baseline runs lost their
   result (4) or most of their route time (9) to the placement and to the split of the budget. This is a measured fact
   of the saved rows. The option for one route did not act in the trial, so its gain is not measured.
3. **The feedback and the one-route option are removed.** The [trial](#trial-on-the-gpu-test-machine-2026-12-22) did
   not show value for either.
4. **Do not build a congestion or crossing cost for the whole board.** The data gives no support for it.
5. **Later work that the data supports:** independent seeds for the benchmark (`seed * 4`), and the footprint lookup that
   stops `axxsolder` and `piantor-left`. The pair assignment and the short open nets of `mushak-micromouse` are done:
   see the [follow-up](#follow-up-of-2026-12-22-pair-assignment-and-board-regions).

## Reproduction

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m copperway.bench.paired .work/corpus stage --budget 300s --timeout 1500
# a first placement (seed 0), its measures, and what a 100-second route leaves open
python docs/design/trials/routability/place_variant.py stage machdyne-werkzeug placed/base
python -m copperway.place.routability placed/base/*.kicad_pcb
python docs/design/trials/routability/probe.py placed/base/werkzeug.kicad_pcb probe/base.json 100
# the second attempt of today
python docs/design/trials/routability/place_variant.py stage machdyne-werkzeug placed/second --seed 1 --spread 1.6
python -m copperway.router.route placed/second/werkzeug.kicad_pcb routed/second --budget 120 --no-drc --fab jlcpcb
```

`place_variant.py` skips the KiCad check of the placement, so use it to compare placements only. For a result, run
`copperway auto` with the switch.

## Follow-up of 2026-12-22: pair assignment and board regions

Base: commit `c931508`. The placements are the `fixed` arm of the staged boards, seeds 0 and 4 (they share no
candidate seed). The routes are 120-second routes on the laptop, router count, as in [Method](#method). No run on
the GPU test machine.

Results in short:

- **Pair assignment does not help, so it is removed.** `COPPERWAY_PLACE_NEAR_PINS=1` worked as designed, but the measures of the
  placement move by less than the difference between two seeds, and the routes do not get better.
- **The large pair distance was a wrong clue.** On 4 of 8 boards our capacitors are nearer to a supply pin than the
  designer's, and on 2 more they are at most 0.7 mm farther.
- **The cause of the open sensor nets of `mushak-micromouse` is found.** Cut-outs give each of its four sensor
  channels its own small area. The necks between the areas take no track or one track. The placer does not know that.
  It puts parts of one channel into different areas, and the router then has no way for 20 or 21 connections. The designer's placement has none of these.
- **`COPPERWAY_PLACE_REGIONS=1` removes the cause.** After 120 seconds on the laptop, 3 to 4 connections
  stay open instead of 22 to 25 (seeds 0 and 4), and 1 instead of 27 on seed 8. This is one board.

### Pair assignment (failed attempt, removed)

The switch `COPPERWAY_PLACE_NEAR_PINS` and the arm `nearpins` are not in the code any more. Commit `cb968d6` has them.

Before the solve, the placer gives each decoupling capacitor to the IC pin with the fewest capacitors on that net.
`COPPERWAY_PLACE_NEAR_PINS=1` decided again at fixed points: after the first solve, before and after the ICs are
legalised, and before the refine step. The capacitors of a net are shared out in rounds with the least total
distance:

1. One capacitor for each IC on the net.
2. One capacitor for each pin that has none.
3. A second one for each pin, and so on.

Small capacitors choose before bulk ones. A series part between two ICs goes to the nearer one. With the switch off,
nothing changes.

Mean distance from a capacitor to the nearest IC pin of its supply net, mean distance from such a pin to its nearest
capacitor, and signal HPWL, all in mm. "Off" and "on" are the mean of seeds 0 and 4.

| Board | Capacitor to pin: designer / off / on | Pin to capacitor: designer / off / on | Signal HPWL: off / on |
|---|---|---|---|
| pmw3360-breakout | 3.0 / 3.5 / 3.5 | 4.3 / 4.8 / 4.8 | 69 / 68 |
| machdyne-werkzeug | 3.7 / 4.4 / 4.4 | 4.3 / 4.0 / 4.1 | 771 / 767 |
| stereo-hat | 13.4 / 11.6 / 11.4 | 6.6 / 6.0 / 5.7 | 394 / 387 |
| antmicro-m2-pcie-adapter | 5.9 / 5.1 / 5.1 | 7.8 / 6.4 / 6.6 | 828 / 828 |
| twistedfields-rp2040-debugger | 4.5 / 4.3 / 4.2 | 3.4 / 3.5 / 3.4 | 787 / 786 |
| mushak-micromouse | 2.9 / 2.2 / 2.3 | 2.4 / 1.7 / 1.6 | 828 / 819 |
| am32-esc-development-board | 6.1 / 8.7 / 9.4 | 4.5 / 7.2 / 5.9 | 1058 / 1040 |
| pico-ice-rev3 | 2.2 / 4.4 / 4.6 | 1.9 / 4.1 / 4.1 | 1749 / 1761 |

Measured:

- Over the 16 pairs of runs, signal HPWL changes by -0.6 %, tree length by -0.5 % and crossings by +3.7 %.
- The only clear change is on `am32-esc-development-board`: its supply pins have a capacitor nearer (7.2 to 5.9 mm).
- A stronger variant, where the first solve ignores the pairs and the assignment comes after it, is worse: on
  `am32-esc-development-board` the capacitors end a mean of 13 to 14 mm from a pin. We did not keep it.

Inference: the 7.7 to 17.6 mm of the [earlier table](#objective-or-search) compares names, not distances. All
capacitors of one value on one supply net are interchangeable. The designer has C5 at a pin where the placer has C9,
and both layouts have a capacitor at that pin. So the assignment has little to win. Two boards still have their
capacitors farther out than the designer's (`am32-esc-development-board`, `pico-ice-rev3`), and a new assignment does
not repair that.

### The sensor sheet of mushak-micromouse

The front of this board holds four equal sensor channels. Cut-outs lie between them. A track must stay 0.25 mm from a
cut-out, so its centre stays 0.35 mm away (0.2 mm track). We computed the areas that such a track centre can reach.
The two areas of the channels 1 and 2 (39 mm2 each) have no way out at all. The necks of the channels 3 and 4 are
between 0.7 and 0.8 mm wide, so one track fits at most, and the router found no way through them. The circuit of each
channel is closed in itself and ends at its own connector (`J6` to `J9`), so the designer never needs such a track.

The first round of the router shows the effect at once. In that round the nets do not yet compete, so a connection
that fails there has no way at all. The count for the 262 connections, seed 0 / seed 4:

| Placement | No way in the first round | Open after 120 s |
|---|---|---|
| Designer | 0 | 27 (raw replay board, no pour) |
| Placer today | 20 / 21 | 25 / 22 |
| `COPPERWAY_PLACE_NEAR_PINS=1` | 32 / 28 | 32 / 29 |
| `COPPERWAY_PLACE_REGIONS=1`, closed areas only (channels 1 and 2) | 20 / 12 | 21 / 14 |
| `COPPERWAY_PLACE_REGIONS=1`, as built (all four channels) | 2 / 0 | 4 / 3 |

Measured:

- On our placements, the open count after 120 s is almost the count of connections with no way. More time cannot help
  those. In the second row, 11 and 7 of them cross into or out of the channels 1 and 2.
- With only the channels 1 and 2 repaired, all of their connections route. In a 100-second probe of seed 0, 16 of the
  21 open connections are then at the channels 3 and 4.
- This explains why a higher net weight did not help (see
  [Feedback from the open connections](#feedback-from-the-open-connections)). A net can be short and still cross
  from one area to the next.
- Of the 14 development boards, only `mushak-micromouse` has more than one region. The switch does nothing on the
  other 13.

What we ruled out first, by the total HPWL of the nets inside the sensor sheet (159 mm on the designer's board, 326 mm /
315 mm on ours):

| Candidate cause | Test | Sensor nets (mm) | Open after 120 s | Reading |
|---|---|---|---|---|
| Courtyard room | No courtyard margin at the edge and the cut-outs. The usual 0.5 mm refuses the designer's spot of 27 of the 79 free parts, and of all 20 parts of this sheet | 292 / 262 | 25 / 38 | Shorter nets, not fewer open connections |
| Assembly gap | The same, and `assembly_gap=0` | 245 / 241 | 29 / 22 | The same |
| Overhang | The same as the first row, and a courtyard can cross a cut-out, as `A1` to `A4` of the designer do | 301 / 264 | not routed | No gain |
| Congestion spacing | Switched off, one candidate of seed 0 | no change | not routed | Not the cause |
| Block net (it holds a sheet together) | Weight 0, and 4 times the weight, one candidate | 281 and 263, against 288 | not routed | Small effect |
| Density term | Switched off, one candidate | 305, against 288 | not routed | Not the cause |
| Legalisation | Length after each step: 367 mm after the solve, 422 after legalisation, 327 after refine | | | The solve already leaves them long |

### Regions

`COPPERWAY_PLACE_REGIONS=1` (the state of that day; [later changes](#what-changed)):

1. The placer computes the regions from the outline, the cut-outs and the edge clearance. A neck counts as closed when
   two tracks of the project do not fit side by side. With one region, the switch does nothing.
2. Each free part gets a home region. The nets with pads of fixed parts give it to the parts on them, and those parts
   give it to the next ones. A ground or supply net with more than 6 pads gives no information. All other parts go
   to the largest region.
3. Legalisation places the parts of the small regions first, and only at spots where all pads are in the home region.
   The refine and tidy steps keep that rule.
4. In a small region, the courtyard can reach the edge of a cut-out. Without this, not all parts fit. The
   pads and holes keep the clearance of the project.
5. A part that does not fit is placed elsewhere. `placement.json` names it in `experiments.regions.outside`. Of the
   seeds, the one with the fewest such parts wins.

Limits:

- The home comes from the fixed parts. With no fixed part in a small region, the switch keeps all parts out of it.
- The regions do not know that pads and other parts also block a way.
- The placer does not check that a fixed part is in the right region.

### Routes

Open connections after 120 s on the laptop. A second value after a comma is a repeat of the same placement.

| Board | Arm | Seed 0 | Seed 4 | Seed 8 |
|---|---|---|---|---|
| mushak-micromouse | today | 25, 26 | 22, 20 | 27 |
| mushak-micromouse | `regions` | 4, 4 | 3, 3 | 1 |
| mushak-micromouse | `nearpins` | 32 | 29 | |
| twistedfields-rp2040-debugger | today | 11 | 7 | |
| twistedfields-rp2040-debugger | `nearpins` | 8 | 9 | |
| machdyne-werkzeug | today | 5 | 11 | |
| machdyne-werkzeug | `nearpins` | 6 | 10 | |

Read these limits with the table:

- The `regions` rows are for one board. The switch was made for that board, so this is not a blind test.
- No run reached 0 open connections. The 300-second result on the GPU test machine is not known.
- `regions` makes the placement of this board slower. At first it took 97 to 109 s against 63 to 66 s, two placements
  at a time on the laptop. The search now stays in the box round the region. That gives the same placement in 48 s,
  against 60 s before and 39 s without the switch (one placement at a time, placer only).
- We left out one `regions` run of seed 4 (5 open of 250). The netlist that KiCad exported for it had 105 parts, not
  113: one sheet was missing, with no error. We placed and routed seed 4 again. The other placements of this board had
  all 113 parts. The placer now compares the netlist with the schematic files and stops when parts are missing.

### Runs and recommendation

The runs on the GPU test machine are done, and the switch is on by default now. See the
[next section](#on-by-default-2026-12-22).

To repeat the capacitor distances and the refused spots, run [`spots.py`](trials/routability/spots.py). To place with a
switch, run [`place_variant.py`](trials/routability/place_variant.py) with `--env COPPERWAY_PLACE_REGIONS=0` or `=1`.

## On by default (2026-12-22)

The GPU test machine confirms the board regions on `mushak-micromouse` (300 s, commit `a44fe2b`, open connections by
KiCad's count, 0 routing errors):

| Arm | Seed 0 | Seed 4 | Seed 8 |
|---|---|---|---|
| Regions off | 20 | 21 | 29 |
| Regions on | 0 | 0 | 0 |

The switch was made for this board. So before it became the default, we looked for harm on all boards of the corpus.

### Which boards have regions

[`regions_scan.py`](trials/routability/regions_scan.py) reads the designer's board of all 282 projects, with the rules
of each project. The first version of the switch found regions on 5 boards. It does nothing on the other 277.

| Board | Regions | Parts | Nets | What they are |
|---|---|---|---|---|
| mushak-micromouse | 5 | 117 | 128 | True: four sensor channels |
| zynq-sdr-dongle | 6 | 285 | 412 | True: a panel of four boards and two rails. One board has the parts |
| bluescsi-v2-desktop | 2 | 108 | 134 | Mistake: 6 lines of the board edge do not close. No part is in the second region |
| buspirate5-rev10 | 7 | 220 | 198 | Mistake: 11 edge lines do not close. The designer routes 7 nets through the "necks" |
| corne-cherry-hotswap | 5 | 180 | 158 | Mistake: 37 edge lines did not close. The designer routes 47 nets through the "necks". The fault was ours, see the correction below |

All five have a schematic, and `copperway` can place four of them from it.
`corne-cherry-hotswap` did not finish on the laptop in 30 minutes, with the regions off or on

Correction of the same day: the edge of `corne-cherry-hotswap` is correct, and KiCad accepts it. Our reader ignored its
100 Bezier curves. So the edge looked open, most of the board counted as outside, and the placement could not end. The
reader reads the curves now: the board has one region, and all parts get a place in 133 s
([time limit](#the-hard-time-limit)). KiCad also accepts the edge of `bluescsi-v2-desktop`. We did not correct that.

### What changed

1. **An edge that does not close gives no regions.** The placer then does not know what is inside the board. This
   removes the three mistakes.
2. **The main region is the one with the fixed parts**, not the largest one. On `zynq-sdr-dongle`, an empty board of the
   panel is 1 mm2 larger than the board with the parts. A region with less than half the area of the largest cannot be
   the main one.
3. **The fixed parts can show that a neck is in use.** When one net (not a pour net) has pads of fixed parts in two
   regions, a track must pass, so the two become one region.
4. **A free part between two regions can go anywhere**, for example an optocoupler over an isolation slot. So
   can a part with no connection: the designer of `zynq-sdr-dongle` has 8 fiducials (camera marks) on the rails.

With these rules, 2 of 282 boards have regions, and no designer routes through a neck that the placer calls closed. The
limit has room: with necks closed up to a width of three tracks, still no designer does (267 boards with a closed edge).
At four tracks, one does (`e-paper-climate-logger`).

### Off and on, on the unseen boards

`zynq-sdr-dongle` is the only unseen board where the regions act. Placement only, with KiCad's check, on the laptop,
five placements at a time:

| Measure | Seed 0: off / on | Seed 4: off / on |
|---|---|---|
| Free parts on a wrong board of the panel, of 255 | 112 / 0 | 107 / 0 |
| Signal nets that go from one board of the panel to another | 51 / 0 | 53 / 0 |
| Unplaced parts | 0 / 0 | 0 / 0 |
| Wire length (HPWL, mm) | 4336 / 4343 | 4355 / 4419 |
| KiCad errors, all | 344 / 370 | 342 / 350 |
| KiCad errors that block (all are solder mask bridges) | 5 / 31 | 3 / 11 |
| Placement time (s) | 949 / 915 | 910 / 873 |

- **Off, the placement of this board cannot work.** The placer puts 4 of 10 free parts on the empty boards of the panel.
  The first version of the switch also put 106 parts on an empty board, because it took the wrong main region.
- **The extra solder mask errors have another cause.** The frame has lines on the solder mask layer, for an RF shield.
  The placer does not keep parts away from such lines, only from drawn areas and text. With all parts on one board,
  more of them meet a line. The correction would move parts on other boards too, so it is not part of this change.
- `buspirate5-rev10` (seed 0) and `bluescsi-v2-desktop` (seed 0): the new default gives exactly the placement with the
  regions off.
- `mushak-micromouse` (seeds 0 and 4) keeps the placement of the first version. Five development boards with one region
  (seed 0) keep the placement of commit `c931508`.

### Cost

The check takes a median of 0.2 s, less than 1.3 s on 99 % of the boards, and 2.1 s at most (laptop, with other work
running). A placement takes 20 s or more.

### Limits

- **The gain in routed connections is proven on one board.** On `zynq-sdr-dongle`, only the placement is measured, and
  we did not route it.
- A drawn line on the solder mask layer does not keep parts away (see above).
- `corne-cherry-hotswap` is a held-out board. We looked at its edge and changed a rule because of it, so it is not a
  blind test of the placer any more.
- A real divided board does not get the help when our reader finds an open edge line.
- The rule does not act without a frame, and it does not warn when a fixed part is in the wrong region.

### Runs for the GPU test machine

Only `zynq-sdr-dongle` can change among the unseen boards. It has 285 parts and a slow placement, so it needs a budget
of 900 s. 1 board x 2 arms x 2 seeds = 4 runs, at most about 70 minutes:

```bash
python -m copperway.bench.paired ~/routed/.work/corpus ~/bench_place/stage-zynq --boards zynq-sdr-dongle \
    --budget 900s --timeout 2400
python -m copperway.bench.suite ~/bench_place/stage-zynq/paired.yaml ~/bench_place/trial-zynq \
    --variants noregions fixed --seeds 0 4
```

### The hard time limit

`corne-cherry-hotswap` also showed that the first legalisation pass had no limit. With a cutoff of 120 s, it still ran
after 580 s. A part that fits nowhere scans the whole board, in each rotation and on both sides, in each of 4 passes.

- Placement now has a hard limit: a sixth of the time left, at most 15 s, before the end of the budget. Then it stops
  with an error. With `--budget 300s`, the run of that board ended after 285 s (before the reader was corrected).
- After the first legal layout, the limit of the next seeds is the cutoff, so a later seed cannot lose that layout.
- The search for spots of the big parts (`macro_search`) and the legalisation of these parts look at the cutoff too.
- Each call of `kicad-cli` gets the time that is left, but at least 20 s.

## Solder mask openings (2026-12-22)

A line on the solder mask layer opens the mask. When copper of two nets meets one opening, solder can join them, and
KiCad reports `solder_mask_bridge`. The placer knew only filled areas and text on the board. It did not know lines, so
it put parts on the shield frame of `zynq-sdr-dongle`.

### What KiCad reports

Small boards, `kicad-cli` 10.0:

| Case | Error |
|---|---|
| An opening over one pad, or over pads of one net | No |
| An opening over pads of two nets, of one part or of two | Yes |
| A pad without a net, alone or beside a pad with a net | No |
| Only the courtyard over the opening | No |
| A pad of net A, with a pour, track or via of another net under the opening | Yes |
| The same, but the pour has the net of the pad (a part of the shield's own net) | No |
| Two pads inside an outline that is not filled (rectangle, circle, polygon) | No: only its line is open |
| Two pads inside a filled shape, or under text | Yes |
| An opening of a footprint with `allow_soldermask_bridges` | No |

The distance that counts, from the drawn edge to the copper of the pad, is two times the mask expansion plus the minimum
web of the board setup. Measured for 0 and 0.05 mm expansion with 0 and 0.1 mm web: 0, 0.1, 0.1 and 0.2 mm.

### The rule

[`mask.py`](../../copperway/place/mask.py) reads the openings with the shape reader of the router
(`router/board.py`), so both see the same drawings. For each opening it knows the nets of the copper under it. A spot is
refused only when the pads of the part bring a second net to an opening.

- It covers the drawings of the board and of the footprints that stay in the frame.
- Text and outlines that are not filled no longer keep whole courtyards away.
- A filled area drawn on the board still keeps whole parts away, as before. This was a decision of the owner for the
  bare power copper of `am32-esc-development-board`.
- Limits: the drawings in the footprint of a part that moves are not checked against its neighbours. A local mask margin
  of a pad is not read.

`COPPERWAY_PLACE_MASK=0` gives the old behaviour.

### Off and on

109 of the 282 boards of the corpus have a drawing on a mask layer, and 107 of them have a schematic. A quick placement
of these (one candidate, laptop) gives:

- 46 boards do not change: the rule refuses no spot, and the old rule kept nothing away.
- 30 boards can change.
- 21 have more than 260 free parts. We did not test them.
- 10 do not place, for reasons other than this rule: no readable outline (4), the time limit (2), a symbol without a
  definition (`arduinonmr`), and a crash on knockout text of a part on the bottom side (`thunderscope-rev53` and two
  `nest-mini` boards). We corrected the crash. We also corrected one on the text of `adsbee`.

The full comparison has 39 pairs (20 of the 30 boards, seeds 0 and 4 where both ended), with KiCad's check. Blocking errors, off
to on, for the pairs where a drawing gives an error:

| Board | Seed | Blocking errors | Wire length (HPWL) |
|---|---|---|---|
| zynq-sdr-dongle | 0 | 31 to 0 | +0.3 % |
| zynq-sdr-dongle | 4 | 11 to 0 | -0.1 % |
| mm32-clion-project | 0 | 44 to 0 | +0.7 % |
| mm32-clion-project | 4 | 51 to 0 | +5.9 % |
| sf-motion | 0 | 8 to 0 | +3.2 % |
| sf-motion | 4 | 5 to 0 | +8.3 % |
| am32-esc-development-board | 4 | 1 to 0 | +0.2 % |

- After the change, no placed part has a mask error with a drawing on these boards.
- Six more boards change with the same number of blocking errors: `antmicro-lpddr4-testbed`,
  `antmicro-gmsl-serializer`, `axxsolder`, `eurorack-pmod`, `mm32-clion` and `pico-ice-rev3` (wire length -0.7 % to
  +0.9 %). `aioc` changes too.
- `aioc` seed 0 shows 58 to 64, but 18 of its parts fit nowhere, off and on. Each mask error of this board has one of
  these parts.
- The count of unplaced parts is the same in all pairs. The placement time is +3 % in sum. On
  `bitaxe-ultra`, the check itself takes 3 s of 37 s for one candidate.
- The other 9 boards give the same placement. So do four boards without drawings, seeds 0 and 4, against commit `c931508`.

So the rule is on by default.

### Not corrected

`corne-cherry-hotswap` keeps 5 to 10 blocking mask errors without any drawing. Its mask expansion is 0.2 mm, so the
openings of two *pads* meet when the pads are nearer than about 0.4 mm. The placer keeps the clearance (0.2 mm) only.
To correct this changes boards without drawings, so it needs its own test. The counts are in
[Mask bridges between two pads](#mask-bridges-between-two-pads-2026-12-22).

## One reader of the board edge (2026-12-22)

The placer and the router each had a reader of `Edge.Cuts`, and each missed something else:

| Shape | Placer | Router |
|---|---|---|
| Bezier curve (`gr_curve`, `fp_curve`) | Ignored | Ignored |
| Polygon with arcs in it | The arcs were ignored | Correct |
| Arc of KiCad 5 (centre, first point, angle) | Correct | Wrong: read as an arc through (0, 0) |

The test used boards of 40 x 20 mm with straight nets across the middle, routed on the CPU and checked by KiCad 10.
With a cut-out of curves, a curved board edge, and a cut-out of curves in a footprint, the router drew its tracks
straight through: 4, 3 and 4 `copper_edge_clearance` errors. Its own fab check uses the same edge, so it cannot see this.

Now both use `footprints.edge_points`. The three boards route with 0 errors and 0 open connections. A curve is followed
within 0.001 mm.

Corpus boards with such edges (282 boards read, designer's board):

| Board | Shape | Before |
|---|---|---|
| corne-cherry-hotswap | 100 curves | The router did not see them. The placer was corrected earlier the same day |
| ip5328p-powerbank | 2 arcs of KiCad 5 | The router took a board of 65 x 25 mm for one of 351 x 372 mm |
| zendeck | Polygon with arcs | The placer saw 48 mm of 88 mm width |
| zendeck-rhs-pcb | Polygon with arcs | The placer saw 48.3 mm of 51.3 mm width |
| glasgow-revd1 | Polygon with arcs | The placer saw no outline |

The other 277 boards load to the same edge: identical in the router. In the placer, `l103-drv8313-as5600` and `msx-usb`
differ by less than 1e-13 mm (rounding of a circle). The other readers (`verify/fab.py`, `router/grid.py`,
`router/why.py`, `place/routability.py`, `bench/`, the demo scripts) take the edge from these two functions. The import
check only looks if an edge exists. The web page does not read the edge.

Also corrected: text on `Edge.Cuts` stopped the frame check with an error (`cm5-minima-rev2`, `bm-badge`).

## Mask bridges between two pads (2026-12-22)

This is the count before the change. The rule is [built now](#built-the-pad-rule). The question: how often do two pads
of different parts come so near that their mask openings meet?

**The rule of KiCad**, measured on small boards with `kicad-cli` 10.0: two pads of different nets need the expansion of
pad A, plus the expansion of pad B, plus the minimum web. A margin of the pad itself replaces the expansion of the
board. A pad without a net and a hole without copper count too. Pads of one net do not.

**Which boards can have it.** The distance must be larger than the copper clearance, which the placer keeps:

- 11 of 282 boards, by the setting of the project (`corne-cherry-hotswap`, `recurboy`: expansion 0.2 mm;
  `ethersweep405`, `horizon`, `horizon-horizon-mx`, `imac-g3-ivad-board-init`, `machdyne-kolsch`: web 0.25 mm;
  `megadesk`, `pocketadmin`, `hw-pdnode-600-pro-pdnode-mini-100`, `upduino-v301`).
- 90 more, by the own margin of some pads. Often these are fiducials, mounting holes, or a margin of 0.102 mm that gives
  0.204 mm against a clearance of 0.2 mm.

**Counts.** The pairs come from our own geometry with this rule. On the designer's `ethersweep405`, it gives the count of
KiCad: 2 pairs between parts, and 165 inside one part.

| Boards | With such pairs between parts | Pairs |
|---|---|---|
| Designers, all 282 boards | 4 | 10 |
| Our placement, seed 0, 87 of the 101 boards that can have it (all have a schematic) | 8 | see below |

| Our placement | Pairs of placed parts | Designer |
|---|---|---|
| corne-cherry-hotswap | 6 to 11 | 0 |
| ethersweep405 | 1 to 4 | 2 |
| olimex-esp32-p4-pc | 4, all with a fiducial | 0 |
| imu-array-sensor | 3, all with a mounting hole | 0 |
| olimex-rp2350-pico2-xxl | 2, both with a fiducial | 6 |
| machdyne-kolsch | 0 to 2 | 0 |
| usb-c-3-way-splitter (2 versions) | 2 and 1, with mounting holes | 1 and 1 |

The other 79 boards have none between placed parts. 14 boards did not run (11 of them because `kicad-cli` hung).

**The cost of a correction**, on the 11 boards with such a project setting. The clearance of the placer was raised to
the mask distance in a copy: seed 0, and seed 4 for `corne-cherry-hotswap`.

| Board | Pairs, off to on | Wire length |
|---|---|---|
| corne-cherry-hotswap, seed 0 | 11 to 3 | -0.8 % |
| corne-cherry-hotswap, seed 4 | 6 to 0 | +0.5 % |
| ethersweep405 | 4 to 0 | 0.0 % |
| machdyne-kolsch | 2 to 0 | 0.0 % |
| hw-pdnode-600-pro-pdnode-mini-100 | 0 to 0 | -1.0 % |
| The other 7 | 0 to 0 | The same |

All parts still get a place, and the time does not change. The 3 pairs that stay are not covered by a larger clearance
alone. One is a hole without copper.

### Built: the pad rule

`geometry.mask_bridge` keeps the mask distance between two pads that do not have the same net, on each side of the
board. KiCad 10.0.6 corrected the rule in four points:

- Two pads without a net count too. Two holes without copper do not.
- A hole without copper counts only when it is on a copper layer. A hole on the mask layers alone does not.
- A copper pad without an opening counts beside a pad that has one.
- A project can set `solder_mask_bridge` to "ignore" or "warning". The rule is then off (`machdyne-kolsch`).

So three boards of the count above have no error for KiCad: `machdyne-kolsch` and the two `usb-c-3-way-splitter`. The
rule does not move their parts. It is also off where the copper clearance covers the mask distance, so all boards
outside the list keep their placement.

Mask errors between two placed parts, off and on, laptop, two placements at a time. The counts are from KiCad's own
check, or from our geometry where it says so:

| Board | Seed 0 | Seed 4 | Wire length | Unplaced parts |
|---|---|---|---|---|
| corne-cherry-hotswap | 15 to 0 | 13 to 0 pairs (geometry) | -0.7 %, -0.1 % | 0, 0 |
| ethersweep405 | 5 to 0 | 3 to 0 pairs (geometry) | 0.0 % | 0, 0 |
| imu-array-sensor | 3 to 0 | 4 to 0 | 0.0 % | 0, 0 |
| olimex-rp2350-pico2-xxl | 2 to 0 | 0 to 0 pairs (geometry) | 0.0 % | 2, 2 (as before) |

- `olimex-esp32-p4-pc` had 4 pairs with a limit of 60 s. With 240 s it has none, off. We did not run it with the rule.
- The placement time does not change.
- Six boards outside the list (seed 0) keep their placement exactly.
- Mounting holes and fiducials that only the board has count too, also when the board has one reference twice.

## State at the end of this work (2026-12-22)

The work on the placement stops here. The effort goes to other parts of the project.

**Solved:**

- Parts of one circuit in areas that no track can join: `mushak-micromouse` from 20, 21 and 29 open connections to 0
  (300 s, GPU test machine). On the panel `zynq-sdr-dongle`, no part goes to a wrong board.
- Placement faults that KiCad reports as blocking: mask openings drawn on the board, and pads too near for the mask.
- A board without some of its parts, because the netlist missed a sheet. The placer now stops.
- Placement that ran past the budget, and board edges and zones that the placer read wrongly (curves, arcs in polygons,
  holes in zones).

**Open:**

- 8 of 28 baseline runs from a schematic ended connected before this work. We did not repeat the baseline after it. The
  corrections above act on few boards, so do not expect a large change of this number.
- No measure of a placement that we tried tells before a route if it connects.
- The nearest-pin assignment, the feedback of open connections and the one-route option gave no gain. They are removed.
  The capacity, align and power experiments are not ranked.
- Boards with several hundred parts: the placement uses most of a 300 s budget.

**Reasons to start again**, any one of them:

- The larger corpus shows a group of boards (10 or more) that connect with the designer's placement and not with ours,
  and that share one cause, as the regions did.
- A repeat of the baseline on the GPU test machine shows that placement decides more runs than the router does.
- A cheap measure separates connected from open placements of the same board, on boards that it was not made on.
- Users send boards where the placement, not the route, is the problem.
