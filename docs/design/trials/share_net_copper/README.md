# Trial: connections share the copper of their own net during the negotiation

Status: the code is ready and off by default (2026-12-25). The trial on GPUs is proposed, not run. For developers.

**The question.** 45 % of the open connections that other nets block are on nets with three or more pads
([count](../saved_board_counts/README.md#question-a)). Do these nets take less room, and do more connections close, if a connection prefers the
tracks that its net has already? This is technique B of the [academic papers](../../research_2026-12/ACADEMIC_PAPERS.md#2-techniques-most-worth-taking).

**The short answer so far.** The router did not do this, so there is a gap. But on the CPU the change does not help. On `fcd-0003-1s-xplorer64` these
nets take 1 to 2 % less room at first and none later, the conflicts stop at 29 instead of 15, and 8 connections stay open instead of 3. That is one
order of one board. We do not expect a gain from the trial.

## What the router did before

A net with N pads becomes N - 1 connections, each between two fixed pads (`_mst`). "Negotiation" is the phase in which paths may overlap at a price
that rises each round. The [tests](../../../../tests/test_share_net_copper.py) prove these rows on a small board with a net of three pads.

| Question | Answer |
|---|---|
| Can a path cross or follow a track of its own net? | Yes. The net's own footprint is taken out of the count of other nets (`_others`), so it is never a conflict |
| Is a cell with a track of the own net cheaper? | No. It costs 1.0, the same as an empty cell. So two paths share cells only by chance or under pressure |
| Can a path start or end on a track of its own net? | No, only on its two pads. After the negotiation it can, see the last row |
| What happens to the others when one connection is ripped? | Nothing. Each path goes from pad to pad, and a shared cell is in both paths |
| Who joins the copper of a net? | `_improve`, after all routes are legal. It skips a net that has an open connection, so an open net never gets this pass |

## The change

`_share_own` in `copperway/router/route.py` changes the price maps after the kernel or PyTorch has made them. The Rust core is the same.

- **The price.** A track cell or a via of another connection of the same net costs `OWN_COST` times its normal price. The trial uses 0.2.
- **Paths stay whole.** Each path still goes from pad to pad. The net pays almost nothing for the shared part, so the result is close to a branch.
  Ripping one connection cannot open another one, and no list of dependencies is necessary.
- **Not in a conflict.** A cell where the net's copper runs into another net keeps its full price.
- **Where it applies.** From the first round until the tracks are straightened, and in the tries with spare time. Then `_improve` works as before.
- **Which nets.** Nets with two or more connections. Not pairs, because the two tracks must stay side by side. Not nets with a plane, because
  each pad keeps its own via.
- **The switch.** `COPPERWAY_OWN_COST=0.2` turns it on. The default is 1: no change.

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

- On a GPU, the old version leaves 7, 2 and 9 connections of this board blocked in three orders. So 3 against 8 is inside the normal spread.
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

## Proposed trial of the routes

**The arms.** "Old" is this commit. "New" is the same source with the default of `COPPERWAY_OWN_COST` in `route.py` changed from `"1"` to `"0.2"`. Three
orders, 300 s, each board and order on one machine for both arms.

**The boards.**

- **It can help:** `ottercast-audio-v2`, `twistedfields-rp2040-base`, `fcd-0003-1s-xplorer64`.
- **Dense, it can help or harm:** `glasgow-revc3`, `moteus-r5`, `machdyne-kolsch`, `machdyne-sechzig-mx2`.
- **Complete now or almost, it can harm:** `open-can-keypad`, `gekkio-gb-bench-g1`, `mushak-micromouse`, `controlpanelv3s`, `otter-iron`, `tzarc-ghoul`.

`luxdmx` is not in the list: all its open connections are `no_way`, so shared copper frees nothing there.

**The rule, written before the first run.** Keep the change only if all of these hold:

1. The open connections of all boards together fall (mean over the orders), and those of the three boards that it can help fall together by 5 or more.
2. No board gets worse by more than the larger of 0.5 and the spread of the old arm, in open connections and in routing errors. At most two boards rise in open
   connections within that limit.
3. No board that connects in all orders with the old version has open connections in two or more orders with the new one.
4. The total of the routing errors (mean over the orders) does not rise by more than 1.
5. No net is silent in the new arm if it is not silent in the old arm of the same board and order. A net with a plane does not count.

**A cheap first step.** Run the three boards that it can help first: 18 runs. If their open connections do not fall by 5 or more together, rule 1 has
failed: stop there. After the CPU result, this is the likely end.

If the change passes, the new default changes the stored stages of `ecc83`. Put the new values into `tests/test_compare_versions.py` in the same commit.

## What is not proved

- **That it closes connections, or that it harms.** No GPU run exists, and the CPU runs have one order each. `ottercast-audio-v2` and
  `twistedfields-rp2040-base` have no CPU run.
- **The path through the compiled core on a graphics card.** The new code runs after the core and has a test for it, but that test needs CUDA and was skipped here.
- **The time on a graphics card.** The step adds a small transfer to each batch.
- **Other prices.** Only 0.2 was tried.
- **Another tree.** The paper tries several branch orders and keeps the smallest tree. Here the pairs of pads stay fixed.

## Run it again

```bash
python docs/design/trials/share_net_copper/measure.py BOARD.kicad_pcb OUT --cost 0.2 --rounds 30
python docs/design/trials/share_net_copper/measure.py BOARD.kicad_pcb OUT --cost 0.2 --budget 2400
python docs/design/trials/share_net_copper/two_pads.py BOARD.kicad_pcb
```

[`rows.jsonl`](rows.jsonl) has the rows of our runs. Put the repository on `PYTHONPATH`. `--cost 1` is the router without the change.
