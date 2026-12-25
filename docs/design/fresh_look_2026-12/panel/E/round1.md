# Member E, round 1

## The frame I ended up with

The usual frame is: place the parts to make the wires short, then find a path for each net and negotiate the conflicts.
My tests say that the second half of that frame is already close to solved **when a layer change is cheap**, and fails
**when it is not**. So the hard part is not "many paths at once". The hard part is the choice of topology: which layer
each net uses, where it changes layer, and on which side of each obstacle it passes. Placement fixes how much room each
of those choices has. Most of my ideas follow from this.

Each idea below is marked **[Published]**, **[Tested]** (by me, this round) or **[Own idea]** (not tested).

## What I tested

Toy model, my own code, Node.js, one thread, seconds to two minutes per run. Board: 40 x 40 cells, 2 layers, one net per
cell, all nets have 2 pins, pins are through-hole. "Work" is the number of cells that the path search opens. "Fill" is
the share of all cells that a known legal routing uses. "Planted" boards are made from a legal routing, so they are
routable by construction. PathFinder is negotiated congestion (prices on cells that rise with overuse). Files are in
`panel/E/`: `lib.js`, `exp1.js`, `planted.js`, `exp3.js`, `exp4.js`, `carve.js`, `exp6.js`; raw output in `runs_*.txt`.

| # | Test | Result |
|---|------|--------|
| T1 | 150 random boards, 80 to 120 nets, thin vias | PathFinder solved 128. Of the 22 unsolved boards, 20 have a proof of "unroutable" from a simple rectangle cut. No board with a proof was solved by any method. |
| T2 | 60 planted boards, 50 to 65 % fill, thin vias (1 cell) | PathFinder 60/60. My repair search in the style of MAPF-LNS2 also 60/60, with 1.4 to 5.5 times the work. |
| T3 | 72 boards planted with zero vias, 50 / 55 / 60 % fill, three via models, PathFinder | No vias: 22, 13, 6 of 24. Thin vias: 24, 24, 24 with about 11 to 13 times less work (median of solved boards). Fat vias (3 x 3 cells on both layers): 24, 14, 14. |
| T4 | Same boards, no vias, LNS2-style repair | 21, 12, 5 of 24. Not better than PathFinder. On random boards (T1) it was worse at 120 nets: 13 against 21 of 30. |
| T5 | Choose the layer of each net first from straight-line crossings (max-cut), then route; no vias; 40 / 50 / 55 / 60 % | As a fixed choice: 8, 1, 0, 0 of 24 (PathFinder alone: 24, 22, 13, 6). As a soft preference: 23, 22, 14, 4. The max-cut left 20 to 49 crossings on one layer, on boards that need none. |
| T6 | "Pair memory" in PathFinder: remember which pairs of nets collided, steer a net away from the layer of its past opponents | 23, 21, 10, 12 of 24 against 24, 22, 13, 6. No reliable gain. |
| T7 | Rectangle cut on 40 boards with dense pin blocks (6 parts of 5 x 5 pins) | Worst cut ratio up to 0.5: 30/30 solved. Ratio 0.5 to 0.7: 5/10 solved, also with 10 times the budget. No ratio above 1, so no proof. |
| T8 | Inflate, route, deflate with seams (idea 6) | Final area against the planted placement: 0.58 and 0.78 at 30 and 40 % fill (20/20 smaller); 1.16 and 1.62 at 50 and 60 % (worse than direct routing). |

Limits: small grid, 2-pin nets, one track width, no pours, no real boards, my own simplified LNS2. T6 is within noise, and T7
has only 10 boards in its hard group.

Commands (run in `panel/E/`): T1 `node exp1.js 40 8 30 "80,90,100,110,120" 8000000`; T2
`node planted.js 40 20 10000000 "0.5,0.6,0.65" 20 0.12 mono 10`; T3 `node exp6.js 40 24 6000000 "0.5,0.55,0.6"`;
T4 to T6 `node exp3.js 40 24 6000000 "0.4,0.5,0.55,0.6"`; T7 `node exp4.js 40 10 2000000 6 5 "30,45,60,70"`;
T8 `node carve.js 40 20 2000000 "0.3,0.4,0.5,0.6"`.

## Ideas

### 1. Search the topology, derive the geometry (sketch-space place and route)

