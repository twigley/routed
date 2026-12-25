# Why a connection stays open

Status: design note, 2026-12-22. It is the groundwork for target 2 of the [research targets](RESEARCH_TARGETS.md), dense
boards that stop improving. The router now records one reason for each connection that it leaves open. The code is
`copperway/router/why.py`, and the fields are in the [reference](../REFERENCE.md#reasons-for-open-connections).

## What the code can prove

The search treats two kinds of cells differently ([Search time on dense boards](DENSE_BOARD_SPEED.md)):

- **Fixed obstacles** close a cell for good: pads, keep-outs, kept copper, the board edge and the rules.
- **Other nets' tracks and vias** only make a cell dearer during the negotiation. In the legalisation, which makes each
  route legal one by one, they close it too.

So two questions separate the causes. Is there a way past the fixed obstacles only? Is there a way around the other nets
too, as they are at the end? Both ask only whether a way exists, not how long it is. A step between two of the 8
neighbours of a cell may not cut a corner, so it reaches the same cells as steps between 4 neighbours. Connected regions
of cells therefore answer both questions exactly, without a search. A unit test compares the two on random maps.

The check looks around each end of the connection in growing boxes (1.5, 4 and 12 mm, then the whole board). A region
that touches no side of its box is all that the end can reach. This is a proof, and most blocked pads need only the first
box. Before the whole board, the check uses one map of the cells that are free for every net. If this map joins the two
regions, there is a way. All nets of a class share the map.

## Categories

The order of the table is the order of the tests. The first one that holds gives the category.

| Category | Test | What would help |
|---|---|---|
| `removed` | The via neck repair took the route away, and found no other | The rule, or the parts at the bus |
| `no_way` | No way past the fixed obstacles on the whole board, with the narrowest track and vias allowed in pads | Pin escape, rules, or a finer grid. More time cannot help |
| `no_via_spot` | A pad of a pour net has no place for a via, and its net has no other pad to join | Room beside the pad |
| `time` | The time limit came before the legalisation reached the connection, or during its searches | More time or a faster search |
| `way_left` | A legal way is inside the search window on the finished board | [One more try at the end](#what-the-router-does-with-them-at-the-end) |
| `outside_window` | No way in the search window, or a legal way only outside it | A larger window: the last try searches the whole board |
| `ripped` | It had a path without conflicts when the negotiation ended. The legalisation took it for another connection | A better choice of what to rip |
| `congestion` | Other nets hold the way, and it was still in conflict when the negotiation ended | Layer assignment, via positions, order, placement |
| `unknown` | The time for the analysis ended | Nothing: the count only shows what is missing |
| `settled` | Only in KiCad's list: the router joined the connection, but KiCad finds it open | Look at the pours |

`time` comes before the tests on other nets, because an unfinished board has routes that later steps would move. The
field `legal_way_now` still says whether a legal way was there.

## Details for each cause

- **`no_way`** gives the closed end, the size of its pocket (how far from the pad a track can go), and the obstacles
  around it. `where` is `pad escape` for a pocket of up to 1 mm, else `area`. `opens_with` lists the single changes that
  let a track out of the pocket. The check draws the maps of the pocket again with half the cell size, half the track
  width, half the clearance or half the via size. So a pad that the grid closes differs from a pad that the rules close.
  A list with no entry means that no single change is enough. `null` means that the test did not run.
- **`congestion`, `ripped`, `time`** give the nets that hold the way. One more search finds the path with the least
  overlap, and the report names the connections that it runs into. `where` is `pad escape` if the overlap comes within
  1 mm of an end of the path, else `channel`.

## No change of a route

The analysis starts after the board file is written, and it puts back all that it touches. During the run the router
only counts searches and marks a connection that it rips or does not reach.

We routed boards with this change and with commit `c931508`, on the CPU, with a fixed number of rounds and no time limit.
All paths, all rounds and all written tracks and vias were the same (compared by hash):

| Board | Rounds | Open | Time before (s) | Time with the change (s) |
|---|---|---|---|---|
| `ecc83` | 6 | 0 | 42.8 (first start of the CPU kernels) | 7.9 |
| `si` | 7 | 0 | 12.8 | 12.6 |
| `pic_programmer` | 30 | 0 | 185.8 | 189.2 |
| `pic_programmer`, at most 3 rounds | 3 | 0 | 134.6 | 138.8 |
| `otter-iron` | 4 | 5 | 142.5 | 147.0 |

This is one run of each, on a laptop that other work also used. The differences of 2 to 3 % are not explained: the change
adds only counters to the search. Measure them again on a quiet machine. The change was not tested on CUDA.

## Time

The analysis has its own time limit: 5 % of the budget, at least 3 and at most 30 seconds. The categories come first, then
the details. It is in addition to the budget, like the KiCad check. `timing_s.explain` gives the time that it took.

Measured on the CPU of a laptop that other work also used:

- `otter-iron` with 5 open connections: 4.5 seconds. With 1 open connection: 1.3 seconds.
- `twistedfields-rp2040-base` after a run of 60 seconds, with 462 open connections: 30 seconds for all categories and
  details, with an older version of the analysis.
- `pocketmage-v36-keyboard` with a budget of 180 seconds: all categories came within the limit of 9 seconds, but not all
  details.
- The first question alone, for all 1426 connections of `cm4-baseboard`: 59 seconds. For the 1058 of `zynq-som-pinguz`:
  58 seconds.

## The time limit inside a round

The router checked its time limit only between negotiation rounds. One round of `classic-repair-toolbox` overran a
300-second budget by about 290 seconds. Now no batch starts after 90 % of the budget. The connections of the batches left
keep the paths that they had, so the occupancy stays correct, and the legalisation has the last 10 %. The round has a
`cut` count in `rounds`. A negotiation still ends between rounds at 80 %, so a round that ends before 90 % runs as before.

One search can still overrun, because the relaxation loop of the Rust core does not know the limit. The change is small,
but it needs a new build of the core and a test on CUDA, so it is not done:

1. Add a `seconds_left` argument to `relax` in `rust/pcbroute-core/src/lib.rs`. Read a clock after each
   `cuStreamSynchronize` (every 4 to 32 rounds of the relaxation) and leave the loop when the time is over.
2. Pass `DEADLINE - time.monotonic()` from `grid.relax`. `search` already treats a stop after the deadline as "not
   proved".
3. Raise `abi()` in `lib.rs` and `ABI` in `router/core.py` to 3, and build the core again on each machine.

## What the first boards say

Three boards ran with the full command on the CPU of a laptop, with a budget of 180 seconds. This is far too short for
them, so `time` is large. The next useful result is the same count after a run on a graphics card.

| Board | Open in the router | Open in KiCad | Reasons for KiCad's rows |
|---|---|---|---|
| `twistedfields-rp2040-base` | 449 | 423 | 78 `time`, 5 `settled`, 340 `unknown` (an older version of the analysis reached its limit) |
| `pocketmage-v36-keyboard`, run 1 | 188 | 133 | 27 `no_way`, 99 `time`, 7 `settled` |
| `pocketmage-v36-keyboard`, run 2 | 208 | 156 | 27 `no_way`, 1 `outside_window`, 120 `time`, 8 `settled` |
| `multichannel` | 16 | 16 | 16 `no_way`: the parts lie outside the board outline |

`otter-iron` with 240 seconds left one connection open: `congestion` at the escape of pad U4.29, between `USB_N` and
`USB_P`.

`no_way` does not depend on the routing, so we also counted it for every planned connection of six boards, without a run.
More time cannot close these connections:

| Board | Connections | `no_way` | Cause |
|---|---|---|---|
| `pocketmage-v36-keyboard` | 345 | 50 | 43 of them: a copper shape drawn on the pad's own net |
| `ottercast-audio-v2` | 573 | 17 | Escape between the balls of a ball grid array (U1) in the cases examined. 15 open with a narrower track or a smaller clearance |
| `zynq-som-pinguz` | 1058 | 3 | `+1V35` at a ball of U1. A narrower track, clearance or via opens it |
| `zynq-sdr-dongle` | 1075 | 5 | 3 between pads, 2 at the board edge |
| `cm4-baseboard` | 1426 | 0 | The open connections there have another cause |
| `butterstick` | 1089 | 0 | The open connections there have another cause |

The result for `pocketmage` was a limit of the router, not of the board. The designer drew the power areas as copper
shapes over the pads. `Grid` closed the cells around each shape for all nets, also for the net of the shape, so a track
could not leave these pads. The router now lets a track cross a shape of its own net, or run beside it. The table shows
the counts from before this change. The count for `pocketmage` is now 9.

### Which drawn copper a track may touch

We drew each case on a small board with a 0.2 mm clearance, and ran the design rule check (DRC) of KiCad 10. "Beside"
means a gap of 0.05 mm.

| Shape | Track of the same net | KiCad's DRC | The router |
|---|---|---|---|
| Drawn on the board, with the net of the pad under it | Over it, beside it, or with its end in the shape only | No error. The pads count as connected | Open |
| Drawn on the board without a net, over a pad | Over it, or with its end in the shape only | No error. The pads count as connected | Open for the net of the pads under it, if they have one net |
| Drawn on the board with a net, over no pad | Over it, or beside it | No error. If no track touches the shape, KiCad lists the shape itself as open | Open |
| Drawn on the board without a net, over no pad | Beside it | Clearance error | Closed |
| Drawn on the board, over a pad of another net too | Over it | Clearance error | Closed |
| In a footprint, over its pad or not | Over it, or beside it | Clearance error | Closed |
| In a net tie (`net_tie_pad_groups`) with pads of one net | Over it, or beside it | No error. The pads count as connected | Open |
| In a net tie with pads of two nets | Over it, or beside it | No error, but a track that ends in the shape does not connect | Open around each pad for its net, else closed: the map holds one net for each cell |
| In a footprint that only its name calls a net tie | Over it, or beside it | Clearance and short errors | Closed |

Three boards routed on the CPU, with KiCad's DRC, show no new error: `i3cblaster`, `2dof-tilt-platform-ecad` and
`bread-modular-4mix`. `pocketmage` then has 25 mm of track over such shapes. Its remaining errors were there before: they
are at the drawn rings of the switches SW2 and SW8, which are footprint copper over their own pads, and at the thermal
spokes of U5.

A track of another net beside a shape is a clearance error, so other nets keep the full clearance. KiCad also accepts a
via of the same net in a shape on the board, but the router still keeps vias out of all drawn copper.

## What the router does with them at the end

Status: 2026-12-24, measured on the CPU only. A trial on a graphics card must show the real gain.

### Before this change

- A new negotiation for the open connections started only in the first half of the time budget. It ended after three misses.
- After that the router tidied the tracks and stopped. No step tried an open connection again. A pass that moved tracks could
  open a way that nobody used.

How often this occurs: the [second run of 2026-12-23](BENCHMARK_2026-12-23.md) on a graphics card, without the boards of
the new held-out list. 41 of 85 boards had open connections, with a budget of 300 seconds.

- `way_left`: 40 connections on 17 boards. On `buspirate5-rev10` (1) and `hackrf-one` (5) it was the only reason.
- `outside_window`: 29 connections on 12 boards.
- Time left: 19 of the 41 boards ended with at least 30 seconds left. On 15 of these, some open connections had another
  reason than `no_way`.

### Now

1. **The last try** (`Router._last_try`) comes after the passes that move tracks and before the repair of the pours. Each open
   connection is searched again around everything on the board, and then on the whole board. No other track moves. The
   step has at most 5 % of the budget.
2. **The time left** (`Router._spare_time`). If connections are still open, the router goes back to the legal board from
   before the tidying. It routes the open connections in a random order. Each one may remove tracks in its way, and these
   find another way. The state with the fewest open connections stays. The step ends after 12 orders without a gain.

**The result is not worse.** The finished board is kept in memory. A new state gets the same tidying, and replaces it only
if it then has fewer open connections, no pass failed, and the time limit is not over. The count is the one of the router.
KiCad's count and its errors come later, so they are not part of this test.

**The time limit holds.** The step leaves 1.5 times the time that the tidying took. A board with all connections
routed runs neither step.

### Measurements on the CPU

**The same saved state.** We routed each board for 200 seconds (`okhi`: 240) and saved the legal state. Then each step ran
from it: the last try once, on the tidied board, and the time left for 90 seconds (`okhi`: 60). This is the count of the
router before the second tidying. The last two columns are separate tests, not a sequence.

| Board | Open | Open after the last try | Open after the time left |
|---|---:|---:|---:|
| `okhi` | 2 | 2 | 1 |
| `faderbuddy` | 1 | 0 | 0 |
| `mm32-clion-project` | 6 | 6 | 2 |
| `asac-fc` | 1 | 1 | 1 |
| `twistedfields-rp2040-debugger` | 2 | 2 | 1 |
| `mikoto-nrf52840` | 9 | 9 | 4 |
| `antmicro-m2-pcie-adapter` | 14 | 14 | 10 |
| `bm-badge-purplewizard-art-spells` | 24 | 24 | 10 |
| `composermidicv` | 14 | 13 | 2 |
| `hair-electrolysis-machine-hardware` | 10 | 7 | 9 |
| `fcd-0003-1s-xplorer64` | 150 | 137 | 80 |
| `open-espilot` (4 of 6 are `no_way`) | 6 | 6 | 6 |

The states with many open connections had no time to finish on the CPU. So a part of their gain is only the unfinished
legalisation, and says little about a graphics card. `okhi`, `faderbuddy` and `open-espilot` ran with earlier versions of
the steps.

**Complete runs** of both versions, one run each, with KiCad's check, `--iters 15 --budget 300`. The limit of 15 rounds
leaves time at the end, which a CPU run seldom has.

| Board | Open in KiCad: before, now | Search time (s): before, now | What the new steps did |
|---|---|---|---|
| `mm32-clion-project` | 6, 4 | 196, 288 | The time left connected 2 |
| `mikoto-nrf52840` | 8, 7 | 232, 225 | The last try connected 1. No time was left for more |
| `okhi` | 1, 1 | 74, 127 | 12 orders without a gain. The finished board stayed |
| `twistedfields-rp2040-debugger` | 1, 1 | 272, 291 | No gain in the last try. No time was left for more |
| `faderbuddy` | 0, 0 | 44, 47 | Not used |
| `adeptble` | 0, 0 | 93, 85 | Not used |
| `otter-iron` | 0, 0 | 240, 234 | Not used |

The routing errors did not change: 1 on `okhi` (a starved thermal), 0 on the others. The track length and the number of vias
were the same on the five boards without a gain. A last limit inside each search of the last try came after these runs.

## Limits

- `no_way` is a proof for the router's grid, its narrowest track, and the via of the net's class. It is not a proof that
  a person cannot route the pad: `opens_with` containing `finer grid` says where the grid is the cause.
- A connection has one category, but causes can add up. A pad with one tight escape that another net uses is
  `congestion` with `where` = `pad escape`.
- The nets that hold the way come from one path with little overlap. Another path can run into other nets.
- KiCad can pair the open pieces of a net differently from the router. `match` says how close the pairing is.
