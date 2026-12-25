# Dense boards: connections that other nets block

Status: design note (reference), 2026-12-24. For developers. This is a study of our code, our stored results and outside sources. We ran no
router for it. The [summary](README.md) has the corrections, the order of work and what we checked ourselves.

Line numbers are those of commit `558d84f`. The pass limits of the tests are proposals: fix them before the first run.

In our reports, `no_way` means that fixed obstacles (pads, keep-outs, the board edge, the rules) close the path (`why.py:350-357`). Paths
that other nets block are `congestion` or `ripped`. Better negotiation can only help the second group.

## 1. Diagnosis

**Measured** (`docs/design/trials/grid_cells/rows_3.jsonl`, newest grid, three orders added together, router count):

| Board | Open | `no_way` | `congestion` + `ripped` | `time` | Other |
|---|---|---|---|---|---|
| `kimchi-micro` | 307 | 15 | 236 | 41 | 15 |
| `olimex-gatemate-a1-evb` | 380 | 30 | 0 | **350** | 0 |
| `ebaz4205` | 422 | 126 | 284 | 5 | 7 |
| `glasgow-revc3` | 117 | **87** | 23 | 0 | 7 |
| `hw-pdnode-600-pro` | 75 | **75** | 0 | 0 | 0 |

These are three different problems:

- **`hw-pdnode-600-pro` and most of `glasgow-revc3`:** rules or geometry. No search change helps.
- **`olimex-gatemate-a1-evb`:** legalisation never reaches the connections.
- **`kimchi-micro` and two thirds of `ebaz4205`:** real congestion.

**What the code does** (`copperway/router/route.py`):

- Negotiation may use 80 % of the budget (line 1613). Legalisation gets the rest.
- Legalisation removes every connection still in conflict, on both sides (1635-1641). It then routes them one at a time (1644-1668).
- A blocked connection takes the path with the least overlap and rips everything it hits (1655-1664). Nothing checks that the board improved, and there is no undo.
- When negotiation stops on time, legalisation may not widen windows (`roomy`, 1643).
- Round 0 routes everything with no knowledge of congestion (1588). No step assigns layers.
- The present cost grows 1.6 times per round and reaches its cap of 1000 at round 17 (1582, 1625).
- History is added only on the path's centre cells (1597). Two tracks need about 6 cells.

**Legalisation seconds are worth more than late negotiation rounds** (measured):

- Making legalisation faster was the only active change on one dense board. Its mean fell from 44.0 to 36.7 open, and every seed improved (`docs/design/ROUTER_VARIATION.md`).
- On `ottercast-audio-v2`, 67 rounds instead of 32 lowered the conflicts from 145 to 135. The board still ended with 38 open instead of 35 (`docs/design/DENSE_BOARD_SPEED.md`).
- One extra map refresh before legalisation cost 12 to 20 connections on three large boards (comment, 1626-1627).

**"More time does not help" is not shown for three of the five boards.** We found no long run of `kimchi-micro`, `olimex-gatemate-a1-evb` or `ebaz4205`.

**My inference:** the designers finished these boards, so the search is a more likely limit than space. The rules and layer use may differ, so this is not proof.

### The old and the new grid

| Board | Old grid: `congestion` + `ripped` / `time` | New grid: `congestion` + `ripped` / `time` |
|---|---|---|
| `ebaz4205` | 7 / 137 | 95 / 2 |
| `kimchi-micro` | 0 / 157 | 79 / 14 (all 41 in one order) |
| `zynq-som-pinguz` | 61 / 0 | 52 / 0 |
| `ottercast-audio-v2` | 17 / 0 | 20 / 0 |
| `twistedfields-rp2040-base` | 18 / 0 | 12 / 0 |
| `olimex-gatemate-a1-evb` | 0 / 145 | 0 / 117 |

- **Size of my area:** `congestion`, `ripped` and `time` are 413 of 622 open connections (66 %).
- **There are two problems:**
  - *The queue does not finish:* `olimex-gatemate-a1-evb`, and one order of `kimchi-micro`.
  - *The queue finishes, but other nets hold the way:* the other four boards, and `kimchi-micro` in its other two orders.