**[Published]** A rubber-band sketch stores each wire as the list of gaps between obstacles that it passes, not as
coordinates (the SURF router of UC Santa Cruz; see [Yu and Dai](https://tr.soe.ucsc.edu/sites/default/files/technical-reports/UCSC-CRL-97-07.pdf)).
On one layer, with the topology given, a legal geometry exists if and only if every cut between two obstacles is long
enough for the wires that cross it
([Mehlhorn group](https://people.mpi-inf.mpg.de/%7Emehlhorn/ftp/HomotopicOneLayerRouting.pdf),
[Leiserson and Maley 1985](https://bibtex.github.io/STOC-1985-LeisersonM.html),
[Schrijver 1991](https://doi.org/10.1007/BF02574704)). Finding a routable topology is the NP-hard part (Yu and Dai,
same report). I read summaries of these papers, not the full texts.

**[Tested]** T3: with the same search effort, cell negotiation solves every routable board when the topology is free
(thin vias) and 6 of 24 when it is not. In a small sample (6 failed runs at 60 %), a failed run ended with about 10
overused cells out of 3,200.

**[Own idea]** Use the sketch for placement too. Triangulate pads and vias. A route is a list of crossed triangle edges.
A part move is a move of vertices; the sketch stays valid while each edge is longer than the sum of widths and
clearances that cross it. Joint place and route is then: continuous moves of parts under these inequalities, plus a few
discrete moves (pass a wire on the other side of a pad, move a section to another layer). Moving a whole bundle of
wires sideways costs nothing, which is what the cell router cannot do.

- Kill: vias change the triangulation; exact theory covers one layer only; robust geometry code is hard.
- Cheapest test: one layer only. Give each net the layer of its planted route on the T3 boards. Compare a sketch router
  (insert nets, flip sides to remove crossings) with PathFinder at 60 % fill. A pass is 18 of 24 or more.
- Confidence: 55 % that it beats cell negotiation where topology is tight; 30 % that it is worth a full tool.

### 2. Treat layer changes as the scarce resource: place vias like small parts

**[Tested]** T3: via size alone moves PathFinder from 24/24 to 14/24 on boards that need no via at all. The thin-via
runs used 10 to 22 vias; the fat-via runs that succeeded used 2 to 5.

**[Published]** Escape routing by network flow is standard for pin grids. A patent describes placement, then via
placement, then routing ([US 12,223,248](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/12223248)).

**[Own idea]** Copy the global-then-legal pattern of placement. (a) Route with thin, cheap vias; this converges fast and
shows where layer changes are wanted. (b) Grow the via size and cost in steps, with prices kept on via sites, so that
unneeded vias disappear. (c) Assign the remaining vias to legal sites with one min-cost matching for the whole board
(a site is legal if the full via fits on every layer). (d) Fix them as pins and route the single-layer pieces. Add the
supply of legal via sites near each part to the placement cost.

- Kill: the thin-via answer points to the wrong places; real boards have spare via sites.
- Cheapest test: T3 fat-via boards at 55 and 60 %. Does (a) to (d) solve more than 14 of 24? About 150 lines.
- Confidence: 45 %.

### 3. Finish with exact repair in small windows; keep the proof when it fails

**[Published]** SAT can prove that a region is unroutable
([Nam et al. 2001](https://websrv.cecs.uci.edu/~papers/compendium94-03/papers/2001/ispd01/pdffiles/p222.pdf),
[ROAD, ISPD 2019](https://ispd.cc/ispd2026/slides/2019/10_routingAll_ROAD.pdf)). Conflict-based search has been used
for PCB routing on meshes ([Cao et al. 2025](https://doi.org/10.1007/s11227-025-07569-0)).
[MAPF-LNS2](https://ojs.aaai.org/index.php/AAAI/article/view/21266/21015) repairs colliding paths in small groups.

**[Tested]** T2 and T4: LNS2-style repair by re-planning in priority order does not beat PathFinder. T3: the remaining
conflicts are few and local in cells, but they need a change of topology.

**[Own idea]** Take the window around each remaining conflict. Free all nets inside it and keep their crossings of the
window edge as fixed ends. Solve the window exactly (SAT with layer and side variables). A solution repairs the board.
An "unsatisfiable" answer gives a small set of nets and gaps that cannot coexist: pass it to idea 4.

- Kill: the window that is needed is the whole board (a bundle must shift far).
- Cheapest test: dump the 18 failed boards of T3 at 60 %. Solve 12 x 12 windows with a SAT solver. Count the fixes.
- Confidence: 50 %.

### 4. Cuts as the common language of router and placer

**[Published]** Logic-based Benders decomposition: a sub-problem that fails returns a constraint to the master problem
([Hooker](https://arxiv.org/pdf/1910.13975)). I found no use of it for place and route.

**[Tested]** T1: a rectangle cut explains 20 of 22 failures with no false alarm, and costs milliseconds. T7: on dense pin
blocks the same cut predicts difficulty but proves nothing.

**[Own idea]** When a net fails, find the tightest closed cut around the failure (a min-cut on the gap graph). Write it
as a rule on part positions: "these gaps together must hold k tracks". Add the rule to the placer for good, as a
clause is kept in a SAT solver. Check all stored rules before each routing run, so that a placement that is certain
to fail costs no routing time.

- Kill: failures without a simple cut (5 of 10 in T7). Then the rules need the stronger prices of idea 5.
- Cheapest test: on real failed boards, run a max-flow from each stuck pin. If fewer than half of the failures have a
  full cut, drop the idea.
- Confidence: 45 %.

### 5. A fractional flow stage whose prices drive placement

**[Published]** Global routing as min-max resource sharing gives a fractional routing, a lower bound and a price for
each resource ([Müller, Radke, Vygen 2011](https://link.springer.com/doi/10.1007/s12532-011-0023-y)).
[DGR](https://wadmes.github.io/cv/raw/DAC24.pdf) optimises all nets at once on a GPU.
[Cypress](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf) places PCB parts on a GPU with wirelength,
density and crossing terms.

**[Own idea]** A PCB has hundreds of nets, not millions. The fractional problem on the gap graph is small enough to
solve inside every placement step. The price of a gap times the change of its width with a part move is an exact
gradient of the worst congestion. The placer then descends on fractional routability, not on wirelength. A worst
congestion above 1 is a proof that the placement cannot be routed in that model.

- Kill: a fractional flow does not see crossings on a layer, and T3 says that crossings decide the hard cases.
- Cheapest test: compute the fractional optimum for the T7 boards. Is it above 1 for the 5 unsolved boards?
- Confidence: 40 %.

### 6. Inflate, route, deflate: let the routes decide where the room goes

**[Published]** [Seam carving](https://www.cs.princeton.edu/courses/archive/spring14/cos426/papers/Avidan07.pdf)
removes low-value paths of pixels from an image. Compaction of a layout that keeps its topology dates from the 1970s
([Berkeley report, 1979](https://www2.eecs.berkeley.edu/Pubs/TechRpts/1979/ERL-m-79-80.pdf); a scan that I could not
read, cited from a search summary).

**[Tested]** T8: scale the pin positions by 2, route, then remove seams of cells that are empty or hold a wire that
passes straight across. Pins move with their cells. Every result passed a full legality check. It shrinks sparse
boards well below the planted placement (0.58, 0.78) and stalls on dense boards (1.16, 1.62).

**[Own idea]** The reverse move may be the useful one: when routing fails, insert a seam of free cells through the
highest prices and route again. Compare with uniform growth of the board.

- Kill: board-long seams are the wrong unit for dense boards (T8 shows this for removal). It then needs the local
  moves of idea 1.
- Cheapest test: T3 boards that fail. Count the area needed with seam insertion against uniform scaling.
- Confidence: 25 % on dense boards; 60 % as a size reducer for sparse boards.

### 7. Soft routing as a smooth placement objective

**[Published]** A Gibbs distribution over all paths has closed-form edge loads
([randomised shortest paths](https://arxiv.org/pdf/1806.03232)). DGR relaxes a fixed list of patterns per net.

**[Own idea]** Give each net a distribution over all its paths, coupled through expected load. Lower the temperature in
steps. The free energy is smooth in the pin positions, so the placer gets a gradient from the router's own model.

- Kill: expected load cannot express "these two nets cross" (same weakness as idea 5). It may be no better than a
  simple density map.
- Cheapest test: rank 200 placements of one netlist by this value and by wirelength; compare with PathFinder effort.
- Confidence: 25 %.

### 8. Results that should stop some work

- **[Tested]** Do not expect path-finding methods from robotics to beat negotiated congestion here (T2, T4).
- **[Tested]** Do not fix layers from straight-line crossings (T5). Crossing counts are used as a placement term in
  [NS-Place](https://arxiv.org/abs/2210.14259) and Cypress; my test says the count is a rough signal, not a topology.
- **[Tested]** Remembering which net pairs collide gave no clear gain (T6).
- **[Published]** Learned search is not yet a clear win: a 2026 tree-search router reports that one search costs 17.9
  policy rollouts and gives no gain at equal time
  ([PW-MCTS](https://neurips.cc/virtual/2026/161626)). A 2026 benchmark reports that 44 % of boards that pass rule checks
  and connectivity fail physical checks ([PrimePCB](https://www.alphaxiv.org/abs/2612.31262)).
- Confidence that these four hold on real boards: 60 %.

## What I would ask the panel to attack

1. Is T3 an artefact of my toy? A fat via of 3 x 3 cells may be too large or too small against real rules.
2. Idea 1 is the largest bet and has no test yet. Is there a cheaper proof than a sketch router?
3. Ideas 4 and 5 both fail if real failures have no cut. Does anyone have data on that?
