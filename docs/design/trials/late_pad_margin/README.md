# Trial: the smaller margin at round pads, only at the end of a run

Status: ended, 2026-12-25. The step **failed its trial** and is not in the router. For developers. The text below describes the change that
[`late_margin.patch`](late_margin.patch) holds, for commit `86bee23`. The result is [at the end](#result).

**The question.** The [pad margin trial](../pad_margin/README.md) found that the router keeps 0.01 mm of fixed margin at each pad, and that 0.001 mm is
enough at a round pad. Used for all nets from the start, the smaller margin opened pads (`no_way` fell from 14 to 8 on `cynthion`, and from 9 to 0 on
`zynq-som-pinguz`). But the boards got worse: the new paths competed with other nets, and the open connections rose by 6 %.
Can the smaller margin be used only for the connections that are still open at the end, so that it cannot disturb the rest of the board?

## The design

The step works as the [smaller via](../small_via/README.md). The code is in `copperway/router/late_margin.py`. `Router._run` calls it in the last step
(`smaller_vias` in `route.py`), after `last_try` and `spare_time`.

1. **Normal routing does not change.** The search, the passes and the time left run with the margin of 0.01 mm at all pads, as before.
2. **The step starts only if a connection or a pad is still open and the board has a round pad.** A complete board does no work, and the maps are not drawn.
   A round pad is a plain circle (`grid.round_pad`): no custom shape, no oval or rectangle, no non-plated hole, no pad without a ring on some layers.
   Pads of other shapes keep 0.01 mm. The [clearance proof](../pad_margin/README.md#proof-of-the-clearances) covers round pads only.
3. **Late maps.** `Grid._raster` draws the maps again, with `ROUND_SLACK` (0.001 mm) in place of `SLACK` (0.01 mm) at round pads. The step uses
   them for two maps: the narrow track (`owner_n`) and the via (`owner_vs`). The map for the full track width (`owner_t`) stays as it is.
   The escapes of fine-pitch pins and the cells where a track ends at a pad are put in again as in the normal maps.
4. **The connections.** Each open connection tries once more, with the via of its net class, strictest via raster first, around all finished copper.
   The step moves and removes no track. The normal maps come back at the end of the step (`LateMaps.restore`, also after a failure or a stop).
5. **The smaller via.** The order is:

   | Order | Margin | Via | Moves others |
   |---|---|---|---|
   | 1 | smaller at round pads | of the net class | no |
   | 2 | normal | smaller (`small_via.connect`, as before) | up to 4, under its own rule |
   | 3 | smaller at round pads | smaller | no |

   Reasons: step 1 comes first because a via of the net class costs the user nothing, and a smaller via can cost more at the fab. Step 2 stays as it is, so
   that a board that the smaller via closes does not change. Step 3 runs only if step 2 made no smaller via: both steps add three levels to the list of via maps
   (`Grid.owner_vs`), and the list holds one set of sizes. Step 3 moves no other connection, so that copper of other nets never gets the smaller
   margin. If step 2 made a smaller via, step 3 does not run: this is a limit, not a proof that it would not help.
6. **Result.** The passes after the step (planes, via necks, length groups, pairs, widening) run as after the smaller via. If the open count has not
   fallen after them, the finished board comes back (`small_via.take_back`). So the open connections never rise.

### Why the full-width map stays

A cell that only the late map frees is a cell where the narrow track fits and the full width does not. The router reads the width of each cell of a path
from the full-width map (`Router._levels`), and the writer uses it. With the full-width map as it is, the writer gives these cells the narrow width, as the step
did. The footprints that are cached for the connection stay valid. The cost: where the narrow width is smaller than the normal width, the new track is narrow near the pad. Nets with a required width
get no room from the step beside round pads.
(The [pad margin trial](../pad_margin/README.md#proof-of-the-clearances) measured wide tracks separately.)

### What the later steps do

The later steps run with the normal maps. This is checked in `tests/test_late_margin.py`:

- **Straightening, via removal, `last_try`, `spare_time`** run before the step. They never see the late copper.
- **Planes, via necks, length groups, pairs, widening** run after it. They do not re-route a finished connection, except a via neck or a pair that must
  change. If such a pass finds no way for it on the normal maps, the connection becomes open again, the open count does not fall, and `take_back` restores the
  board. Widening reads the full-width map, so it does not widen the new cells (they stay narrow).
  `tests/test_late_margin.py` runs widening, tuning and plane repair on a board with a connection that the step made: the path stays.
- **Repair after KiCad's check** (`rejoin.py`) adds tracks with the normal maps. It works on the written copper and does not use the router's old paths.
- **The check of KiCad** sees real geometry. Test: a board where only the late margin joins a connection, and `kicad-cli` finds no error at the new track.

No later step uses the smaller margin for copper of other nets, because the maps are the normal ones when it runs.

## Local evidence

All on this computer, CPU, no GPU.

**Tests** (`tests/test_late_margin.py`):

- A gap of 0.566 mm between two round pads (the normal margin needs 0.5745 mm, the smaller one 0.5565 mm): the connection stays open with the step off and
  joins with the step on. With a gap of 0.54 mm, it stays open. With rectangular or oval pads of the same gap, it stays open.
- A complete board gives the same items and the same file (without the random ids) with the step on or off, and no late map is drawn.
- The maps are the same objects and values after the step. The late maps hold the same nets in their cells, only fewer blocked cells.
- The measured clearance of the new track to the pads is at least the rule minus 0.5 µm, and below the rule plus the normal margin.
- KiCad 10 finds no error at the track, and no open connection.
- The step ends at a stop and when the margin is not needed.

**Real boards, CPU, own pads only.** Method: each board is loaded with no routes. The check of the pad margin trial counts the `no_way` connections with the normal maps and
with the late maps. Then each connection that the late maps open is routed, first with the normal maps (it must fail), then with the late maps
(`late_margin._alone`). The written copper goes to KiCad 10 for its design rule check, and its clearance to the pads is measured on the layer of each track.

| Board | `no_way`, normal | `no_way`, late | Joined with the normal maps | Joined with the late maps | Conflicts | New KiCad errors |
|---|---|---|---|---|---|---|
| `cynthion` | 14 | 8 | 0 of 6 | 6 of 6 | 0 | none |
| `zynq-som-pinguz` | 9 | 0 | 0 of 9 | 9 of 9 | 0 | 2 `malformed_courtyard`, not about the tracks |
| `olimex-gatemate-a1-evb` | 10 | 4 | 0 of 6 | 4 of 6 | 0 | none |
| `machdyne-kolsch` | 1 | 1 | not needed | not needed | | |

The counts are those of the pad margin trial. The maps take 1 to 8 seconds to draw on the CPU. On `olimex-gatemate-a1-evb`, 2 of the 6 connections that the count opens
did not join: the count allows a via at any level, and the step may stop earlier. `ebaz4205` was not run. The tightest track to a pad on
`olimex-gatemate-a1-evb` is 0.1205 mm, with 0.1118 mm of rule at the default class. These runs did not run the passes after the step, and they used no time limit.

**Not a test of the gain.** A routed board on the CPU needs more time than the limit that the project uses. `machdyne-kolsch` with 600 s on four CPU threads still
had 156 open connections that the time limit cut (not conflicts), so the step joined 103 of them as a normal search would, and its result says nothing about the margin.
The gain on a board that the GPU finishes is the question of the proposed trial.

## The trial of the routes

It follows the [trial of the smaller via](../small_via/README.md) and the
[trial of the pad margin](../pad_margin/README.md#trial-of-the-routes).

**The arms.** Old is commit `86bee23`. New is the commit that holds `late_margin.py`. Nothing else differs. Three orders, 300 s, the same card for
both arms of a board. The step for the smaller via keeps its own reserve: the new
step ends before it. `cynthion`, `zynq-som-pinguz`, `ottercast-audio-v2` and `hw-pdnode-600-pro` run on rented A10 cards
([`scripts/modal_trial.py`](../../../../scripts/modal_trial.py)). The other boards run on a laptop with a card of 8 GB. If rule 1 already fails on the first
two boards, the trial stops.

**The boards.**

- Boards with `no_way` at round pads, which the pad margin trial opened: `cynthion`, `zynq-som-pinguz`, `olimex-gatemate-a1-evb`, `ebaz4205`.
- Boards that stayed worse or the same there: `kimchi-micro`, `machdyne-kolsch`, `machdyne-sechzig-mx2`, `ottercast-audio-v2`, `hw-pdnode-600-pro`,
  `glasgow-revc3`, `twistedfields-rp2040-base`, `pocketmage-v36-keyboard`.
- Boards that are complete now: `controlpanelv3s`, `open-can-keypad` and `tzarc-ghoul`. On these, the stages must be the same in both arms, and the
  step must not start.

**The rule, written before the first run.** Keep the step only if all of these hold:

1. The open connections of all boards together do not rise (mean over the orders, KiCad's count; where KiCad stops at 499, the count of the router). Those of `cynthion`
   and `zynq-som-pinguz` together fall by 5 or more.
2. No board gets worse by more than the larger of 0.5 and the spread of the old arm, in open connections and in routing errors. By design the step cannot raise the
   open count, so a rise points to the time that the step takes from the passes before it (up to 15 s of 300 s) or to a fault.
3. No board that connects in all orders with the old arm has an open connection or a routing error in two or more orders with the new one.
   On the complete boards, the `STAGE` lines are the same in both arms, and the report has no `joined_by_smaller_margin`.
4. The total of the routing errors does not rise by more than 1, and the number of clearance errors does not rise on any board (the control of the proof).
5. No run has a `step_failures` entry for the new step.

**What to count in the table, besides the rule.** `joined_by_smaller_margin` and `joined_by_smaller_vias` for each run, the seconds that the step took, and the
number of boards where the step won nothing.

**What the trial cannot show.** The step runs once, on a finished board. A gain on the boards above does not say that the step is worth more time, or that
a margin of 0.001 mm is safe at pads of other shapes. A custom pad with arcs needs a list of exact shapes first.

## Result

**The step fails rules 1 and 2.** Rule 1 failed on its two boards, so the trial stopped there, as planned. [`rows.jsonl`](rows.jsonl) has the runs.

| Board | Open, old | Open, new | Joined by the step |
|---|---|---|---|
| `cynthion` | 14, 14, 14 | 12, 14, 14 | 2, 0, 0 |
| `zynq-som-pinguz` | 52, 60, 60 | 48, 53, 62 | 1, 5, 3 |
| `ottercast-audio-v2` | 27, 29, 27 | 32, 29, 34 | 1, 1, 1 |

- **Rule 1:** `cynthion` and `zynq-som-pinguz` fall by 3.7 together. The rule asks for 5. The three boards together do not fall (99.0 to 99.3).
- **Rule 2:** `ottercast-audio-v2` rises by 4, and its spread is 2.
- Nine other boards have one order each, from a laptop: 550 to 530 open connections. Two of the nine rise. One order is too little to judge, and the
  trial stopped before the others. Some of these rows have no reasons (`why`), because of a fault in the
  first version of the step that the patch no longer has. `hw-pdnode-600-pro` and `tzarc-ghoul` have no result.

**Why it helps so little.** On the empty board, 6 connections of `cynthion` and 9 of `zynq-som-pinguz` get a way. At the end of a run, other tracks fill most
of these ways: `no_way` falls only from 14 to 13.3 and from 9 to 8 on average. We did not find out why `ottercast-audio-v2` gets worse. The step can take up to 15 s from the passes
before it, and two runs of this board also differ by chance.

**With the [first trial](../pad_margin/README.md), both ways to use the smaller margin fail:** for all nets from the start, and only at the end.

**A fault that the trial found.** New hole clearance errors on `ottercast-audio-v2` did not come from the step: the old version has them too. The router let a smaller via come
0.004 mm too near a normal one. The distance counted the hole of the first via to the copper of the second one, but not the other way round. The router now counts both.
