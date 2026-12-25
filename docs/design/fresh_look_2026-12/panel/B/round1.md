# Panel member B: round 1

Three labels are used throughout. **Published** = in the literature (links given; I read these at abstract or
summary level today, and "(memory)" marks details I did not re-read). **Tested** = I ran it today. **Mine** = my
idea, not tested.

## 1. The view I start from (mine)

1. A routed layer is a drawing without crossings. The hard choices are discrete and few: for each net, which gaps
   between pads it passes, in which order, and on which layer. When these are fixed, the exact track shape is an easy
   problem. So search over gap choices. Leave pixels for the end.
2. Placement and routing meet in one object: the **gap** between two pads. Placement sets its width. Routing spends
   it. Wirelength is a weak stand-in for this.
3. "Many routes at once" has one real cost: stale information. Nets that compete for the same gap cannot all react
   to the same old picture.
4. The usual flow starts illegal (overlaps, open nets) and tries to become legal. The reverse is possible: start
   legal in an easy world, then tighten the world.

## 2. What is published (short map)

- **Topology decides, geometry follows.** With the topology of each wire given, single-layer routing is polynomial:
  [Mehlhorn et al., homotopic one-layer routing](https://people.mpi-inf.mpg.de/~mehlhorn/ftp/HomotopicOneLayerRouting.pdf),
  [Schrijver, disjoint homotopic paths](https://doi.org/10.1007/BF02574704), Cole–Siegel and Leiserson–Maley river
  routing (memory: a layout exists exactly when no straight cut between two features is crossed by more wires than
  fit). Rubber-band routers use this: [Staepelaere, UCSC report](https://tr.soe.ucsc.edu/sites/default/files/technical-reports/UCSC-CRL-92-39.pdf),
  [substrate routing with a circular frame](https://arxiv.org/abs/2105.07892), and the commercial TopoR.
- **All nets at once, chips.** [DGR](https://wadmes.github.io/cv/raw/DAC24.pdf) relaxes the choice between
  candidate routes and uses gradients on a GPU. [InstantGR](https://qqq1357962.github.io/pdf/instantgr.pdf) batches
  nets on a GPU. [DiffRouter](https://arxiv.org/abs/2610.33510) does continuous routing for FPGAs.
  [BonnRoute resource sharing](https://link.springer.com/doi/10.1007/s12532-011-0023-y) solves the fractional
  problem with a proof of convergence, then rounds. All of these work where a resource holds many wires.
- **Negotiated congestion in parallel.** Published parallel routers avoid stale costs by region split or by
  delaying nets that conflict: [Moctar and Brisk](https://infoscience.epfl.ch/record/266882),
  [open-source parallel FPGA router](https://arxiv.org/abs/2407.00009).
- **Placement for few layers.** [Cypress](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf) (best
  paper, ISPD 2025) adds a net-crossing term to GPU placement. [NS-Place](https://arxiv.org/abs/2210.14259) keeps
  nets apart and reports up to 50 % fewer vias and 79 % fewer rule violations.
- **Other fields.** Robot fleets: conflict-based search, now on boards
  ([MLV-CBS](https://doi.org/10.1016/j.vlsi.2025.102533), [on Delaunay meshes](https://doi.org/10.1007/s11227-025-07569-0)).
  Graph drawing: [planarise, then shape, then compact](https://eldorado.tu-dortmund.de/bitstream/2003/27430/1/diss_gutwenger.pdf).
  Puzzles: Numberlink by SAT ([toy board router](https://smt.st/current_tree/puzzles/numberlink/MaxSAT/main_EN.tex),
  [SAT escape routing](https://websrv.cecs.uci.edu/~papers/aspdac08/pdf/p244_3A-4.pdf)).
  Slime mould: [multi-commodity Physarum](https://arxiv.org/abs/2009.01498).
  Learned models: [RouteDiff](https://neurips.cc/virtual/2026/161614) routes one net at a time;
  [diffusion placement](https://arxiv.org/abs/2407.12282); Quilter (reinforcement learning, vendor claims only).

## 3. What I tested

Code and raw output are in this folder. One thread, each run under 10 minutes.

### Experiment 1: can all nets re-route in the same sweep? (`exp1_soft.py`, `exp1_run.py`, `exp1_final_*.txt`)

24 x 24 grid, one layer, two-pin nets, each problem built from a known solution. Settings were tuned on other seeds
than the ones reported. Success = all nets routed with no shared cell. The number in brackets is the median count of
sweeps.

- **GS**: classic negotiated congestion, nets one after the other.
- **JH**: all nets at once against the last sweep's occupancy.
- **JD**: as JH, but nets see a running average of the occupancy (70 % new, 30 % old).
- **JR**: as JH, but each net moves with probability 0.5 (0.2 for capacity 4).
- **JS**: all nets at once with *soft* paths (each net holds a probability over routes, temperature falls).

Cells hold one track, 100 unseen problems for each row:

| Fill | Nets | GS | JH | JD | JR |
|---|---|---|---|---|---|
| 42 % | 19 | 97 % (12) | 45 % | 96 % (15) | 97 % (17) |
| 51 % | 25 | 97 % (18) | 31 % | 97 % (23) | 88 % (29) |
| 61 % | 33 | 88 % (24) | 18 % | 84 % (32) | 81 % (48) |
| 71 % | 42 | 83 % (38) | 11 % | 77 % (34) | 64 % (58) |

Soft paths (30 unseen problems, 100 sweeps at most): 97 % and 70 % at 51 % and 71 % fill, against 90 % and 67 % for
JD and 100 % and 80 % for GS. JS used 65 to 120 times more processor time.

Cells hold four tracks (130 to 180 nets, 30 unseen problems, step sizes tuned again):

| Fill | GS | JH | JD | JR |
|---|---|---|---|---|
| 66 % | 100 % (5) | 0 % | 50 % | 100 % (23) |
| 85 % | 100 % (7) | 0 % | 33 % | 87 % (42) |

What this shows:

- Plain all-at-once fails. A cheap fix brings it back to the level of the sequential router.
- The fix is not the same everywhere. Averaging wins when two or three nets fight for a cell. Random subsets win
  when many nets fight. An adaptive rule (a net on an overused cell moves with probability "nets too many / nets on
  the cell") gave 76 % and 52 % for one track, 100 % and 87 % for four tracks: no single rule won both.
- The parallel forms need from about the same count of sweeps (one track) to 6 times more (four tracks).
- Soft paths gave no gain over averaging.
- The coarse problem is far easier: 100 % in 7 sweeps at 85 % fill, against 83 % in 38 sweeps at 71 % fill.
  Warning: a four-track cell hides crossings, so this is about negotiation only.

Limits: small grids, one layer, two-pin nets, my own random problems.

### Experiment 2: shrink a routed layout (`exp2_compact.py`, `exp2_run_a.txt`, `exp2_run_b.txt`)

Parts with 2 or 4 pads, two-pin nets, one layer, no rotation. Every flow is judged by the same grid router: the
smallest L x L board with 100 % routed.

- **A**: annealing on wirelength at size L, then route. 9 tries for each L.
- **A2**: as A, plus a penalty for straight-line net crossings.
- **Shrink**: place and route on a loose board. Turn tracks into chains of beads that cannot pass through each other.
  Move the walls in while parts stay rigid. Snap to the grid, route again, repeat.

| Netlist | A | A2 | Shrink, 3 seeds |
|---|---|---|---|
| 16 parts, 23 nets, no. 0 | 20 | 20 | 24, 21, 21 |
| 16 parts, 23 nets, no. 1 | 17 | 17 | 17, **12**, 26 |
| 24 parts, 37 nets | 28 | 24 | 33, 35, 30 |

What this shows:

- Shrink won once (12 against 17, half the area), tied once, lost seven times. My relaxer stalls: in a tight layout
  it often cannot make even the first step. The chains kept their topology in 14 of 15 runs. (The table is for
  round clearance. With square clearance, as a grid enforces, shrink was worse: 6 more runs, 1 tie, 5 losses.)
- On one layer, area is not the limit: topology is. A single try of flow A routed in only 3 to 7 of 9 cases even on
  boards with 1.4 to 2.3 times the smallest area.
- The crossing penalty helped on the larger netlist (24 against 28). One netlist only, so weak evidence.

## 4. Ideas

### B1. Route on the gap graph, not on pixels (published base, my assembly)

**Idea.** For each layer, triangulate the pad corners, obstacles and board edge (constrained Delaunay). Each
triangle edge is a gap. Its capacity is how many tracks of a given width and clearance fit. A net is a list of gaps.
Vias join triangles of two layers and use width in both. Solve all nets on this small graph with negotiated
congestion (B2), with a cost for gap overflow and for two nets that must cross. Then sort the nets inside each gap.
Each net now owns a private corridor. Pull every net tight inside its corridor (the "funnel" method of game
navigation meshes). This last step has no interaction between nets, so it is fully parallel.
**Why.** The theory in section 2: with the topology given, the rest is polynomial. The graph has thousands of
nodes, not millions. My test: negotiation on coarse resources is easy (100 % in 7 sweeps).
**Kill.** Capacity does not see crossings; the crossing cost may not be enough. Some limiting cuts are not triangle
edges. Each new via changes the triangulation.
**Cheapest test.** Take one finished two-layer board. Map its tracks to gap lists. Check that no gap is over
capacity (if one is, the model is wrong). Then solve the same nets on the gap graph and count overflow and crossings.
**Confidence.** 60 %.

### B2. Parallel negotiation with a damping rule (tested, small scale)

**Idea.** Every sweep, all nets search at once on the GPU. Do not let them all act on it. One track per resource:
show nets the averaged occupancy. Many tracks per resource: move a random subset. Choose the rule from the measured
number of nets on each overused resource.
**Why.** Experiment 1.
**Kill.** Sweeps may grow with board size or with long nets. Multi-pin nets and vias may break the simple rule.
**Cheapest test.** In an existing negotiated router, replace the net loop by "all nets, damped". Compare completion
and sweep count on three real boards.
**Confidence.** 85 % that the small result holds; 55 % that real boards need at most 3 times the sweeps.

### B3. Place by crossings: embed first (published in part)

**Idea.** Treat the board as a graph drawing. Parts are nodes with a fixed order of pins around them; a flip moves
the part to the other side. First find a drawing with few net crossings, because each crossing costs a via or a
layer. This fixes rough positions, rotations and the side on which each net passes. Only then spread the parts and
set distances. The cheap form is a crossing term in the placer (Cypress, NS-Place). The full form is planarise,
shape, compact, as in graph drawing.
**Why.** Published gains above. My test: 24 against 28, and area alone does not rescue a bad topology.
**Kill.** With four or more layers, crossings are cheap and the gain may vanish. Planarising nodes with many fixed
pins is hard.
**Cheapest test.** For five real boards, count straight-line crossings of the human placement and of a
wirelength-only placement. Route both and compare vias and open nets.
**Confidence.** 60 % for the crossing term, 30 % for the full form.

### B4. Gap prices as placement forces (mine)

**Idea.** Negotiation leaves a price on every gap: how hard nets fought for it. Gap capacity is a simple function of
the positions and rotations of two parts. So the sum of price x (demand − capacity) has an exact gradient in part
coordinates. Alternate: route on the gap graph (prices), move parts down the gradient, repeat. No heat map, no
inflation guess: the router tells the placer which gap is short and by how much.
**Why.** It is the dual of the routing problem; a failed route always has an overfull cut as witness.
**Kill.** Prices may point to a move that only shifts the jam. Needs B1 first.
**Cheapest test.** In the toy of experiment 2, use the router's history cost to push apart the two parts next to
each overused cell. Compare the smallest routable board with flow A.
**Confidence.** 40 %.

### B5. Finish with conflict branching, not more rip-up (published base)

**Idea.** In experiment 1, failures end with one or two contested cells that negotiation keeps passing around.
There, switch to a complete search from robot-fleet planning: branch on "net X may not use gap g" against "net Y
may not use gap g", and re-route one net in each branch. On the gap graph the tree stays small. Limit it to a window
and a node budget. If the tree is exhausted, the window is proven unroutable, which is a clear message for the placer.
**Why.** CBS is published for boards (section 2). Negotiation has no proof of failure.
**Kill.** The tree grows fast when many nets cross one region.
**Cheapest test.** Run it on the problems where GS failed in experiment 1, with 500 nodes at most. Count rescues.
**Confidence.** 45 %.

### B6. Peel off the interchangeable nets with flows (published base)

**Idea.** Many-nets-at-once is hard only because nets differ. Where they do not, one flow solves all of them
exactly: escape from a dense package to a ring, ground and supply pads to "any via", swappable pins, flipped
two-pin parts, bus bits in free order. Detect these cases first and solve each by min-cost flow.
**Why.** Flow is polynomial and exact; escape routing by flow is published.
**Kill.** Pin swaps need a schematic change. The gain is local.
**Cheapest test.** On three boards, count the pads that are supply, ground or swappable.
**Confidence.** 50 % useful, narrow.

### B7. Start legal, stay legal, shrink (mine, tested, weak)

**Idea.** As in experiment 2, or with fixed board size: grow width and clearance from zero to 100 %. The board is
always fully connected, and progress is one number.
**Why.** One run halved the area.
**Kill.** It did: 7 losses in 9, stalls, and the loose start gives no pressure for a good topology.
**Cheapest test.** Replace my relaxer by a linear program over gap widths (B1), then repeat experiment 2.
**Confidence.** 20 %.

## 5. What I would drop

- Soft or probabilistic paths at pixel level: tested, no gain, about 100 times the cost.
- Slime-mould and other fractional flow dynamics at pixel level: they solve the fractional problem, and with one
  track per cell the rounding is the whole difficulty.
- Learned generators as the core: published ones route one net at a time and need data. No evidence for boards.
