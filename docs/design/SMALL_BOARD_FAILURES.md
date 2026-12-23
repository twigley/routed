# Why small and mid-size boards fail

Status: design note, 2026-12-23. The diagnosis covers the 28 boards of the development set that failed in the
[benchmark of 2026-12-23](BENCHMARK_2026-12-23.md) and have 2 or 4 copper layers and up to 400 connections. We did not
look at the held-out boards.

## Question

Small and mid-size boards are the promise of the product, but only 47 of 78 were connected and 37 were clean. Which
causes are faults of the router, how many boards share each one, and what closes them?

## Method

- **Data:** the routed boards and reports of the benchmark (commit `0fb14b1`), and the input boards.
- **KiCad:** the design rule check (DRC) of KiCad 10 on each routed board and on each input board, both with refilled
  pours.
- **Geometry:** the copper around each open pad and each starved pad, on the input board and on our board.
- **No-way count:** the check from [why a connection stays open](OPEN_REASONS.md) for every planned connection,
  without a route. It needs seconds to minutes for a board, so it shows the effect of a change on the fixed obstacles
  at once.
- **Repairs without a search:** the repairs after the search, run on the saved boards of the benchmark.
- **Rule for a fix, written before the measurement:** it helps at least two boards, or it is a plain defect with a
  proof. It makes no control board worse by more than its own spread over three connection orders.

## Causes

