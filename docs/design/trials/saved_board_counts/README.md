# Two counts on saved boards: nets with three or more pads, and the last via place

Status: done (2026-12-25). For developers. A study, the router is unchanged. Both ideas pass their limit. The second one passes only because of
one board.

| Question | Limit, fixed before the count | Result | Verdict |
|---|---|---|---|
| A. How many open connections are on nets with three or more pads and no plane or large pour? | Stop below one third | 263 of 470 (56 %) | Continue with technique B of the [academic papers](../../research_2026-12/ACADEMIC_PAPERS.md#2-techniques-most-worth-taking) |
| B. How often did a via of another net take the last via place of a blocked pad, when that net had another place? | Stop below 20 % | 16 of 64 (25 %) | Continue with technique C, but the proof is weak |

**Read B with care.** 8 of the 16 are on `machdyne-sechzig-mx2`. Without that board the share is 15 % (8 of 52), below the limit. In only 6 of
the 64 (9 %), the open connection also finds a way after the other via moves.

## Question A

**The data.** The reports of the new version in two earlier GPU trials: 35 different boards, one or three connection orders. 15 boards have open connections. A
board that is in both trials counts once, from the [trial of the smaller via](../small_via/README.md). No board is in the
[held-out list](../../corpus_sets/new_heldout.txt).

**Terms.** "Plane" is the router's own term: a pour on an inner layer over at least 40 % of the board's box. "Large pour" is a pour outline of that size on any
layer. Pads are all pads of the net.

| Board | Orders | Open | Plane or large pour | Two pads | Three or more pads | Share |
|---|---|---|---|---|---|---|
| `asac-fc` | 3 | 3 | 0 | 3 | 0 | 0 % |
| `composermidicv` | 3 | 3 | 0 | 3 | 0 | 0 % |
| `fcd-0003-1s-xplorer64` | 3 | 18 | 0 | 3 | 15 | 83 % |
| `glasgow-revc3` | 3 | 103 | 6 | 53 | 44 | 43 % |
| `healthypi-move-main` | 3 | 6 | 6 | 0 | 0 | 0 % |
| `hw-pdnode-600-pro` | 1 | 25 | 0 | 8 | 17 | 68 % |
| `luxdmx` | 3 | 69 | 0 | 0 | 69 | 100 % |
| `mm32-clion-project` | 3 | 1 | 0 | 1 | 0 | 0 % |
| `moteus-r5` | 3 | 48 | 4 | 31 | 13 | 27 % |
| `okhi` | 3 | 3 | 0 | 3 | 0 | 0 % |
| `ottercast-audio-v2` | 3 | 94 | 3 | 27 | 64 | 68 % |
| `pocketmage-v36-keyboard` | 1 | 11 | 0 | 8 | 3 | 27 % |
| `twistedfields-rp2040-base` | 3 | 30 | 1 | 7 | 22 | 73 % |
| `twistedfields-rp2040-debugger` | 3 | 3 | 0 | 3 | 0 | 0 % |
| `zynq-som-pinguz` | 1 | 53 | 4 | 33 | 16 | 30 % |
| All | | 470 | 24 | 183 | 263 | 56 % |

| Reason | Open | Plane or large pour | Two pads | Three or more pads | Share |
|---|---|---|---|---|---|
| `no_way` | 274 | 14 | 83 | 177 | 65 % |
| `congestion` | 144 | 7 | 69 | 68 | 47 % |
| `ripped` | 47 | 0 | 29 | 18 | 38 % |
| `way_left` | 3 | 1 | 2 | 0 | 0 % |
| `outside_window` | 2 | 2 | 0 | 0 | 0 % |
| `time` | 0 | | | | |

**The part that the idea can help is smaller.** Fixed copper closes a `no_way` connection, so shared copper frees nothing there. The fair number is the one for
`congestion` and `ripped` together: 86 of 191 (45 %). It passes too.

Other ways to count:

| Count | Share |
|---|---|
| Only the first order of each board | 54 % |
| Each board has the same weight | 35 % |
| Without `luxdmx`, the board that adds most | 48 % |
| Every net with a pour of any size left out | 43 % |

With the same weight for each board, the share is only just above one third. So the gain would come from few boards.

## Question B

**The data.** The routed boards were not kept, so we routed 12 boards again on the CPU, at commit `9f79eb9`, with the first connection order. The budget was
2,400 s (`asac-fc`: 400 s), with 4 threads (`asac-fc`: 3). `asac-fc` has no open connection then. We did not try `zynq-som-pinguz` (1,173 connections), because we expected no usable result in 45 minutes.

### How we decide

All tests use the router's own maps at the end of the run.

1. **Blocked at a pad.** The reason is `congestion` or `ripped`. The router finds the path with the least overlap. A pad is blocked if that path runs into another
   net within 1 mm of its end at this pad. This is the router's own test for "pad escape". If it is true at both pads, both count.
2. **Via place.** A grid cell within 1 mm of the pad's copper where the connection's normal via is legal, and that a track reaches from the pad without
   leaving this zone. A via in the pad counts, because the router allows that at the end. A fine pin has a fixed track stub, and its search
   starts at the end of the stub. So the 1 mm counts from there too.
3. **Last place.** The pad has places beside the fixed copper, but none beside the copper as routed. We take one connection of another net out. If a
   place comes back that a via of this connection covered, this via took the last place. If no single connection does it, we take out all nearby connections of one
   net that have a via.
4. **Another place.** We reserve a returned place for the open connection (up to six places, one after the other). Then the router routes the other net's
   connection again, around everything else. If it finds a legal way, the net had another place.
5. **The connection then closes.** After step 4, the open connection finds a legal way too. This is extra information, not part of the limit.

### Result

| Board | Blocked by other nets | At a pad | No place left | One net's via took the last place | It had another place | The connection then closes |
|---|---|---|---|---|---|---|
| `composermidicv` | 1 | 1 | 1 | 0 | 0 | 0 |
| `fcd-0003-1s-xplorer64` | 10 | 2 | 2 | 0 | 0 | 0 |
| `glasgow-revc3` | 11 | 5 | 5 | 3 | 1 | 1 |
| `machdyne-kolsch` | 1 | 1 | 1 | 0 | 0 | 0 |
| `machdyne-sechzig-mx2` | 14 | 12 | 12 | 11 | 8 | 3 |
| `moteus-r5` | 10 | 9 | 8 | 4 | 1 | 0 |
| `okhi` | 1 | 1 | 1 | 0 | 0 | 0 |
| `ottercast-audio-v2` | 22 | 21 | 19 | 10 | 5 | 2 |
| `pocketmage-v36-keyboard` | 1 | 1 | 0 | 0 | 0 | 0 |
| `twistedfields-rp2040-base` | 12 | 10 | 7 | 3 | 1 | 0 |
| `twistedfields-rp2040-debugger` | 1 | 1 | 1 | 0 | 0 | 0 |
| All | 84 | 64 | 57 | 31 | 16 | 6 |

Other ways to count, with the limit of 20 %:

| Count | All boards | Without `machdyne-sechzig-mx2` |
|---|---|---|
| **As defined above** | **16 of 64 (25 %)** | 8 of 52 (15 %) |
| Only one connection taken out, not all of a net | 15 of 64 (23 %) | 7 of 52 (13 %) |
| Places of the first via map only (vias clear of all pads) | 14 of 64 (22 %) | 6 of 52 (12 %) |
| Both pads of each connection, also the one that is not blocked | 18 of 64 (28 %) | 10 of 52 (19 %) |

- Six of the eleven boards have no such case.
- `machdyne-sechzig-mx2` has a memory chip and an FPGA, both ball grid arrays, and most of its cases are nets of the memory bus. That is the case that the idea is
  for. So a trial needs more boards of this kind, and three orders each.
- The via almost never blocks alone. The last place comes back without the via's tracks in 31 cases, but in only 2 if the tracks stay.

**Changes during the work.** The first version of the count measured 1 mm only from the pad, and so found no place at pins with a stub. We corrected
this before the first full count. That count looked at both pads and gave 18 of 64. The question asks about the blocked pad, so we then added the
exact test in step 1. It repeats the saved place of all 84 connections.

### Ten cases checked by hand

[`check.py`](check.py) reads the written board file with its own parser and does not use the router's maps. It tests points every 0.05 mm. All ten cases agree with
the count.

| Board | Open net, pad | On the board file | Count |
|---|---|---|---|
| `machdyne-sechzig-mx2` | `/DRAM_DQ15`, `U2.B11` (142.450, 128.850) | At (142.934, 128.236) only `/DRAM_BA2` is in the way, via at (142.814, 128.356). Its new vias are legal | Yes |
| `machdyne-sechzig-mx2` | `GND`, `U1.M9` (156.200, 124.900) | At (156.354, 124.402) only `/DRAM_BA1`, via at (156.474, 124.402). New vias legal | Yes |
| `machdyne-sechzig-mx2` | `/DRAM_A5`, `U2.F15` (138.450, 132.850) | At (137.981, 133.189) only `/DRAM_A7`, via at (137.941, 133.229). New vias legal | Yes |
| `glasgow-revc3` | `GND`, `U29.2` (99.150, 105.300) | At (98.747, 105.287) only `/SCL`, via at (98.329, 105.809). It moves 0.12 mm | Yes |
| `ottercast-audio-v2` | `+3.3V_RTC`, `U1.N6` (99.775, 102.575) | At (99.709, 102.505) only `+1V1`, via at (99.709, 103.170). It moves 0.08 mm | Yes |
| `moteus-r5` | `/Gate Driver/GLA`, `R9.1` (157.125, 99.200) | At (156.544, 98.744) only `GND`, via at (156.202, 99.280). New vias legal | Yes |
| `twistedfields-rp2040-base` | `Net-(U19-XOUT)`, `R47.1` (152.039, 113.526) | At (151.754, 113.836) only `Net-(U19-XIN)`, via at (152.238, 114.596). New vias legal | Yes |
| `machdyne-sechzig-mx2` | `/DRAM_DQ2`, `U2.B14` (142.450, 131.850) | At (142.934, 132.270) only `/DRAM_DQ1`, via at (142.974, 132.270). The router finds no other way for it | No |
| `fcd-0003-1s-xplorer64` | `/AD2`, `U2.15` (161.699, 120.715) | No free point. Where one net is in the way, it is there with tracks only | No |
| `okhi` | `/QSPI_SCLK`, `IC3.6` (31.557, 62.738) and `IC2.52` (37.216, 61.309) | No free point. At least two nets are in the way at every point | No |

Three details needed a second look:

- The checker takes pads as rectangles. It found one new via of `glasgow-revc3` 0.033 mm too close to `J10.1`. With the round corners of the pad, there is
  0.143 mm to spare.
- For the same reason, three points beside a place showed a pad too close. The places themselves are clear, by 0.016 mm or more.
- `twistedfields-rp2040-base` has 68 free points near `U19.21`. No track from the pad reaches them.

### The CPU runs against the GPU reports

Ten boards have GPU reports in the data. The start is the same: the maps, the connections, the pairs and the first two negotiation rounds are equal to those of
the first GPU order. The end differs.

| Board | CPU: `no_way`, blocked by other nets | GPU, first order | GPU, all orders: blocked |
|---|---|---|---|
| `asac-fc` | 0, 0 | 0, 1 | 1, 1, 1 |
| `composermidicv` | 0, 1 | 0, 1 | 1, 1, 1 |
| `fcd-0003-1s-xplorer64` | 0, 10 | 0, 7 | 7, 2, 9 |
| `glasgow-revc3` | 29, 11 | 28, 5 | 5, 9, 4 |
| `moteus-r5` | 7, 10 | 7, 7 | 7, 11, 9 |
| `okhi` | 0, 1 | 0, 1 | 1, 1, 1 |
| `ottercast-audio-v2` | 17, 22 | 17, 14 | 14, 16, 13 |
| `pocketmage-v36-keyboard` | 9, 1 | 9, 2 | 2 |
| `twistedfields-rp2040-base` | 0, 12 | 0, 12 | 12, 9, 9 |
| `twistedfields-rp2040-debugger` | 0, 1 | 0, 1 | 1, 1, 1 |
| All | 62, 69 | 61, 51 | |

- **`no_way` agrees.** All 61 connections of the first GPU order are also in the CPU runs.
- **"Blocked by other nets" agrees in kind, not in detail.** The CPU has 69 and the GPU 51. Only 20 are the same connection. 35 of the 69 are in at least one GPU
  order. Two GPU orders of one board also share few: 3 of 7 on `moteus-r5`, and 7 of 14 on `ottercast-audio-v2`.
- `ottercast-audio-v2` made only 63 negotiation rounds on the CPU, and `glasgow-revc3` 610. So `ottercast-audio-v2` is less finished than on a GPU.

The two `machdyne` boards have no GPU report in this data.

## What is not proved

- **That either idea closes connections.** Both counts say only that there is something to win.
- **The order in time.** The count sees the finished board. A via that took a place early and moved later is not in it. "Last" means: the place comes back when this
  net's copper goes.
- **Several nets together.** At 46 of the 64 pads, a place comes back if all connections with a nearby via go. A reserved place could help there
  too, or their tracks could be the cause. The count does not separate them.
- **Chance.** Question B has one order for each board. For 16 of 64, the 95 % range is about 16 % to 37 %, so the true share can be below the limit.
- **GPU results.** The blocked connections of a CPU run are mostly other ones than those of a GPU run.
- **Boards that run out of time.** The data has no connection with the reason `time`.

## Run it again

```bash
python docs/design/trials/saved_board_counts/nets.py CORPUS=REPORTS CORPUS2=REPORTS2
python docs/design/trials/saved_board_counts/vias.py route BOARD.kicad_pcb OUT --budget 2400
python docs/design/trials/saved_board_counts/vias.py count OUT --json vias.json
python docs/design/trials/saved_board_counts/check.py OUT vias.json CONNECTION
```

Put the repository on `PYTHONPATH`. The rows of our runs are in `nets.json` and `vias.json`. `vias.py table vias.json` prints the tables of question B. `check.py`
needs a file that `count` wrote and the routed board, because the rows here have no clearance values.
