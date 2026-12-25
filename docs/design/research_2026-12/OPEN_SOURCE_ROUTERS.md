# Open source and hobby routers: techniques, rivals and test boards

Status: design note (reference), 2026-12-24. For developers. A search of outside sources by an AI agent. We ran no router for it, and we did not
open the sources again. The [summary](README.md) has the order of work and what we checked ourselves.

Line numbers are those of commit `558d84f`. "Our data" is `trials/grid_cells/rows_3.jsonl`.

"Raw" means that the project's own text file was read directly. "Tool" means a page through a summarising tool. No source code of any tool was
opened. All figures are the projects' own, and nobody repeated them unless the text says so. Most of these tools are only weeks old.

## 1. Best sources

| Source, date | Type, licence | Read | Idea for us |
|---|---|---|---|
| TraceMaker, [complete boards](https://github.com/DingoOz/TraceMaker/blob/HEAD/docs/20-complete-routing.md) and [ball grids](https://github.com/DingoOz/TraceMaker/blob/HEAD/docs/16-bga-breakout-plan.md), Oct-Nov 2026 | Router notes, GPL-3.0 | Raw, main parts | Route with less clearance, then move tracks off the grid |
| [pcbweave router notes](https://github.com/deOliveira-R/pcbweave/blob/HEAD/docs/ROUTER_NOTES.md), Dec 2026 | Topological router, MIT | Raw, about two thirds | Prices wear out before the room does |
| [techcantv/pcbroute log](https://github.com/techcantv/pcbroute/blob/HEAD/docs/DEVLOG.md), Oct 2026 | Grid router, MIT | Raw, full | A last repair that pushes neighbours |
| [kopt router comparison](https://github.com/jvishnefske/kopt/blob/HEAD/docs/design/DESIGN-ZOO.md), Dec 2026 | Router, MIT | Raw, about half | Fine grid only around open connections |
| [30 lessons](https://jcartes.org/open-pcb-ic-engineer/pcb-autorouter-lessons/), about Nov 2026 | Article on a GPL-3.0 tool | Tool | The same idea, found independently |
| [Trouting benchmarks](https://github.com/TommyHolt/trouting/blob/HEAD/docs/benchmarks.md), Dec 2026 | KiCad plugin, MIT | Raw, full | Our method on a CPU, as a plugin |
| [9thAxis pcb-routing](https://github.com/9thAxis/pcb-routing/blob/HEAD/docs/how-it-works.md), Dec 2026 | Router, Apache-2.0 | Raw, full | A pair negotiates as one wide track |
| [embeddedci pcb-router](https://github.com/embeddedci-com/pcb-router), Dec 2026 | Router, Apache-2.0 | Raw, full | Pairs the same way; a generator of dense test boards |
| [gpuroute](https://github.com/mikehoyer/gpuroute), Dec 2026 | GPU router, MIT | Raw, most | One kernel source for CUDA and AMD |
| [fastroute improvements](https://github.com/parisxmas/fastroute/blob/HEAD/docs/IMPROVEMENTS.md), Dec 2026 | Freerouting port, GPL-3.0 | Raw, most | Undo a bad pass; several starts |
| [Freerouting releases](https://github.com/freerouting/freerouting/releases), 2.6.0 of 25 Nov 2026 | GPL-3.0 | Tool | 90.0 % of 1,142 boards clean |
| [PCBWorld paper](https://arxiv.org/html/2607.05915v1), Jul 2026 | Benchmark, BSD-3-Clause | Tool, first half | Its test boards are now solved |
| [tscircuit article](https://blog.autorouting.com/p/hypergraph-autorouting), Mar 2026 | MIT | Tool | Regions with learned capacity; no measurements |
| [pcb-corpus](https://github.com/punkfab/pcb-corpus), Oct 2026 | 235 boards, own licence each | Raw, README and lists | New test boards |

## 2. Techniques worth taking

**A. A fine grid only around a connection that stays open** (struggles 1, 2)
- **How:** after legalisation, each open connection gets a small window with a cell 2 to 4 times finer. The result stays only if nothing gets worse.
- **Measured:** kopt gained 1.29 points of completion (range 0.38 to 2.75, 12 board states). One board went from 22-23 open to 18-19. The 30 lessons report legal routes for 46 instead of 18 of 66 near misses, with 10 µm cells.
- **Against:** a finer grid everywhere does not help. TraceMaker routed 2,051 connections with the normal cell and 2,040 with a finer one.
- **Have it?** No. `research_2026-12/BALL_GRID_ESCAPE.md` rejects a locally finer grid, because footprints are fixed in cells. A separate small grid for one connection avoids that. `why.py:281` already draws such a map for the diagnosis.
- **Cheap test:** on saved boards, count the `no_way` pads that open at half and a quarter of the cell with the real rules. CPU only.

**B. Relax, route, legalise off the grid** (struggle 1)
- **How:** route at 60 to 80 % of the clearance. Then move the corner points and vias, all together, until the real clearance holds. Drop what still fails and route it again.
- **Measured (TraceMaker), ball grids:** six boards stayed 1 to 5 connections short after three hours. From solutions routed at 60 %, four completed in 0.2 s to 13 min and a fifth in 41 min.
- **Measured (TraceMaker), 33 hard real boards:** relaxing alone lost 241 of 16,935 connections. As a second try with the better result kept, it won 42, and 5 boards were clean instead of 2.
- **Fit:** the search does not change, only a clearance value. Moving points is a separate step on arrays. Simple pushing got stuck on ladders of about 20 parallel tracks; a small quadratic program solved most of them.
- **Have it?** No. All our later passes stay on cells.
- **Cheap test:** route `kimchi-micro` and `ebaz4205` at 80 % clearance and compare the open count. Then move the points in an offline script and count the pairs that stay too close. Stop if the open count hardly falls.

**C. Forget the old prices on a retry** (struggles 1, 5)
- **Measured (pcbweave):** 153 of 155 failed placements failed because prices had reached their limit. With prices at their start, the same search completed 6 of 7 stuck runs in 0.3 to 43 s.
- **Have it?** The opposite: our retry keeps the history cost (`route.py:1579`). Our prices never forbid a way, so the effect may be smaller.
- **Cheap test:** add a variant that clears `self.hist` to `trials/retry_order/trial.py`. Same 8 boards, three orders, CPU.

**D. Repair with undo: details for the proposal in `DENSE_BOARDS.md`** (struggles 1, 5)
- **Price:** make a cell with another net's copper about 1,000 times dearer than one with only its clearance. The path then squeezes past instead of crossing.
- **Cut:** remove only the stretch in the way (1 mm each side) and reroute it in a 1.5 mm window. We rip the whole connection.
- **Measured (techcantv):** 87 to 75 open on 34 boards, then 32 to 30 and 38 to 35 on corrected rules. The later runs took about 3 % more time.
- **Warning 1:** "never accept a loss" can be too strict. In TraceMaker it raised completion from 90.9 to 94.9 %, but complete boards fell from 23 to 12 of 57. Accepting small losses at random brought them back to 24.
- **Warning 2:** on real boards, TraceMaker's repairs did about as well as the same effort spent on routing, or worse. So compare at equal time.

**E. Put back only what we leave open** (diagnosis)
- **How:** keep the designer's copper, remove only the nets that we leave open, and route those. If they do not go back, we read the board wrongly or the grid is too coarse. If they do, the search is at fault.
- **Measured (TraceMaker):** this split its hard boards into two groups. Separately, 141 of 261 open connections had no route even with all other routed tracks removed.
- **Have it?** Partly: the escape trial kept only the copper near chips.
- **Cheap test:** the ten hardest boards, one run each.

## 3. What the sources agree on

- **Wrong reading costs more than weak search.** Techcantv fell from 87 to 35 open when boards got their own rules. The 30 lessons and TraceMaker say the same, and so does our KiCadRoutingTools trial.
- **The safety margin closes real gaps.** pcbweave removed 5 µm, and a board with 35 to 37 open went to 0. KiCad lets 0.5 µm pass, but nothing at keep-outs and mask openings. This supports the plan to cut the 10 µm in `grid.py:201`.
- **One run proves nothing.** At least four projects say so.
- **Net order by rule does not help.** Fast nets first raised techcantv from 34 to 49 open. This matches our retry trial.
- **A pair as one wide path, split later.** Three tools do this. 9thAxis reports 53 % of the length coupled, 18 % without it, and 39 % for the designers. This supports item 6 of the research list, against our lead-and-follow method.
- **Wide power tracks during the search cost connections:** 12 to 14 more open at techcantv.

**Where they contradict us:** Trouting, TraceMaker and fastroute run 4 to 12 different starts and keep the best. We run one. kopt found that extra starts pay only where time is left. So for us they fit middle-size boards, not the dense ones.

## 4. Real rivals for a KiCad user today

| Tool | Strength | Weakness |
|---|---|---|
| Freerouting 2.6.0 | Best known, active | No pairs or length matching yet (planned for 2.7); the exchange format loses rules |
| KiCadRoutingTools | Pairs, fan-out | Reviewed earlier |
| Trouting 0.5.1 | Easy plugin; 34 of 37 boards with 4 or more layers clean | Chip escape; hours on dense boards; no pairs |
| TraceMaker 0.12.1 | Widest features: pairs, buses, ball grids, GPU | Mainly Linux; 40.9 % clean on its hardest tier |
| fastroute | Fast; pairs and tuning | One outside test, one pass each: 548 open against Freerouting's 521 |

- **Watch:** gpuroute (nearest to our method), 9thAxis, pcbweave, kopt, [Huckcity Tracewright](https://github.com/Huckcity/tracewright) (MIT).
- **Not rivals:** OrthoRoute (MIT; 2 % clean on ordinary boards, made for backplanes), Topola (MIT, unfinished, crash reports open), tscircuit (own format), MetalRouter (Mac only), GridLess (MIT, early).
- **Name clash:** techcantv's public MIT router is already called `pcbroute`, and embeddedci's Python package has the same name. This project was also called `pcbroute` until 2026-12-25.

## 5. Public test boards

- **pcb-corpus:** by repository name, 205 of its 235 boards are not in our corpus table. 68 of those have no KiCad errors as designed. Only 1 to 4 layers. Licences differ, and many are share-alike. Its connection count seems to stop at 499.
- **[tscircuit srj24](https://github.com/tscircuit/dataset-srj24):** 20 Antmicro boards as KiCad files, Apache-2.0, up to 8 layers.
- **tscircuit srj19:** 200 ball-grid problems, MIT. srj20 has no licence.
- **PCBench** (MIT): old KiCad 5 files without project rules. PCBWorld uses the same boards. Trouting and 9thAxis now pass all 119, so it no longer separates routers.
- **[GPSX set](https://github.com/GPSX-LAB/open-pcb-routing-benchmarks):** 14 pinned boards, MIT list.
- **embeddedci generator:** dense FPGA boards with adjustable difficulty, Apache-2.0.

## 6. Dead ends

- **Learned guidance:** techcantv's model left 36 open instead of 32, at about twice the time.
- **SAT:** z3route (AGPL-3.0) has no README. kopt's Z3 variant lost to a simple order.
- **OrthoRoute, C-PCB, PcbRouter (last update 2020):** nothing new for us.
- **pcbflow:** its present licence is named "MIT + No Claude". Do not use it.
- **Not opened:** route-rnd site (timeout), KiCad AI Router thread (404), tscircuit dashboard (no numbers without scripts).
- **Not covered:** toporouter, Horizon EDA and LibrePCB in detail, GitLab, and most of Codeberg.