| Cause | Boards | Whose | State |
|---|---|---|---|
| Pour pockets and cut spokes (`starved_thermal`) after the routing | `anthracite-anthracite-top`, `blackmacro-hardware`, `balancing-cube-motherboard`, `enkhbold470-neuromouse26-neuromouse26-v2`, `mnt-reform2-trackball2`, `pica40`, `sra-dev-board`, `ukmarsbot-mainboard`, `olimex-esp32-poe2`, `sparkfun-iot-redboard-rp2350` | ours | Most were fixed by commit `b545d44`, after the benchmark. This change repairs more |
| A solder mask opening over a pad closed the pad for its own net | `mm32-clion-project` (15 open), `sf-motion` (16) | ours | fixed |
| A fine-pitch pin with no way outward got no other try | `composermidicv` (8), `mnt-reform2-trackball2`, `e-paper-climate-logger`, `balancing-cube-motherboard` | ours | fixed |
| The copper of a net tie closed the pads of the tie | `tobycm-divine-light-divine-light` (2) | ours | fixed |
| A ring drawn without a fill was read as a disc | `oshw-recamera-series` (1 of 5) | ours | fixed |
| A track ended on a pad ring that is not there ("remove unused layers") | `sparkfun-iot-redboard-rp2350` (3 of KiCad's 4) | ours | fixed |
| Clearance rules with `!=`: nets of one group kept 4 mm from each other | `luxdmx` (48 of 71) | ours | fixed |
| Isolation rules that the board itself does not keep | `luxdmx` (the other 23) | the board | see below |
| Pads outside the board outline | `open-espilot` (4 of 6) | the board | nothing to fix |
| Pads that their own part shorts to copper without a net | `oshw-recamera-series` (4 of 5) | the board | nothing to fix |
| The width of a net class does not fit | `ukmarsbot-mainboard` (1), `espion` (2), `olimex-rp2350-pico2-xxl` (3) | a decision | open question |
| Rules with an exception for a courtyard or a part: the router does not know the exception | `espion` (its no-way count of 34), `luxdmx` | ours | not fixed |
| Small openings beside each other close a pin on the grid | `pocketmage-v36-keyboard` (5) | ours | not fixed |
| Vias below a barcode on the silkscreen | `blackmacro-hardware` (3 of 5 errors) | the board: the input has 6 such vias | nothing to fix |
| Congestion | `asac-fc`, `bm-badge-purplewizard-art-spells`, `espion`, `fcd-0003-1s-xplorer64`, `hair-electrolysis-machine-hardware`, `mikoto-nrf52840`, `okhi`, `olimex-rp2350-pico2-xxl`, `open-espilot` (2), `twistedfields-rp2040-debugger` | ours | only described |

## Evidence and fixes

### Starved thermals

KiCad wants at least two spokes between a pad and its pour. Three things reduce them:

- Our tracks cut a spoke.
- Our tracks cut off a piece of the pour that touches only this pad (a pocket). KiCad does not count its spokes.
- Our track from the pad ends short of the pour.

The benchmark ran before commit `b545d44`, which added the join of a pocket to the rest of its net. The table shows
the starved pads that the input board does not have, on the saved boards of the benchmark:

| Board | Benchmark | Repairs of `b545d44` | With this change |
|---|---:|---:|---:|
| `anthracite-anthracite-top` | 1 | 0 | 0 |
| `balancing-cube-motherboard` | 2 | 0 | 0 |
| `blackmacro-hardware` | 2 | 2 | 0 |
| `enkhbold470-neuromouse26-neuromouse26-v2` | 1 | 0 | 0 |
| `espion` | 1 | 0 (the track lay on the old spoke) | 1 |
| `mnt-reform2-trackball2` | 1 | 0 | 0 |
| `okhi` | 1 | 1 | 1 |
| `olimex-esp32-poe2` | 6 | 3 | 0 |
| `pica40` | 4 | 0 | 0 |
| `pocketmage-v36-keyboard` | 2 | 1 | 0 |
| `sparkfun-iot-redboard-rp2350` | 1 | 1 | 0 |
| `sra-dev-board` | 2 | 0 | 0 |
| `ukmarsbot-mainboard` | 1 | 0 | 0 |

The source of KiCad's check (`drc_test_provider_zone_connections.cpp`, KiCad 10) gives the exact rule for a track that
counts as a spoke. One end lies in the pad or in the first half of its gap. The other end lies in the fill of the zone
that the error names. The repair now follows it:

- It starts at nine places of the pad, not only in the centre, and tries 32 directions, not 8.
- It ends in the zone of the error. Another zone of the same net, such as a teardrop, does not count.
- It knows more pieces of a pour that lead on: one that touches the ring of a via, and one that a track crosses.
- It is stricter in one point. The old repair could lay a track over the spoke that was there. This silenced KiCad and
  added no copper. A new spoke must now cross the gap beside the pour and end behind the gap.

`okhi` keeps its starved pad: pin 19 of the RP2040 has another track or its clearance in each direction.

### Mask openings

A designer opens the solder mask over a power path to add solder. A track of another net in such an opening is a
solder bridge, so the router keeps other nets out. It took the net of an opening from a pad whose centre lies inside
the opening. Two cases had no such pad, and the opening closed its own pad:

- An opening that is a pad of its own, with a mask layer and no copper (the power transistors of `mm32` and
  `sf-motion`).
- An opening drawn as a line with a stroke. A line has no inside.

The router now takes the net of each pad whose copper the opening touches. This is also what KiCad's check does.
Connections with no way: `mm32` 15 to 0, `sf-motion` 16 to 0.

### Pins without a way out

A 0.2 mm pin at 0.4 mm pitch with 0.2 mm rules has one way out: straight along its own axis. The router plans these
escapes before the search, always away from the part. A pin stayed shut if a part stood in front of it, or if the
escape of the next pin bent across it. The designers of all four boards lead such pins below the part, or bend them
the other way.

The planner now looks which pins are shut after the plan. A pin is shut if its copper cannot get 1.5 mm away and
reaches no place for a via. Each one gets the other bend, then a way below its part. If pins are still shut, the plan
starts again (at most 4 turns) and counts them from the start. A board without a shut pin gets the same plan as
before.

Connections with no way: `composermidicv` 8 to 0, `e-paper-climate-logger` 2 to 0, `mnt-reform2-trackball2` 1 to 0,
`balancing-cube-motherboard` 1 to 0.

### Net ties and rings

- The antenna of `tobycm` is a net tie of two nets, drawn wider than its pads. The router now opens the cells around
  each pad of a tie for the net of the pad. It does not lead tracks along the rest of the tie.
- KiCad compares two items in the order of their `uuid`, and at a tie this can decide between an error and none. We
  checked the way out of drawn copper with the `uuid` of the tracks before and after the tie: no error in both orders,
  also in a test.
- A small pad inside a larger pad of another net stays closed. `cynthion` has 8 of these sense pads. There the order
  matters, by the measurements of the comparison with KiCadRoutingTools, so such a way out must also set the `uuid` of
  its track.
- A circle, rectangle or polygon with `(fill none)` is now its outline. The microphone of `oshw-recamera` can be
  reached by a via inside its ring.

### Pads without a ring

`remove_unused_layers` removes the ring of a through-hole pad on an inner layer until a track reaches it. The router
let a track change its layer anywhere on such a pad. On `sparkfun-iot-redboard-rp2350`, three tracks on inner layers
ended on the missing ring, 0.93 mm from the centre of the pad, and KiCad found them open. The router counted them as
connected.

We measured KiCad's rule on a small board (ring 1.88 mm, hole 0.5 mm). A track end up to 0.30 mm from the centre is
connected, and one at 0.34 mm is open. The router now changes layers there only inside the hole.

### Clearance rules with a negation

`luxdmx` keeps each isolated part 4 mm away from all other nets: `A.Net == 'GNDISO' || ... && B.Net != 'GNDISO' &&
...`. The router did not evaluate `!=`, so it kept the 4 mm between the nets of the same part too. It now evaluates
the names on both sides with `&&`, `||`, `!`, `!=` and brackets. Tests that are not names (a courtyard, an area) count
as true, which is stricter than KiCad. Connections with no way: 71 to 23.

The board does not keep this rule itself. In KiCad 10, `A.Net == 'name'` is never true, so its DRC does not test the
rule. We proved this on a small board: the same rule with `A.NetName` gives an error. With `A.NetName` in a copy of
the rules, the designer's own board has 233 errors. The router keeps the rule, because it is an isolation gap, and now
gives a warning.

## Where KiCad counts other numbers

- **More in the router** (`mm32`, `sf-motion`, `luxdmx`): the router wants a track between two pads that only a pour
  joins. KiCad counts the pour as a connection.
- **More in KiCad** (`sparkfun-iot-redboard-rp2350`): three tracks on missing rings, and one net that other tracks
  cut. The repair of `b545d44` closes the cut net.

## Effect on full runs

We routed the boards again on the CPU of a laptop that other work also used, with a budget of 500 seconds, one run
each. The benchmark ran on a graphics card with 300 seconds, so the CPU runs get much less search. "Clean" means
connected and no routing error.

| Board | Open in KiCad, benchmark | Open now | Routing errors, benchmark | Now |
|---|---:|---:|---:|---:|
| `balancing-cube-motherboard` | 1 | 0 | 2 | 0 |
| `e-paper-climate-logger` | 3 | 0 | 0 | 0 |
| `mnt-reform2-trackball2` | 1 | 0 | 1 | 0 |
| `tobycm-divine-light-divine-light` | 2 | 0 | 0 | 0 |
| `sf-motion` | 4 | 1 | 0 | 0 |
| `composermidicv` | 9 | 4 | 0 | 0 |
| `mm32-clion-project` | 2 | 6 | 0 | 0 |

Four boards are clean now. `sf-motion` and `composermidicv` used all their time, so they need a run on a graphics
card.

`mm32-clion-project` is worse than the benchmark in KiCad's count, although the router's own count falls from 15 to 6. The benchmark gave
up 15 connections of the motor supplies at once, and pours joined 13 of them. Now these nets get tracks up to 1 mm
wide, which take the room of other nets.

A fair comparison gives another picture. With three connection orders on the same CPU and 300 seconds for each run,
KiCad finds 10, 9 and 10 open connections before this change, and 6, 5 and 2 after it. Each order is better. Three
orders cannot prove more than that: chance alone gives such a difference in 10 % of cases. The 2 of the benchmark came
from a graphics card, so this board needs a run there.

We also tried a last step that takes such a track out if a pour covers both of its pads and another connection is
open. It changed nothing on `mm32-clion-project` and `sf-motion`, so it is not in the code.

The repairs alone, on the saved boards, leave five more boards with no open connection and no new error:
`anthracite-anthracite-top`, `enkhbold470-neuromouse26-neuromouse26-v2`, `olimex-esp32-poe2`, `pica40` and
`sra-dev-board`. Only `olimex-esp32-poe2` needs this change for that. `blackmacro-hardware` keeps the errors of its
barcode. We did not route these boards again.

## Controls

Eight development boards that were clean in the benchmark: `clearbell-clearbell-v0-2-innen`,
`esp32-c3-iot-sensor-board`, `hardware-gatedriver`, `i3cblaster`, `machdyne-werkzeug`,
`oshw-recamera-series-recamera-2002-poe-board`, `otter-iron` and `rpi-rp2350a-minimal`. `scripts/compare_versions.py
stages` compares the rules, the maps, the connections and the first two rounds.

- On six of them all stages are the same, so the change does not touch their search.
- On `otter-iron` and `rpi-rp2350a-minimal` the maps differ. The only difference is that a mask opening now lets the
  net of its own pad in. Three connection orders on the CPU with a budget of 150 seconds gave these open connections
  in KiCad:

| Board | Before | After |
|---|---|---|
| `otter-iron` | 1, 2, 1 | 1, 1, 1 |
| `rpi-rp2350a-minimal` | 3, 5, 2 | 2, 1, 2 (the last from a later check) |

No control board is worse. The differences are within chance. The budget is too short for the CPU to finish these
boards.

In the third new run of `rpi-rp2350a-minimal`, KiCad's check did not end in 149 seconds, and once more not in 100 seconds.
Then the same file passed 7 of 7 checks in 6 to 27 seconds. The laptop had other work. We do not know the cause.

## Smaller vias

A smaller via for connections that stay open is a separate task. The analysis (`opens_with`) names no connection of
these 28 boards that a smaller via alone opens, before or after this change. It tests only connections with no way at
all, so it says nothing about congestion. The project allows a smaller via than the router used on these boards that
still have congestion:

| Board | Via used | Project minimum | Open connections that it could help |
|---|---|---|---|
| `twistedfields-rp2040-debugger` | 0.8 / 0.4 | 0.6 / 0.2 | `SWCLK` |
| `okhi` | 0.686 / 0.330 | 0.330 / 0.330, ring 0.178 | none by the ring rule: the via is at its minimum |
| `hair-electrolysis-machine-hardware` | 0.6 / 0.3 | 0.4 / 0.3 | `/Mcu/+1v1` (2), `/Mcu/FOOT_PEDAL`, `SWCLK` |
| `mikoto-nrf52840` | 0.5 / 0.3 | 0.45 / 0.3 | `USB_D-` (3), `USB_D+`, `BAT_I2C_SDA`, `PPH_VCC_CTRL`, `GND` |
| `asac-fc` | 0.5 / 0.3 | 0.4 / 0.25 | `/TX_2_PIO`, `GND` |
| `composermidicv` | 0.6 / 0.3 | 0.5 / 0.3 | `/midi_RX`, `GPIO24`, `SWCLK`, `XIN` of U1 (after this change) |
| `mm32-clion-project` | 0.6 / 0.3 | 0.45 / 0.2 | `HA`, `HO2`, `LO1`, `PA5`, `PB1`, `RST` (after this change) |
| `espion` | 0.6 / 0.3 | 0.45 / 0.2 | 18 of its 30, those with a way |

These are candidates. We did not test one of them with a smaller via.

## What remains

- **Congestion at RP2040 pins.** `twistedfields-rp2040-debugger` leaves `SWCLK` open in all four orders. The plan
  leads pins 23 to 26 outward beside each other, and the search then closes the way of pin 24. The designer led all
  four away in parallel. A second plan for a pin that stays open after the search could help `twistedfields`,
  `hair-electrolysis-machine-hardware` and `okhi`.
- **The grid beside drawn shapes.** The router keeps up to one cell more than the rule from openings, keep-outs and
  drawn copper. This closes 5 pins of `pocketmage-v36-keyboard`. Exact distances would change the maps of many boards.
- **Exceptions for a courtyard or a part.** The router does not evaluate `intersectsCourtyard` and
  `memberOfFootprint`. An isolation part with pads closer than the rule keeps its pads shut. Without the four rules of
  `espion` that have such an exception, its no-way count falls from 34 to 0. A next step: keep the names of these
  courtyards in `Rules.apart`, and leave out the larger clearance between two items inside the same one.
- **Track width rules.** `espion` has 13 errors against a `track_width` rule, which the router does not use.

## Open questions

- **Net class width.** On three boards a connection fits only below the width of its net class. The designer of
  `ukmarsbot` used about 1.0 mm for a class of 1.25 mm. The router narrows such a net only within 1 mm of a pad
  ([limitations](../LIMITATIONS.md)). Should it use a narrower track with a warning, or leave the connection open?
- **A rule that KiCad never applies.** Should the router keep a rule with `A.Net == 'name'`? It does so now, with a
  warning.