- **My inference:** on the second group, faster legalisation alone will help less than I suggested. My evidence that legalisation seconds are valuable comes from before the new grid. What is missing there is a better choice of what to rip, with an undo.
- **A caution for `olimex-gatemate-a1-evb`:** its `time` can also turn into `congestion` once the queue finishes, as on `ebaz4205` and `kimchi-micro`. There the sum of the three reasons still fell, from 144 to 96 and from 157 to 92. The grid changed too, so the rows cannot separate the two effects.

## 2. What others do

- **Repair instead of restart.** [MAPF-LNS2](https://par.nsf.gov/servlets/purl/10350621) plans paths for many robots, a similar problem.
  - It re-plans about 8 colliding paths in random order, and keeps the result only if collisions do not rise.
  - With 300 robots it solved every case in 5 minutes. Random restarts solved none.
- **Repair in separate boxes.** [TritonRoute](https://vlsicad.ucsd.edu/Publications/Journals/j133.pdf) (chip routing) splits the design into boxes that do not overlap and repairs each one alone. It shifts the boxes between passes. Its penalties stay limited (8 and 64 times the length).
- **Cost schedules.**
  - [VPR](https://docs.verilogtorouting.org/en/latest/vpr/command_line_usage/) grows the present cost 1.3 times per round, with the same cap of 1000.
  - [A parallel FPGA router](https://arxiv.org/pdf/2407.00009) says that fast growth makes the result depend on net order. After a few rounds it slows the growth from 2 to 1.1 and doubles the history factor. One congested design ran about 4.5 times faster.
  - [OrthoRoute](http://bbenchoff.com/pages/OrthoRoute.html), a GPU router for circuit boards, reports that the present cost drowned the history. A cap of 8 fixed it.
- **Exact solution of small regions.** [OptRouter](https://vlsicad.ucsd.edu/Publications/Conferences/328/c328.pdf) (integer programming) needed 842 s on average for 7 x 10 tracks on 8 layers, on one thread.
- **Unroutable regions.** Topological routing compares the space of each cut with the tracks that cross it ([UCSC report](https://tr.soe.ucsc.edu/research/technical-reports/UCSC-CRL-97-07), search excerpt only).
- **Fewest nets to rip.** Finding the minimum exactly is NP-hard ([abstract](https://arxiv.org/abs/2305.01272)).

## 3. Proposals

**Free first step.** The `report.json` files of these runs should hold `where` (pad escape or channel), `rip_limit` and `opens_with`. The trial rows dropped them. Read them on the test machines before you build anything.

### Proposal 1A: Group repair with undo (first choice)

- **Target:** `congestion` and `ripped`, 281 of the 622.
- **Change:** for a blocked connection, take it, its blockers and a few neighbours. Route them in several orders in one box. Keep the result only if the open count does not rise. Today nothing checks this (`route.py:1653-1665`). `_unvia` has the group, box and undo code (2214-2234).
- **Effort:** medium. **Main danger:** groups move in circles without gain.
- **Test:** `ebaz4205`, `kimchi-micro`, `zynq-som-pinguz`, `ottercast-audio-v2`, `twistedfields-rp2040-base`; three orders. Save the state when negotiation ends. Run old and new legalisation from it for equal seconds.
- **Pass:** `congestion` + `ripped` + `time` fall by 15 % in total, and no board's open count rises by more than the larger of 0.5 and its old spread.

### Proposal 1B: Parallel legalisation, and an earlier start

- **Target:** `time`, 132 of the 622, of which 117 are on `olimex-gatemate-a1-evb`. So this is mostly a gain on one board.
- **Change:** legalise connections with separate windows together (`route_batch` with `apart=True, hard=True`), and end negotiation earlier when it stalls.
- **Effort:** small to medium. **Main danger:** wide windows overlap, so batches stay small.
- **Test:** first change only the time split: 0.8 to 0.6 (1613, 1643) and `ROUND_CUT` 0.9 to 0.7. Use `olimex-gatemate-a1-evb` and `kimchi-micro` for the gain, and `ebaz4205` and `zynq-som-pinguz` to check for harm; three orders.
- **Pass:** the open count of `olimex-gatemate-a1-evb` falls by 15 %, counted over all reasons so that a move from `time` to `congestion` is no success. The other three stay within the same limit per board. A failure stops the earlier start, not the parallel part.

### Proposal 2: let history lead after the easy conflicts are gone

- **Why here (inference):** at a cost of 1000, the first net takes any legal detour, however long, and blocks others. A net can also slide one cell sideways and pay no history.
- **Changes:** when conflicts stop falling fast, slow the growth to about 1.1 and raise the history step. Add history over the width of a track. Set the pace by elapsed time, because large boards get few rounds.
- **Effort:** small, about three places in `_run`.
- **Main danger:** it needs more rounds than large boards get. Expect little on `olimex-gatemate-a1-evb`.
- **Cheap test:** three arms (now, slower growth, slower growth with wide history) on `kimchi-micro`, `ebaz4205`, `zynq-som-pinguz` and `ottercast-audio-v2`, three orders: 36 runs of 300 s. **Pass: 10 % fewer open in total, with the same limit per board.**

### Proposal 3: a coarse global stage with layers, only if an upper-limit test passes

- **Why here:** round 0 is blind and rounds are few. An older `olimex-gatemate-a1-evb` run had 4. A coarse negotiation could choose channels and layers first.
- **Already there:** a coarse search for single large windows (`_corridor`, 1273), and corridors per net (`guides.py`, extra cost 4 times).
- **Effort:** large. The test is small.
- **Main danger:** wrong capacity near pads and vias pushes nets into the same channel.
- **Cheap test:** write a guides file from the designer's own tracks for every net. The router does not change. Our own stage would hardly do better. **Pass: at least half of the open connections that are not `no_way` close on 4 of 6 boards.** Otherwise do not build it. Guided nets skip the fast cost kernel (987), so compare the round counts too.

**Order:** 1A, Proposal 2, 1B, then the test for Proposal 3. For Proposals 2 and 3, leave out `hw-pdnode-600-pro`, `luxdmx` and
`glasgow-revc3`: their open connections are mostly `no_way`.

## 4. Rejected

- **Exact solvers (ILP, SAT) in the run:** too slow at the sizes above. Our grid is also about 6 times finer than one track.
- **Rubber-band or topological routing, push and shove:** a second geometry engine that does not fit a grid search on a GPU. The sources I found are mostly for one layer.
- **More rounds alone, or open connections first on a retry:** measured here without a proven gain.
- **Legalising from the best round:** tried and dropped (`docs/history/M10_REVIEW2.md`).
- **Preferred layer directions:** put off earlier because crossings were not the visible problem, and the trace kernel must change (`docs/history/M10_REVIEW.md:156`). Proposal 3's test covers part of the question.
- **Sharing a net's own copper during negotiation:** we do it only afterwards (`_improve`). An FPGA study reports 6.4 % less wire (search excerpt only). I expect little here, because it helps only nets with three or more pads. ([Academic papers](ACADEMIC_PAPERS.md), technique B, contradicts this: count such nets first.)

## 5. What I could not find out

- What closes the 25 connections on `hw-pdnode-600-pro` and the 29 on `glasgow-revc3` at each pad. The [summary](README.md#where-the-open-connections-stop) has the rule changes that open them. The search never uses the project's smaller allowed via (`Rules.via_min`), and that joined six balls on `cynthion` in an earlier trial.
- How many rounds these five boards get on the new grid, and how often the rip limit of 3 stops a connection.
- Published results for these methods on dense circuit boards. The evidence comes from chips, FPGAs and robots.
- The NTHU-Route 2.0 paper: the server did not answer.

**Reading notes:** I read the MAPF-LNS2, TritonRoute, OptRouter and FPGA router papers in extracts. I read the VPR and OrthoRoute pages through a summarising tool.
