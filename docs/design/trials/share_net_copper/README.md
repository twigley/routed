# Trial: connections share the copper of their own net during the negotiation

Status: **failed, and not in the router** (2026-12-26). 13 boards have 9 % fewer open connections together, but one board got worse by more than the limit, and three others
rose where two were allowed ([result](#result-with-the-fixed-version-failed)). The code is in [a patch](share_net_copper.patch). The fix for the
[loose track ends](../loose_ends/README.md) that this trial found is in the router. For developers.

**The question.** 45 % of the open connections that other nets block are on nets with three or more pads
([count](../saved_board_counts/README.md#question-a)). Do these nets take less room, and do more connections close, if a connection prefers the
tracks that its net has already? This is technique B of the [academic papers](../../research_2026-12/ACADEMIC_PAPERS.md#2-techniques-most-worth-taking).

**The short answer.** It is not safe on all boards, and chance can explain the gain. The three boards that it can help fall from
70.7 to 55.5 open connections. `machdyne-kolsch` rises from 4, 4, 4 to 3, 8, 3.

## What the router did before

A net with N pads becomes N - 1 connections, each between two fixed pads (`_mst`). "Negotiation" is the phase in which paths may overlap at a price
that rises each round. The [tests](../../../../tests/test_net_copper.py) prove the main rows on a small board with a net of three pads.

| Question | Answer |
|---|---|
| Can a path cross or follow a track of its own net? | Yes. The net's own footprint is taken out of the count of other nets (`_others`), so it is never a conflict |
| Is a cell with a track of the own net cheaper? | No. It costs 1.0, the same as an empty cell. So two paths share cells only by chance or under pressure |
| Can a path start or end on a track of its own net? | No, only on its two pads. After the negotiation it can, see the last row |
| What happens to the others when one connection is ripped? | Nothing. Each path goes from pad to pad, and a shared cell is in both paths |
| Who joins the copper of a net? | `_improve`, after all routes are legal. It skips a net that has an open connection, so an open net never gets this pass |

## The change

`_share_own` (in the patch) changes the price maps after the kernel or PyTorch has made them. The Rust core is the same.

- **The price.** A track cell or a via of another connection of the same net costs `OWN_COST` times its normal price. The trial uses 0.2.
- **Paths stay whole.** Each path still goes from pad to pad. The net pays almost nothing for the shared part, so the result is close to a branch.
  Ripping one connection cannot open another one, and no list of dependencies is necessary.
- **Not in a conflict.** A cell where the net's copper runs into another net keeps its full price.
- **Where it applies.** From the first round until the tracks are straightened, and in the tries with spare time. Then `_improve` works as before.
- **Which nets.** Nets with two or more connections. Not pairs, because the two tracks must stay side by side. Not nets with a plane, because
  each pad keeps its own via.
- **The switch.** `COPPERWAY_OWN_COST=0.2` turns it on. The default is 1: no change. The router no longer has this switch.

**Why not in a conflict.** We tried the low price on all cells of the own net too. On `fcd-0003-1s-xplorer64`, 63 connections had a
conflict after 24 rounds, against 48 with the rule above. After 30 rounds it was 48 against 43. The probable cause: two connections of a net hold each other in a place that another net needs.

## Measurements on the CPU

### The room that the nets take

`fcd-0003-1s-xplorer64`, the same number of rounds, one order. 220 of its 254 connections are on the 52 nets that can share. "Shared" is the part of the path
cells that another connection of the net also uses. "Room" is the number of cells that these nets close for others.

| Round | Conflicts, old | Conflicts, new | Shared, old | Shared, new | Room, new against old |
|---|---|---|---|---|---|
| 1 | 208 | 209 | 0.1 % | 1.9 % | -0.8 % |
| 6 | 162 | 157 | 0.3 % | 3.3 % | -0.2 % |
| 11 | 71 | 78 | 1.1 % | 4.0 % | -2.1 % |
| 21 | 44 | 50 | 1.6 % | 5.2 % | -1.7 % |
| 30 | 40 | 43 | 1.6 % | 5.1 % | -1.0 % |
| 50 | 27 | 32 | 1.7 % | 5.7 % | +0.5 % |
| 70 | 20 | 30 | 1.5 % | 5.6 % | +0.4 % |
| 101 | 15 | 29 | 1.7 % | 5.6 % | +0.2 % |

The nets share three times as much copper, but their room falls by 2 % at most, and later it does not fall. From about round 35 the conflicts of the new
version hardly fall. A possible reason, not tested: the spanning tree is short already, so there is little copper to save.

### Whole runs

One order each. "Silent" counts the nets that KiCad finds open although the router has a path for all their connections. Nets with a plane are not in it.

| Board | Open, old | Open, new | Routing errors | Rounds, old and new | Length, old and new | Vias, old and new | Silent |
|---|---|---|---|---|---|---|---|
| `esp32-c3-iot-sensor-board` | 0 | 0 | 0, 0 | 6, 6 | 344 mm, 346 mm | 68, 67 | none |
| `otter-iron` | 0 | 0 | 0, 0 | 457, 589 | 717 mm, 704 mm | 89, 90 | none |
| `fcd-0003-1s-xplorer64` | 3 | 8 | 0, 0 | 117, 101 | 7,100 mm, 7,789 mm | 434, 474 | none |

The budget was 900 s, and 2,400 s for `fcd-0003-1s-xplorer64`. Read its result with care:

- On a GPU, the old version leaves 18, 5 and 20 connections of this board open in three orders. So 3 against 8 is inside the normal spread.
- The computer did other work during these runs. A first run of the new version, with much other work beside it, made 56 rounds and left 15 open. It does not
  count. For the run in the table, the computer did no other work of ours. The old run had some beside it, and still made more rounds.
- KiCad and the router name the same number of open connections in all runs.

### Nets with two pads

- [`two_pads.py`](two_pads.py) routes only the nets with two pads of a real board. Paths, tracks and vias are equal with and without the change:

  | Board | Nets | Result |
  |---|---|---|
  | `c5vrx` | 12 | equal |
  | `esp32-c3-iot-sensor-board` | 13 | equal |
  | `otter-iron` | 24 | equal |
  | `fcd-0003-1s-xplorer64` | 34 | equal, one connection open in both |

  A first run on `fcd-0003-1s-xplorer64` was not equal: the laptop slept for 51 minutes in the first arm, so that arm probably ran out of time. The other arm gave the
  same result as the second run, which took 323 s
  and 339 s of 1,800 s. On `antmicro-m2-pcie-adapter` we stopped the check after 25 minutes with no result.

- The stages of `si` are equal with the change on, because no net there can share. With the default, the stored stages of both boards in
  `tests/test_compare_versions.py` are unchanged.
- The tests also compare whole runs with a pair of three pads and with a plane net of four pads: the paths are equal.

## First step on a graphics card

A laptop with a card of 8 GB, three orders, 300 s. "Old" is the router without the change. "New" has the price 0.2.
[`rows_gpu.jsonl`](rows_gpu.jsonl) has all 18 runs.

| Board | Open, old | Open, new | Routing errors, old | Routing errors, new |
|---|---|---|---|---|
| `fcd-0003-1s-xplorer64` | 18, 5, 20 | 3, 11, 13 | 0, 0, 0 | 0, 0, 0 |
| `ottercast-audio-v2` | 33, 37, 33 | 35, 30, 34 | 4, 0, 4 | 0, 4, 4 |
| `twistedfields-rp2040-base` | 15, 11, 17 | 13, 7, 11 | 0, 0, 0 | **1, 2**, 0 |
| Together (mean) | 63.0 | 52.3 | 2.7 | 3.7 |

- The limit of this step holds: the open connections fall by 10.7, and 5 were asked.
- It is not proof: on `fcd-0003-1s-xplorer64` the old arm alone goes from 5 to 20, and that board gives 5.3 of the 10.7.
- Rule 2 breaks: `twistedfields-rp2040-base` has loose track ends (`track_dangling`) in two orders, and none in the old arm.

## The loose track ends

**The cause is older than the sharing.** After the routing, `_improve` lets a connection end on the track of another one of its net. Later passes could leave
such an end on nothing, in two ways:

1. **Old ends stay allowed.** `_improve` searches from all copper on one side of the net. The connection kept all these cells as its allowed ends. When
   the other copper moved later, a new path could start at a place without copper. `_unvia` and `_tighten` did this.
2. **The track below moves away.** The step for smaller vias moved a track, and did not look at what ends on it.

A third case has nothing to do with these two. When the router merges two vias that are too close, the rest of a track past the via that stays joins nothing.

**The proof.** [`loose_ends.py`](loose_ends.py) routes random crowded boards of 12 nets with 5 pads on the CPU, and names the pass that leaves an end loose.
The table has the first 24 boards.

| | Price 1, before | Price 0.2, before | Price 1, fixed | Price 0.2, fixed |
|---|---|---|---|---|
| Runs with a loose end | 5 | 8 | **0** | **0** |
| Loose ends left by `_unvia` | 0 | 1 | 0 | 0 |
| Loose ends left by `_tighten` | 1 | 4 | 0 | 0 |
| Loose ends left by the smaller vias | 8 | 6 | 0 | 0 |
| Connections with an allowed end that has lost its copper | 126 | 135 | **0** | **0** |
| Open connections of the router | 314 | 321 | 315 | 325 |
| Joined by smaller vias | 34 | 33 | 30 | 27 |

**Why sharing makes it more common.** `_improve` moves more connections (138 against 130), because shared tracks leave more to shorten. In 45 less crowded boards it is
373 against 309, and 298 against 199 connections have an old end. So more connections depend on the copper of others. The difference in the loose ends
themselves (8 runs against 5) is too small to prove it.

**On the saved boards of the first step.** Two of the three loose ends are on `+3V3`, and one is the rest of a `GND` track past a merged via. The saved boards do not say
which of the two faults made the ends on `+3V3`.

**The fixes.** They also change routes without sharing.

- A connection that `_improve` moves keeps only the ends that it has (`route.py`).
- The smaller vias, the repair of the planes and the length bumps keep each point where another connection ends, or they leave the track where it is (`_hung` and `_holds`
  in `route.py`). So a smaller via now joins fewer connections: some of the joins before had left the end of another track on nothing.
- [`trim.py`](../../../../copperway/router/trim.py) cuts off what is still loose, before the board is written. It takes away only copper that nothing of the net
  needs. Kept copper does not change, and ends in pads, vias, pours and shapes stay. On the two saved boards, KiCad's `track_dangling` falls from 1 and 2 to 0 and 0, and the
  open connections stay at 13 and 7.

## Next trial, with the fixed version

**The arms.** "Old" is the commit that adds `trim.py`. "New" is the same source with the default of `COPPERWAY_OWN_COST` in `route.py` changed from `"1"`
to `"0.2"`. Both have the fixes, because they change routes without sharing too. Three orders, 300 s, each board and order on one machine for both arms, and a
new folder for the results. The rows above do not count: they come from the version with the fault.

**The boards, all 13.**

- **It can help:** `ottercast-audio-v2`, `twistedfields-rp2040-base`, `fcd-0003-1s-xplorer64`.
- **Dense, it can help or harm:** `glasgow-revc3`, `moteus-r5`, `machdyne-kolsch`, `machdyne-sechzig-mx2`.
- **Complete now or almost, it can harm:** `open-can-keypad`, `gekkio-gb-bench-g1`, `mushak-micromouse`, `controlpanelv3s`, `otter-iron`, `tzarc-ghoul`.

`luxdmx` is not in the list: all its open connections are `no_way`, so shared copper frees nothing there.

**The rule, written before the first run of this version.** Turn the change on only if all of these hold:

1. The open connections of all boards together fall (mean over the orders), and those of the three boards that it can help fall together by 5 or more.
2. No board gets worse by more than the larger of 0.5 and the spread of the old arm, in open connections and in routing errors. At most two boards rise in open
   connections within that limit.
3. No board that connects in all orders with the old version has open connections in two or more orders with the new one.
4. The total of the routing errors (mean over the orders) does not rise by more than 1.
5. No net is silent in the new arm if it is not silent in the old arm of the same board and order. A net with a plane does not count.
6. No run of either arm has a `track_dangling` error on our tracks. If one has, the fix is not complete: stop, and look at that board first.

If the change passes, the new default changes the stored stages of `ecc83`. Put the new values into `tests/test_compare_versions.py` in the same commit.

The fixes also change routes without sharing. So before a push, compare "old" with the version before the fixes, as the
[benchmark protocol](../../BENCHMARK_PROTOCOL.md#before-a-push-that-changes-routes) asks.

## Result with the fixed version: failed

A laptop with a card of 8 GB, 13 boards, three orders, 300 s, 78 runs. [`rows_gpu_13_boards.jsonl`](rows_gpu_13_boards.jsonl) has all rows.

| Board | Open, old | Open, new |
|---|---|---|
| `fcd-0003-1s-xplorer64` | 18, 10, 20 | 3, crash, 16 |
| `ottercast-audio-v2` | 29, 42, 38 | 35, 32, 34 |
| `twistedfields-rp2040-base` | 16, 13, 17 | 10, 12, 15 |
| `glasgow-revc3` | 42, 38, 37 | 42, 41, 36 |
| `moteus-r5` | 20, 17, 15 | 16, 20, 18 |
| `machdyne-kolsch` | 4, 4, 4 | 3, **8**, 3 |
| `machdyne-sechzig-mx2` | 12, 18, 9 | 10, 19, 9 |
| `gekkio-gb-bench-g1` | 0, 0, 1 | 0, 0, 0 |
| `controlpanelv3s` | 0, 0, 0 | 0, 0, 1 |
| `open-can-keypad`, `mushak-micromouse`, `otter-iron`, `tzarc-ghoul` | 0, 0, 0 | 0, 0, 0 |
| Together (mean) | 144.3 | 130.8 |

The means of `fcd-0003-1s-xplorer64` use only the two orders that have a result in both arms.

| Point of the rule | Result |
|---|---|
| 1. The total falls, and the three boards fall by 5 or more | Met: 144.3 to 130.8, and 70.7 to 55.5 |
| 2. No board worse by more than the limit, at most two rise within it | **Not met.** `machdyne-kolsch` rises by 0.67, and its limit is 0.5. `controlpanelv3s`, `glasgow-revc3` and `moteus-r5` rise too |
| 3. No complete board opens in two or more orders | Met |
| 4. The routing errors do not rise by more than 1 | Met: 1.0 to 0.0 |
| 5. No new silent net | Not checked, because point 2 decides |
| 6. No loose track end in any run | Met |

- **We do not relax the rule after the fact.** One run of `machdyne-kolsch` decides the first half of point 2, but the second half fails without it.
- **Chance can explain the total.** It falls by 13.5, and two standard errors of these runs are 16.1. `fcd-0003-1s-xplorer64` gives 9.5 of the 13.5.
- **The crash.** One new run ended with an index error on the graphics card, in the step that removes vias. The sharing is off in that step, so the cause can be in
  the router itself. It has its own issue.

**What would justify another trial:** a reason why the gain comes from less room (the CPU counts show at most 2 %), or a price that applies only to nets
that are open. Only 0.2 was tried.

## Run it again

Apply the patch to commit `5ffa110` first: `git apply docs/design/trials/share_net_copper/share_net_copper.patch`.

```bash
python docs/design/trials/share_net_copper/measure.py BOARD.kicad_pcb OUT --cost 0.2 --rounds 30
python docs/design/trials/share_net_copper/measure.py BOARD.kicad_pcb OUT --cost 0.2 --budget 2400
python docs/design/trials/share_net_copper/two_pads.py BOARD.kicad_pcb
python docs/design/trials/share_net_copper/loose_ends.py 24
```

[`rows.jsonl`](rows.jsonl) has the rows of our CPU runs. Put the repository on `PYTHONPATH`. `--cost 1` is the router without the change.
