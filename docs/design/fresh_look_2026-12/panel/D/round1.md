# Member D, round 1

## Limits of my tests

All tests are my own small CPU programs in this folder (`expA*.py`, `expJ.py`, `expP*.py`; raw numbers in
`results.txt`). The boards are toys: grids of 32 to 34 cells square, 1 or 2 layers, one track per cell and layer,
two-pin nets, through-hole pads, 38 to 58 nets. There are no multi-pin nets, no surface-mount pads and no
clearance classes. Read every number as a hint.

Each idea is marked: **Published** (with links), **Tested** (by me), **Only idea**.

## How I frame the problem

There are three kinds of unknowns: positions of parts, topology (for each net: which side of each pad and of each
other net it passes, and on which layer), and geometry (the exact track shapes). Published facts:

- With the topology fixed on one layer, a legal geometry, or a proof that none exists, costs polynomial time
  ([routability of a topological routing, UCSC](https://tr.soe.ucsc.edu/sites/default/files/technical-reports/UCSC-CRL-97-07.pdf);
  [homotopic one-layer routing, Mehlhorn](https://people.mpi-inf.mpg.de/%7Emehlhorn/ftp/HomotopicOneLayerRouting.pdf)).
  The choice of the topology is the hard part.
- With the crossings known, the layer choice with the fewest vias on two layers is a maximum cut on a planar
  graph, also polynomial
  ([Chen, Kajitani, Chan 1983](https://www.bohrium.com/paper-details/a-graph-theoretic-via-minimization-algorithm-for-two-layer-printed-circuit-boards/812355816622391296-13726);
  [Liers et al.](https://kups.ub.uni-koeln.de/55018/1/zaik2011-630.pdf)).
- A planar graph can be drawn without crossings with its vertices at any fixed points
  ([Pach and Wenger](https://link.springer.com/doi/10.1007/3-540-37623-2_20)). So on one layer, whether nets can
  avoid each other depends on the netlist and the pin order of each part, not on positions. Positions decide only
  the wire length and whether the gaps are wide enough.

A grid maze router searches geometry and gets the topology by accident of the net order. My view: negotiate the
topology directly, and give the placer and the router one shared currency.

## Idea 1. All nets at once: a random independent set stays, the rest move

**The idea.** One round: every net in conflict searches at the same time against one snapshot (tracks of other
nets are priced, its own track is removed). Build the conflict graph (two nets are joined if they share a cell).
Pick a maximal independent set with random priority: those nets stay. All other nets take their new path. Add
history cost as in [PathFinder](https://www.esa.informatik.tu-darmstadt.de/archive/twiki/pub/Lectures/AlgorithmenImChipEntwurfDe/router-pathfinder.pdf).
No net order, no batches by bounding box.

**Tested.** Grid 32 x 32 x 2, 40 boards for each density, limit 100 rounds.

| Rule | Solved, 46 nets | Solved, 52 nets | Median rounds |
|---|---|---|---|
| One net after another (usual) | 36/40 | 23/40 | 23 / 38 |
| All move at once | 0/40 | 0/40 | never |
| Each moves with probability 0.5 | 32/40 | 18/40 | 26 / 45 |
| Random independent set stays | 34/40 | 23/40 | 20.5 / 38 |
| Priority = detour cost ("bid") | 25/40 | 16/40 | 30 / 64 |

The random set matches the sequential router in boards solved and in rounds. A sequential round is a chain
of searches, one net after another; a parallel round is one batch. The price is quality: wirelength +7 to 9 %, vias +16 to 38 %.
Two sequential polish passes cut that to +4 to 5 % and +5 to 26 %. The "bid" rule (the net that loses most by
moving stays) gives tracks close to sequential, but solves fewer boards. The reversed bid is far worse (10/24
and 3/24, against 15/24 and 9/24 for the bid on the same boards). So the bid carries information, but a fixed
priority gets stuck.

**Why it could work.** Negotiated routing is a congestion game. Best responses made at the same time cycle;
random symmetry breaking stops the cycle.

**What kills it.** Multi-pin and wide nets make the conflict graph dense, so few nets stay. The via penalty may
not polish away on real boards.

**Cheapest test.** Change only the "who moves" rule in an existing GPU negotiated router. Compare rounds,
completion and vias on real boards. One day.

**Confidence.** 70 % that completion holds on real boards; 50 % that quality can be recovered cheaply.

**Published near it.** GPU routers batch nets with separate bounding boxes
([FastGR](https://www.cse.cuhk.edu.hk/~byu/papers/J86-TCAD2023-FastGR.pdf),
[InstantGR](https://qqq1357962.github.io/pdf/instantgr.pdf));
[MAPF-LNS2](https://ojs.aaai.org/index.php/AAAI/article/view/21266) repairs groups of colliding robots. I did not
find this exact rule, but I do not claim that it is new.

## Idea 2. Cross first, choose layers later

**The idea (only idea, built from published parts).**

1. Route all nets on ONE sheet. A net may cross or share a cell with another net; this costs a price. The limit
   of a cell is the number of free layers there. There are no hard conflicts, so all nets can move at once.
2. The result is a crossing graph. Give each piece of each net a layer so that crossing pieces differ, with the
   fewest layer changes. On two layers this is the planar maximum cut above; on more layers, a colouring
   heuristic or a small exact solve.
3. Put vias where the layer changes, then make the geometry legal. Where step 2 or 3 fails, raise the crossing
   price there and repeat.

**Why.** On boards with few layers, crossings are scarce, not area. A router that prices cells punishes *where*
two nets cross, so they cross somewhere else. A router that prices crossings asks *whether* they must cross. On a
two-layer surface-mount board the cost model is simple: a net stays on top (0 vias) or dives (2 vias). The real
question is then "which largest set of nets is planar on top", which is pure topology.

**Tested (weak, step 1 only).** I used the cost of step 1 ("x2d") as a score for placements. Over 16 to 20
placements of one netlist, its rank correlation with the routed cost was 0.95 (2 layers, 6 boards) and 0.93
(1 layer, 5 boards). Wirelength gave 0.88 and 0.87, straight-line crossings 0.92 and 0.87. But in all 11 boards
the placement with the lowest wirelength was also the best one to route, so the scores did not differ at the top.

**What kills it.** PCB vias are large; step 3 may not find room and the loop may not settle. On a grid, a shared
cell is not always a true crossing.

**Cheapest test.** Add step 2 (dynamic programming along each net, repeated) to `expP.py`, with surface-mount
pads. Compare vias and completion with direct two-layer negotiation. One to two days.

**Confidence.** 40 %.

**Published.** Via minimisation as above. Chip global routers commonly route in 2D first and assign layers
afterwards; [DGR](https://wadmes.github.io/cv/raw/DAC24.pdf) optimises the 2D patterns of all nets at once.

## Idea 3. Placement from a planar sketch, before any coordinates

**The idea (only idea).**

1. Build a graph. Each part is a wheel: its pads in order around a hub. This fixes the pin order (a mirror image
   means the other side of the board). Two-pad parts and gaps that fit a track can be crossed. Nets are edges
   between pads. Leave out nets that go to pours.
2. Add nets one by one and keep the graph planar (linear-time test). Nets that do not fit must dive. The result
   is a sketch: which part is beside which, which net passes between which parts, and a count of forced vias.
3. Give the sketch coordinates: a force layout that keeps the embedding, or compaction as in
   [topology-shape-metrics graph drawing](https://rtsys.informatik.uni-kiel.de/~biblio/downloads/theses/pkl-mt.pdf).
   Then check gap capacities.

**Why.** The Pach and Wenger fact says that the topology can be chosen before the positions. The usual order
(place by wirelength, then learn the topology from the router) throws that away.

**Published near it.** [Cypress](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf) adds a smooth
count of straight-line crossings to a GPU placer and reports better routability with FreeRouting on two layers.
Planarisation with embedding constraints is standard in
[graph drawing](https://eldorado.tu-dortmund.de/bitstream/2003/27430/1/diss_gutwenger.pdf).

**Tested.** Nothing direct. My placement-score test (idea 2) warns: on my boards, plain wirelength already picked
the winner, and straight-line crossings alone picked a placement 4 to 10 % worse.

**What kills it.** A sketch with few crossings can need long wires. Turning an embedding into rigid rectangles is
the hard step of graph drawing. Buses and large nets may swamp it.

**Cheapest test.** No router needed. Take 10 real two-layer boards, drop pour nets, find a planar subset with
`networkx.check_planarity`, and compare 2 x (nets left out) with the via count of the human layout. If the two
are close, topology carries the information. Half a day.

**Confidence.** 30 % as a placer; 55 % as a cheap lower bound and diagnostic.

## Idea 4. Negotiate over gaps, not cells; make geometry last

**The idea.** Triangulate pads, vias and corners on each layer. A route is the list of gaps (triangle edges) that
it crosses, plus its order among the other routes in each gap. The capacity of a gap is exact: gap width divided
by track pitch. Run the negotiation of idea 1 (or the crossing price of idea 2) on gaps. At the end, pull each
route tight; any angle; legal by construction.

**Why.** Thousands of gaps replace millions of cells. Fine-pitch parts do not force a fine grid. Capacity is
exact, so "does not fit" is a fact, not a grid effect.

**Published.** The representation and the tight-pull step are old:
[SURF rubber-band routing](https://tr.soe.ucsc.edu/sites/default/files/technical-reports/UCSC-CRL-92-39.pdf),
[package substrate topology](https://arxiv.org/pdf/2105.07892). **Only idea:** negotiation over gaps for all nets
at once.

**What kills it.** Each new via changes the triangulation. Capacity between two corners needs more than edge
counts. The data is irregular, which GPUs dislike. High effort.

**Cheapest test.** One layer, two-pin nets, fine-pitch pads: completion against a grid router. Three to five days.

**Confidence.** 45 %.

## Idea 5. Give the placer a smooth routing score, not router runs

**Tested, three facts.**

- A negotiated router is too noisy to judge small part moves. The routed cost changed by about 5 to 10 % between
  seeds. On 3 boards, "one random small move, keep it if the routed result is better" (8 router calls) reached
  cost 676; routing the unchanged placement 9 times and keeping the best reached 657.
- A naive force failed. I pulled each pad down the router's cost-to-reach field from the pad at the other end.
  After a wirelength placement, almost no legal move had a predicted gain (0 to 4 moves per board). The force
  cannot say "spread out".
- Smooth scores track the routed cost. Fractional routing of all nets at once (traffic assignment: each net sends
  one unit, cells cost more above capacity, flows averaged over rounds) correlated 0.93 and 0.92; the
  single-sheet crossing cost 0.95 and 0.93; wirelength 0.88 and 0.87. In an earlier, more mixed set of
  placements the fractional score was no better than wirelength (0.84 against 0.85).

**The idea (only idea).** Use a deterministic all-nets-at-once score (single-sheet crossing cost or fractional
routing) as the placement objective. Add the missing force: let routes pass *through* parts at a high cost
("ghost routing"); the flow through a part is its rent, and pushes it aside. Anneal from fuzzy to exact; run the
real router once at the end.

**Published near it.** Chip placers use congestion maps and router feedback
([GRADPlace](https://arxiv.org/pdf/2611.27287), [RoutePlacer](https://arxiv.org/pdf/2406.02651)).

**What kills it.** Without the rent term the score reduces to wirelength, which already did well in my test.

**Cheapest test.** Add ghost routing to `expJ.py`. Check that following the force lowers the single-sheet cost
and then the routed cost, against a baseline with a wider keep-apart margin. One day.

**Confidence.** 35 %.

## Idea 6. An exact solver for the last few nets, with proof of "impossible"

**The idea (parts published).** Negotiation routes most nets; the rest sit in small knots. Cut a window around
each knot (a connected part of the conflict graph), freeze the tracks that cross the window edge, and solve the
window exactly with a SAT or constraint solver, on the grid or on the gaps of idea 4. The answer is a solution or
a proof. A proof names the gap that is too small, which is what the placer needs.

**Why.** Negotiation cannot tell "not yet" from "never". [SAT escape routing](https://www.cecs.uci.edu/~papers/aspdac08/pdf/p244_3A-4.pdf)
and [MonoSAT](https://www.cs.ubc.ca/labs/isd/Projects/monosat/sam_bayless_thesis_2017.pdf) solve cases that
heuristics miss; MAPF-LNS2 shows that repair around collisions scales.

**What kills it.** Windows grow too large on dense boards; a proof inside a window says nothing about a wider one.

**Cheapest test.** Take boards that an existing router leaves unfinished. Encode windows of up to 8 nets. Count
how many are solved or proved impossible. Two days.

**Confidence.** 55 %.

## Idea 7. Soft "mean-field" routing: tested, negative, drop it

**The idea.** Each net holds a soft usage over ALL its paths (two soft distance fields per net). All nets update
at once; a temperature falls until each net settles on one path. Relatives:
[Potts-neuron routing](https://arxiv.org/abs/cond-mat/9703191),
[message passing for disjoint paths](https://arxiv.org/abs/1401.8096), DGR.

**Tested.** 7 settings on 8 boards (46 nets). After the hard decode, 0 to 41 of 46 nets were in conflict. It
solved 4 to 7 of 8 boards; plain coin-flip negotiation solved 8 of 8 in fewer rounds. At 55 nets it solved 1 of
16 (sequential: 5).

**Why it failed.** A grid has a huge number of equal-length paths, so the soft usage stays spread out. It settles
only with extra self-reinforcement, and then it is a slower negotiated router.

**Confidence that it is worth more work for detailed routing:** 10 %. Other members can skip it.

## What I would do first

1. Idea 1 in a real router (one day, clear pass or fail).
2. The planar-subset count of idea 3 on real boards (half a day): it decides whether ideas 2 and 3 deserve work.
3. Idea 6 on boards that fail today.
